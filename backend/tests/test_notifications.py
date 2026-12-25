from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select

from app.core.timeutil import VIENNA, vienna_today
from app.main import create_app
from app.models.notification import Notification
from app.models.rate_limit import RateLimitEntry
from app.models.recurring import RecurringBill
from app.models.user import User
from app.services.notification import NotificationService
from tests.test_auth import OTHER_PASSWORD, arm_csrf, csrf_client, db, login, mailbox, register, verified
from tests.test_balance import add_transaction, make_card, signed_in
from tests.test_budgets import BUDGETS, make_budget
from tests.test_debts import DEBTS, add_debt, repay
from tests.test_goals import GOALS, create_goal
from tests.test_recurring import RECURRING, create_bill
from tests.test_reminders import days, make_scheduler, user_of

NOTIFICATIONS = "/api/notifications"
OTHER_EMAIL = "other@example.com"
MARCH = date(2026, 3, 15)


def at(monkeypatch, day):
    for module in ("notification", "budget"):
        monkeypatch.setattr(f"app.services.{module}.vienna_today", lambda: day)


def service_for(db, email=None):
    db.expire_all()
    user = db.scalar(select(User).where(User.email == email)) if email else user_of(db)
    return NotificationService.for_user(db, user)


def sync(db, email=None):
    service = service_for(db, email)
    service.sync()
    return service


def visible(db, email=None):
    service = service_for(db, email)
    return {row.dedup_key: row.kind for row in service.rows.list_visible(0, 50)}


def kinds(db):
    return sorted(visible(db).values())


def set_reminder_days(db, value):
    user_of(db).reminder_days = value
    db.commit()


def bill_row(db, due, **overrides):
    values = {"title": "Rent", "amount": 5000, "currency": "EUR", "frequency": "monthly", "next_occurrence": due, "active": True, "paid": False}
    bill = RecurringBill(user_id=user_of(db).id, **{**values, **overrides})
    db.add(bill)
    db.commit()
    return bill


def feed(client):
    response = client.get(NOTIFICATIONS)
    assert response.status_code == 200
    return response.json()


@pytest.fixture
def other_client(settings, migrated_engine, signed_in, mailbox):
    with TestClient(create_app(settings, migrated_engine), base_url="http://localhost") as other:
        arm_csrf(other)
        register(other, OTHER_EMAIL, OTHER_PASSWORD)
        other.post("/api/auth/verify-email", json={"token": mailbox(OTHER_EMAIL)[-1]})
        login(other, OTHER_EMAIL, OTHER_PASSWORD)
        yield other


def test_requires_authentication(client):
    assert client.get(NOTIFICATIONS).status_code == 401


@pytest.mark.parametrize(
    ("offset", "reminder_days", "expected"),
    [
        (-1, 0, ["bill_overdue"]),
        (0, 0, ["bill_due"]),
        (0, 3, ["bill_due"]),
        (1, 0, []),
        (1, 1, ["bill_upcoming"]),
        (2, 1, []),
        (3, 3, ["bill_upcoming"]),
        (4, 3, []),
    ],
)
def test_bill_boundaries(signed_in, db, offset, reminder_days, expected):
    set_reminder_days(db, reminder_days)
    bill_row(db, vienna_today() + timedelta(days=offset))
    sync(db)
    assert kinds(db) == expected


def test_paid_and_inactive_bills_are_ignored(signed_in, db):
    bill_row(db, vienna_today(), paid=True)
    bill_row(db, vienna_today(), active=False)
    sync(db)
    assert visible(db) == {}


def test_dedup_survives_repeated_syncs_and_restart(signed_in, db):
    bill = bill_row(db, vienna_today())
    for _ in range(3):
        sync(db)
    assert len(db.scalars(select(Notification)).all()) == 1
    assert list(visible(db)) == [f"bill_due:{bill.id}:{bill.next_occurrence.isoformat()}"]


def test_dismissed_notification_is_not_recreated(signed_in, db):
    bill_row(db, vienna_today())
    service = sync(db)
    row = service.rows.list_visible(0, 50)[0]
    service.dismiss(row.id, None)
    sync(db)
    assert visible(db) == {}
    assert len(db.scalars(select(Notification)).all()) == 1


