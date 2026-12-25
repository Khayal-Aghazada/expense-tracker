from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import create_app
from app.models.email_queue import EmailQueueItem
from tests.test_auth import OTHER_PASSWORD, arm_csrf, csrf_client, db, login, mailbox, register, verified
from tests.test_balance import add_transaction, make_card, signed_in

BUDGETS = "/api/budgets"
STATUS = "/api/budgets/status"
DASHBOARD = "/api/dashboard"
TRANSFERS = "/api/transfers"
CATEGORIES = "/api/categories"
OTHER_EMAIL = "other@example.com"
MARCH = "2026-03-15"


def freeze(monkeypatch, day):
    for module in ("budget", "notification"):
        monkeypatch.setattr(f"app.services.{module}.vienna_today", lambda: date.fromisoformat(day))


def make_budget(client, category="Groceries", limit="100.00", **overrides):
    response = client.post(BUDGETS, json={"category": category, "limit_amount": limit, **overrides})
    assert response.status_code == 201, response.text
    return response.json()


def spend(client, card, amount, category="Groceries", **overrides):
    return add_transaction(client, card["id"], amount=amount, category=category, **overrides)


def item(client, category="Groceries"):
    return next(entry for entry in client.get(STATUS).json()["items"] if entry["category"] == category)


def alerts(db):
    db.expire_all()
    return [row.subject for row in db.scalars(select(EmailQueueItem).where(EmailQueueItem.subject.like("Budget %")).order_by(EmailQueueItem.id))]


@pytest.fixture
def card(signed_in):
    return make_card(signed_in, amount="5000.00")


def test_budgets_require_authentication(client):
    assert client.get(BUDGETS).status_code == 401
    assert client.get(STATUS).status_code == 401


def test_crud_and_defaults(signed_in):
    created = make_budget(signed_in)
    assert (created["currency"], created["period"]) == ("EUR", "MONTHLY")
    assert signed_in.get(BUDGETS).json() == [created]
    updated = signed_in.put(f"{BUDGETS}/{created['id']}", json={"limit_amount": "250.00", "currency": "USD"})
    assert updated.json() == {**created, "limit_amount": "250.00", "currency": "USD"}
    assert signed_in.delete(f"{BUDGETS}/{created['id']}").status_code == 204
    assert signed_in.get(BUDGETS).json() == []


@pytest.mark.parametrize(
    ("overrides", "code"),
    [({"limit": "0"}, 422), ({"limit": "-5"}, 422), ({"category": "Salary"}, 422), ({"category": "Nope"}, 422), ({"currency": "GBP"}, 422)],
)
def test_validation(signed_in, overrides, code):
    payload = {"category": "Groceries", "limit_amount": "10.00", "currency": "EUR"}
    payload.update({"limit_amount": overrides["limit"]} if "limit" in overrides else overrides)
    assert signed_in.post(BUDGETS, json=payload).status_code == code


def test_one_budget_per_category(signed_in):
    make_budget(signed_in)
    assert signed_in.post(BUDGETS, json={"category": "Groceries", "limit_amount": "5.00"}).status_code == 409


def test_month_boundaries_use_vienna_time(signed_in, card, monkeypatch):
    freeze(monkeypatch, MARCH)
    make_budget(signed_in, limit="1000.00")
    spend(signed_in, card, "1.00", occurred_at="2026-02-28T23:59:00")
    spend(signed_in, card, "2.00", occurred_at="2026-03-01T00:00:00")
    spend(signed_in, card, "4.00", occurred_at="2026-03-31T23:59:00")
    spend(signed_in, card, "8.00", occurred_at="2026-04-01T00:00:00")
    assert item(signed_in)["spent"] == "6.00"


def test_conversion_to_budget_currency(signed_in, monkeypatch):
    freeze(monkeypatch, MARCH)
    manat = make_card(signed_in, label="Manat", amount="500.00", currency="AZN")
    make_budget(signed_in, limit="100.00", currency="EUR")
    spend(signed_in, manat, "10.00")
    assert item(signed_in)["spent"] == "5.46"


def test_transfers_and_income_excluded(signed_in, card, monkeypatch):
    freeze(monkeypatch, MARCH)
    other = make_card(signed_in, label="B", amount="0")
    make_budget(signed_in)
    spend(signed_in, card, "10.00")
    spend(signed_in, card, "500.00", type="INCOME", category="Salary")
    transfer = {"occurred_at": "2026-03-02T12:00:00", "from_card_id": card["id"], "to_card_id": other["id"], "amount_out": "300.00"}
    assert signed_in.post(TRANSFERS, json=transfer).status_code == 201
    assert item(signed_in)["spent"] == "10.00"


@pytest.mark.parametrize(
    ("steps", "percent", "state"),
    [
        (["79.99"], 79, "ok"),
        (["79.99", "0.01"], 80, "warning"),
        (["79.99", "0.01", "19.99"], 99, "warning"),
        (["79.99", "0.01", "19.99", "0.01"], 100, "exceeded"),
        (["250.00"], 250, "exceeded"),
    ],
)
def test_thresholds(signed_in, card, monkeypatch, steps, percent, state):
    freeze(monkeypatch, MARCH)
    make_budget(signed_in)
    for amount in steps:
        spend(signed_in, card, amount)
    found = item(signed_in)
    assert (found["percent"], found["state"]) == (percent, state)


def test_remaining_and_days_left(signed_in, card, monkeypatch):
    freeze(monkeypatch, "2026-03-10")
    make_budget(signed_in)
    spend(signed_in, card, "30.00")
    found = item(signed_in)
    assert (found["remaining"], found["days_left"]) == ("70.00", 21)
    assert (found["period_start"], found["period_end"]) == ("2026-03-01", "2026-03-31")
    assert "projected" not in found


def test_days_left_on_first_and_last_day(signed_in, monkeypatch):
    make_budget(signed_in)
    freeze(monkeypatch, "2026-03-01")
    assert item(signed_in)["days_left"] == 30
    freeze(monkeypatch, "2026-02-28")
    assert item(signed_in)["days_left"] == 0


def test_status_without_spending(signed_in, monkeypatch):
    freeze(monkeypatch, "2026-03-01")
    make_budget(signed_in)
    found = item(signed_in)
    assert (found["spent"], found["percent"], found["state"]) == ("0.00", 0, "ok")


def test_dashboard_summary(signed_in, card, monkeypatch):
    freeze(monkeypatch, MARCH)
    monkeypatch.setattr("app.services.dashboard.vienna_today", lambda: date.fromisoformat(MARCH))
    make_budget(signed_in, "Groceries")
    make_budget(signed_in, "Transport")
    make_budget(signed_in, "Shopping")
    spend(signed_in, card, "85.00", "Groceries")
    spend(signed_in, card, "120.00", "Transport")
    spend(signed_in, card, "10.00", "Shopping")
    assert signed_in.get(DASHBOARD).json()["budgets"] == {"warning": 1, "exceeded": 1}


def test_alert_sent_once_per_threshold(signed_in, db, card, monkeypatch):
    freeze(monkeypatch, MARCH)
    make_budget(signed_in)
    spend(signed_in, card, "50.00")
    assert alerts(db) == []
    spend(signed_in, card, "35.00")
    assert alerts(db) == ["Budget Groceries (Monthly): 80% reached"]
    spend(signed_in, card, "5.00")
    assert len(alerts(db)) == 1
    spend(signed_in, card, "10.00")
    assert alerts(db)[-1] == "Budget Groceries (Monthly): 100% reached"
    spend(signed_in, card, "10.00")
    assert len(alerts(db)) == 2


def test_direct_jump_sends_single_alert_and_no_later_warning(signed_in, db, card, monkeypatch):
    freeze(monkeypatch, MARCH)
    make_budget(signed_in)
    spend(signed_in, card, "150.00")
    spend(signed_in, card, "1.00")
    assert alerts(db) == ["Budget Groceries (Monthly): 100% reached"]


def test_alert_repeats_next_month(signed_in, db, card, monkeypatch):
    freeze(monkeypatch, MARCH)
    make_budget(signed_in)
    spend(signed_in, card, "90.00")
    freeze(monkeypatch, "2026-04-15")
    spend(signed_in, card, "90.00", occurred_at="2026-04-02T12:00:00")
    assert alerts(db) == ["Budget Groceries (Monthly): 80% reached"] * 2


def test_no_alert_for_other_category_or_income(signed_in, db, card, monkeypatch):
    freeze(monkeypatch, MARCH)
    make_budget(signed_in)
    spend(signed_in, card, "500.00", "Transport")
    spend(signed_in, card, "500.00", "Salary", type="INCOME")
    assert alerts(db) == []


def test_deleting_category_removes_budget(signed_in):
    make_budget(signed_in, "Transport")
    category = next(row for row in signed_in.get(CATEGORIES).json() if row["name"] == "Transport")
    assert signed_in.delete(f"{CATEGORIES}/{category['id']}").status_code == 204
    assert signed_in.get(BUDGETS).json() == []


def test_cross_user_access_returns_404(signed_in, settings, migrated_engine, mailbox, monkeypatch):
    freeze(monkeypatch, MARCH)
    created = make_budget(signed_in)
    with TestClient(create_app(settings, migrated_engine), base_url="http://localhost") as other:
        arm_csrf(other)
        register(other, OTHER_EMAIL, OTHER_PASSWORD)
        other.post("/api/auth/verify-email", json={"token": mailbox(OTHER_EMAIL)[-1]})
        login(other, OTHER_EMAIL, OTHER_PASSWORD)
        url = f"{BUDGETS}/{created['id']}"
        assert other.put(url, json={"limit_amount": "1.00"}).status_code == 404
        assert other.delete(url).status_code == 404
        assert other.get(BUDGETS).json() == []
        assert other.get(STATUS).json()["items"] == []
        make_budget(other)
    assert signed_in.get(BUDGETS).json() == [created]


def test_total_budget_counts_all_categories(signed_in, card, monkeypatch):
    freeze(monkeypatch, MARCH)
    make_budget(signed_in, category="__TOTAL__", limit="100.00")
    spend(signed_in, card, "30.00", category="Groceries", occurred_at="2026-03-10T10:00:00")
    spend(signed_in, card, "20.00", category="Transport", occurred_at="2026-03-11T10:00:00")
    assert item(signed_in, "__TOTAL__")["spent"] == "50.00"