def test_bill_changes_kind_without_stacking(signed_in, db, monkeypatch):
    set_reminder_days(db, 1)
    bill_row(db, MARCH)
    for day, expected in ((MARCH - timedelta(days=1), "bill_upcoming"), (MARCH, "bill_due"), (MARCH + timedelta(days=1), "bill_overdue")):
        at(monkeypatch, day)
        sync(db)
        assert kinds(db) == [expected]
    assert len(db.scalars(select(Notification)).all()) == 3


def test_bill_period_replacement_after_payment(signed_in, db, monkeypatch):
    bill = bill_row(db, MARCH)
    at(monkeypatch, MARCH)
    sync(db)
    assert list(visible(db)) == [f"bill_due:{bill.id}:2026-03-15"]
    bill.paid = True
    db.commit()
    sync(db)
    assert visible(db) == {}
    at(monkeypatch, date(2026, 4, 15))
    sync(db)
    assert list(visible(db)) == [f"bill_due:{bill.id}:2026-04-15"]


def test_paying_bill_via_api_removes_notification(signed_in):
    bill = create_bill(signed_in, next_occurrence=days(0), frequency="weekly")
    assert [item["kind"] for item in feed(signed_in)["items"]] == ["bill_due"]
    assert signed_in.post(f"{RECURRING}/{bill['id']}/pay").status_code == 200
    assert feed(signed_in)["items"] == []


def test_deleting_bill_resolves(signed_in):
    bill = create_bill(signed_in, next_occurrence=days(-2))
    assert feed(signed_in)["unread_count"] == 1
    assert signed_in.delete(f"{RECURRING}/{bill['id']}").status_code == 204
    assert signed_in.post(f"{NOTIFICATIONS}/read-all").status_code == 204
    assert feed(signed_in)["items"] == []


def test_vienna_midnight(signed_in, db, monkeypatch):
    bill_row(db, MARCH)
    for moment, expected in (
        (datetime(2026, 3, 14, 22, 59, tzinfo=timezone.utc), ["bill_upcoming"]),
        (datetime(2026, 3, 14, 23, 0, tzinfo=timezone.utc), ["bill_due"]),
        (datetime(2026, 3, 15, 22, 59, tzinfo=timezone.utc), ["bill_due"]),
        (datetime(2026, 3, 15, 23, 0, tzinfo=timezone.utc), ["bill_overdue"]),
    ):
        monkeypatch.setattr("app.core.timeutil.utc_now", lambda moment=moment: moment)
        assert vienna_today() == moment.astimezone(VIENNA).date()
        set_reminder_days(db, 1)
        sync(db)
        assert kinds(db) == expected


@pytest.mark.parametrize(("offset", "expected"), [(0, []), (1, []), (-1, ["debt_overdue"])])
def test_debt_boundary(signed_in, offset, expected, db):
    add_debt(signed_in, due_on=days(offset))
    assert kinds(db) == expected


def test_debt_resolves_when_settled_or_deleted(signed_in, db):
    first = add_debt(signed_in, due_on=days(-1), amount="20.00")
    second = add_debt(signed_in, due_on=days(-2), person="Bob")
    assert len(kinds(db)) == 2
    assert repay(signed_in, first["id"], amount="10.00").status_code == 201
    assert len(kinds(db)) == 2
    assert repay(signed_in, first["id"], amount="10.00").status_code == 201
    assert list(visible(db)) == [f"debt_overdue:{second['id']}"]
    assert signed_in.delete(f"{DEBTS}/{second['id']}").status_code == 204
    assert visible(db) == {}


def test_debt_without_due_date_never_notifies(signed_in, db):
    add_debt(signed_in, due_on=None)
    assert visible(db) == {}


@pytest.mark.parametrize(("offset", "expected"), [(0, []), (1, []), (-1, ["goal_overdue"])])
def test_goal_boundary(signed_in, db, offset, expected):
    create_goal(signed_in, target_date=days(offset))
    assert kinds(db) == expected


def test_goal_resolves_when_achieved_or_deleted(signed_in, db):
    first = create_goal(signed_in, target_date=days(-1))
    second = create_goal(signed_in, target_date=days(-3), title="Bike")
    assert len(kinds(db)) == 2
    assert signed_in.post(f"{GOALS}/{first['id']}/achieve").status_code == 200
    assert list(visible(db)) == [f"goal_overdue:{second['id']}"]
    assert signed_in.delete(f"{GOALS}/{second['id']}").status_code == 204
    assert visible(db) == {}


@pytest.fixture
def march_budget(signed_in, db, monkeypatch):
    at(monkeypatch, MARCH)
    card = make_card(signed_in, amount="5000.00")
    return make_budget(signed_in), card


@pytest.mark.parametrize(
    ("spent", "expected"),
    [("79.99", []), ("80.00", ["budget_warning"]), ("99.99", ["budget_warning"]), ("100.00", ["budget_exceeded"]), ("150.00", ["budget_exceeded"])],
)
def test_budget_thresholds(signed_in, db, march_budget, spent, expected):
    add_transaction(signed_in, march_budget[1]["id"], amount=spent, category="Groceries", occurred_at="2026-03-10T12:00:00")
    sync(db)
    assert kinds(db) == expected


def test_budget_warning_is_replaced_by_exceeded(signed_in, db, march_budget):
    budget, card = march_budget
    add_transaction(signed_in, card["id"], amount="85.00", category="Groceries", occurred_at="2026-03-10T12:00:00")
    assert list(visible(db)) == [f"budget_warning:{budget['id']}:2026-03-01"]
    add_transaction(signed_in, card["id"], amount="20.00", category="Groceries", occurred_at="2026-03-11T12:00:00")
    assert list(visible(db)) == [f"budget_exceeded:{budget['id']}:2026-03-01"]


def test_budget_resolves_on_raise_delete_and_month_change(signed_in, db, march_budget, monkeypatch):
    budget, card = march_budget
    add_transaction(signed_in, card["id"], amount="120.00", category="Groceries", occurred_at="2026-03-10T12:00:00")
    assert kinds(db) == ["budget_exceeded"]
    assert signed_in.put(f"{BUDGETS}/{budget['id']}", json={"limit_amount": "1000.00"}).status_code == 200
    assert visible(db) == {}
    assert signed_in.put(f"{BUDGETS}/{budget['id']}", json={"limit_amount": "100.00"}).status_code == 200
    assert kinds(db) == ["budget_exceeded"]
    at(monkeypatch, date(2026, 4, 1))
    sync(db)
    assert visible(db) == {}
    at(monkeypatch, MARCH)
    sync(db)
    assert kinds(db) == ["budget_exceeded"]
    assert signed_in.delete(f"{BUDGETS}/{budget['id']}").status_code == 204
    assert visible(db) == {}


def test_params_are_structured_values_only(signed_in):
    create_bill(signed_in, title="Rent", amount="50.00", next_occurrence=days(0))
    params = feed(signed_in)["items"][0]["params"]
    assert params == {"title": "Rent", "amount": "50.00", "currency": "EUR", "due_on": days(0), "days": 0}


def test_list_ordering_unread_and_actions(signed_in):
    first = create_goal(signed_in, target_date=days(-1), title="First")
    create_goal(signed_in, target_date=days(-2), title="Second")
    body = feed(signed_in)
    assert [item["params"]["title"] for item in body["items"]] == ["Second", "First"]
    assert body["unread_count"] == 2
    target = body["items"][0]["id"]
    assert signed_in.post(f"{NOTIFICATIONS}/{target}/read").status_code == 204
    assert feed(signed_in)["unread_count"] == 1
    assert signed_in.post(f"{NOTIFICATIONS}/read-all").status_code == 204
    assert feed(signed_in)["unread_count"] == 0
    assert signed_in.post(f"{NOTIFICATIONS}/{target}/dismiss").status_code == 204
    assert [item["entity_id"] for item in feed(signed_in)["items"]] == [first["id"]]
    assert signed_in.post(f"{NOTIFICATIONS}/dismiss-all").status_code == 204
    assert feed(signed_in)["items"] == []


def test_paging_is_capped_at_fifty(signed_in, db):
    assert signed_in.get(NOTIFICATIONS, params={"limit": 51}).status_code == 422
    assert signed_in.get(NOTIFICATIONS, params={"limit": 0}).status_code == 422
    for index in range(3):
        bill_row(db, vienna_today(), title=f"Bill {index}")
    sync(db)
    page = signed_in.get(NOTIFICATIONS, params={"limit": 2, "offset": 1}).json()
    assert len(page["items"]) == 2
    assert page["unread_count"] == 3


def test_cross_user_isolation(signed_in, other_client):
    goal = create_goal(signed_in, target_date=days(-1))
    mine = feed(signed_in)["items"][0]
    assert feed(other_client) == {"items": [], "unread_count": 0}
    assert other_client.post(f"{NOTIFICATIONS}/{mine['id']}/read").status_code == 404
    assert other_client.post(f"{NOTIFICATIONS}/{mine['id']}/dismiss").status_code == 404
    other_client.post(f"{NOTIFICATIONS}/dismiss-all")
    assert feed(signed_in)["items"][0]["entity_id"] == goal["id"]
    create_goal(other_client, target_date=days(-1))
    assert [item["entity_id"] for item in feed(signed_in)["items"]] == [goal["id"]]


def test_on_demand_sync_is_rate_limited(signed_in, db):
    assert feed(signed_in)["items"] == []
    bill_row(db, vienna_today())
    assert feed(signed_in)["items"] == []
    db.execute(Notification.__table__.delete())
    entry = db.scalar(select(RateLimitEntry).where(RateLimitEntry.key.like("notif_sync:%")))
    entry.window_start = entry.window_start - timedelta(seconds=61)
    db.commit()
    assert [item["kind"] for item in feed(signed_in)["items"]] == ["bill_due"]


def test_write_routes_are_rate_limited(signed_in, monkeypatch):
    monkeypatch.setattr("app.services.notification.WRITE_LIMIT", 2)
    statuses = [signed_in.post(f"{NOTIFICATIONS}/read-all").status_code for _ in range(3)]
    assert statuses == [204, 204, 429]


def test_scheduler_job_generates_for_all_users_and_purges(signed_in, other_client, db, settings, migrated_engine):
    bill_row(db, vienna_today())
    old = datetime.now(timezone.utc) - timedelta(days=31)
    recent = datetime.now(timezone.utc) - timedelta(days=29)
    user_id = user_of(db).id
    db.add_all(
        [
            Notification(user_id=user_id, kind="x", entity_type="goal", entity_id=1, dedup_key=f"old:{index}", severity="info", params={}, resolved_at=old if index == 0 else None, dismissed_at=old if index == 1 else None)
            for index in range(2)
        ]
        + [Notification(user_id=user_id, kind="x", entity_type="goal", entity_id=2, dedup_key="recent", severity="info", params={}, resolved_at=recent)]
    )
    db.commit()
    make_scheduler(migrated_engine, settings)._remind(None, None)
    db.expire_all()
    keys = {row.dedup_key for row in db.scalars(select(Notification))}
    assert "old:0" not in keys and "old:1" not in keys and "recent" in keys
    assert any(key.startswith("bill_due:") for key in keys)


def test_query_count_is_independent_of_entity_count(signed_in, db, migrated_engine):
    def selects():
        statements = []

        def record(_connection, _cursor, statement, *_rest):
            if statement.lstrip().upper().startswith("SELECT"):
                statements.append(statement)

        event.listen(migrated_engine, "before_cursor_execute", record)
        try:
            sync(db)
        finally:
            event.remove(migrated_engine, "before_cursor_execute", record)
        return len(statements)

    bill_row(db, vienna_today())
    create_goal(signed_in, target_date=days(-1))
    add_debt(signed_in, due_on=days(-1))
    selects()
    small = selects()
    for index in range(10):
        bill_row(db, vienna_today(), title=f"Bill {index}")
        create_goal(signed_in, target_date=days(-1), title=f"Goal {index}")
        add_debt(signed_in, due_on=days(-1), person=f"Person {index}")
    selects()
    assert selects() == small
    assert small <= 12
