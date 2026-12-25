from datetime import date

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import alembic_config
from app.main import create_app
from app.models.audit import AuditLog
from tests.test_auth import OTHER_PASSWORD, arm_csrf, csrf_client, db, login, mailbox, register, verified
from tests.test_balance import make_card, signed_in
from tests.test_budgets import BUDGETS, OTHER_EMAIL, STATUS, TRANSFERS, alerts, card, freeze, item, make_budget, spend
from tests.test_notifications import at, kinds, sync, visible

WEEKLY = {"period": "WEEKLY"}


def weekly_item(client, category="Groceries"):
    return next(entry for entry in client.get(STATUS).json()["items"] if entry["category"] == category and entry["period"] == "WEEKLY")


def spent_in_week(client, card, today, entries, monkeypatch):
    freeze(monkeypatch, today)
    make_budget(client, limit="1000.00", **WEEKLY)
    for amount, at_time in entries:
        spend(client, card, amount, occurred_at=at_time)
    return weekly_item(client)


@pytest.mark.parametrize(
    ("today", "entries", "spent", "start", "end", "days_left"),
    [
        (
            "2026-03-18",
            [("1.00", "2026-03-15T23:59:00"), ("2.00", "2026-03-16T00:00:00"), ("4.00", "2026-03-22T23:59:00"), ("8.00", "2026-03-23T00:00:00")],
            "6.00",
            "2026-03-16",
            "2026-03-22",
            4,
        ),
        ("2026-03-16", [("2.00", "2026-03-16T00:00:00")], "2.00", "2026-03-16", "2026-03-22", 6),
        ("2026-03-22", [("4.00", "2026-03-22T23:59:00")], "4.00", "2026-03-16", "2026-03-22", 0),
        (
            "2026-03-25",
            [("1.00", "2026-03-22T23:59:00"), ("2.00", "2026-03-23T00:00:00"), ("4.00", "2026-03-29T23:59:00"), ("8.00", "2026-03-30T00:00:00")],
            "6.00",
            "2026-03-23",
            "2026-03-29",
            4,
        ),
        (
            "2026-10-21",
            [("1.00", "2026-10-18T23:59:00"), ("2.00", "2026-10-19T00:00:00"), ("4.00", "2026-10-25T23:59:00"), ("8.00", "2026-10-26T00:00:00")],
            "6.00",
            "2026-10-19",
            "2026-10-25",
            4,
        ),
        (
            "2026-04-01",
            [("1.00", "2026-03-29T23:59:00"), ("2.00", "2026-03-30T00:00:00"), ("4.00", "2026-03-31T12:00:00"), ("8.00", "2026-04-05T23:59:00"), ("16.00", "2026-04-06T00:00:00")],
            "14.00",
            "2026-03-30",
            "2026-04-05",
            4,
        ),
        (
            "2026-01-01",
            [("1.00", "2025-12-28T23:59:00"), ("2.00", "2025-12-29T00:00:00"), ("4.00", "2026-01-04T23:59:00"), ("8.00", "2026-01-05T00:00:00")],
            "6.00",
            "2025-12-29",
            "2026-01-04",
            3,
        ),
    ],
)
def test_weekly_boundaries(signed_in, card, monkeypatch, today, entries, spent, start, end, days_left):
    found = spent_in_week(signed_in, card, today, entries, monkeypatch)
    assert (found["spent"], found["period_start"], found["period_end"], found["days_left"]) == (spent, start, end, days_left)


def test_monthly_budget_is_unchanged_by_week_logic(signed_in, card, monkeypatch):
    freeze(monkeypatch, "2026-03-18")
    make_budget(signed_in, limit="1000.00")
    spend(signed_in, card, "1.00", occurred_at="2026-02-28T23:59:00")
    spend(signed_in, card, "2.00", occurred_at="2026-03-01T00:00:00")
    spend(signed_in, card, "4.00", occurred_at="2026-03-31T23:59:00")
    spend(signed_in, card, "8.00", occurred_at="2026-04-01T00:00:00")
    found = item(signed_in)
    assert (found["period"], found["spent"], found["period_start"], found["period_end"], found["days_left"]) == ("MONTHLY", "6.00", "2026-03-01", "2026-03-31", 13)


def test_category_with_both_periods(signed_in, card, monkeypatch):
    freeze(monkeypatch, "2026-03-18")
    monthly = make_budget(signed_in, limit="100.00")
    weekly = make_budget(signed_in, limit="20.00", **WEEKLY)
    spend(signed_in, card, "10.00", occurred_at="2026-03-02T12:00:00")
    spend(signed_in, card, "5.00", occurred_at="2026-03-17T12:00:00")
    items = signed_in.get(STATUS).json()["items"]
    assert [(entry["id"], entry["period"], entry["spent"]) for entry in items] == [(weekly["id"], "WEEKLY", "5.00"), (monthly["id"], "MONTHLY", "15.00")]
    assert signed_in.post(BUDGETS, json={"category": "Groceries", "limit_amount": "5.00", **WEEKLY}).status_code == 409
    assert signed_in.post(BUDGETS, json={"category": "Groceries", "limit_amount": "5.00", "period": "DAILY"}).status_code == 422


@pytest.mark.parametrize(
    ("steps", "percent", "state"),
    [(["79.99"], 79, "ok"), (["80.00"], 80, "warning"), (["99.99"], 99, "warning"), (["100.00"], 100, "exceeded"), (["99.99", "0.01"], 100, "exceeded")],
)
@pytest.mark.parametrize("period", ["WEEKLY", "MONTHLY"])
def test_threshold_maths_per_period(signed_in, card, monkeypatch, period, steps, percent, state):
    freeze(monkeypatch, "2026-03-18")
    make_budget(signed_in, period=period)
    for amount in steps:
        spend(signed_in, card, amount, occurred_at="2026-03-17T12:00:00")
    found = next(entry for entry in signed_in.get(STATUS).json()["items"] if entry["period"] == period)
    assert (found["percent"], found["state"]) == (percent, state)


def test_transfers_and_income_excluded_for_weekly(signed_in, card, monkeypatch):
    freeze(monkeypatch, "2026-03-18")
    other = make_card(signed_in, label="B", amount="0")
    make_budget(signed_in, **WEEKLY)
    spend(signed_in, card, "10.00", occurred_at="2026-03-17T12:00:00")
    spend(signed_in, card, "500.00", category="Salary", type="INCOME", occurred_at="2026-03-17T12:00:00")
    transfer = {"occurred_at": "2026-03-17T12:00:00", "from_card_id": card["id"], "to_card_id": other["id"], "amount_out": "300.00"}
    assert signed_in.post(TRANSFERS, json=transfer).status_code == 201
    assert weekly_item(signed_in)["spent"] == "10.00"


def test_dashboard_summary_counts_both_periods(signed_in, card, monkeypatch):
    freeze(monkeypatch, "2026-03-18")
    monkeypatch.setattr("app.services.dashboard.vienna_today", lambda: date(2026, 3, 18))
    make_budget(signed_in, limit="100.00")
    make_budget(signed_in, limit="20.00", **WEEKLY)
    spend(signed_in, card, "85.00", occurred_at="2026-03-02T12:00:00")
    spend(signed_in, card, "25.00", occurred_at="2026-03-17T12:00:00")
    assert signed_in.get("/api/dashboard").json()["budgets"] == {"warning": 0, "exceeded": 2}


def test_email_dedup_and_rollover_per_period(signed_in, db, card, monkeypatch):
    freeze(monkeypatch, "2026-03-18")
    make_budget(signed_in, **WEEKLY)
    spend(signed_in, card, "90.00", occurred_at="2026-03-17T12:00:00")
    spend(signed_in, card, "1.00", occurred_at="2026-03-17T13:00:00")
    assert alerts(db) == ["Budget Groceries (Weekly): 80% reached"]
    freeze(monkeypatch, "2026-03-25")
    spend(signed_in, card, "90.00", occurred_at="2026-03-24T12:00:00")
    spend(signed_in, card, "1.00", occurred_at="2026-03-24T13:00:00")
    assert alerts(db) == ["Budget Groceries (Weekly): 80% reached"] * 2


def test_weekly_and_monthly_alert_independently(signed_in, db, card, monkeypatch):
    freeze(monkeypatch, "2026-03-18")
    make_budget(signed_in, limit="100.00")
    make_budget(signed_in, limit="20.00", **WEEKLY)
    spend(signed_in, card, "85.00", occurred_at="2026-03-17T12:00:00")
    assert alerts(db) == ["Budget Groceries (Weekly): 100% reached", "Budget Groceries (Monthly): 80% reached"]


def test_notifications_are_keyed_by_period_start_and_resolve_on_rollover(signed_in, db, card, monkeypatch):
    at(monkeypatch, date(2026, 3, 18))
    budget = make_budget(signed_in, **WEEKLY)
    spend(signed_in, card, "85.00", occurred_at="2026-03-17T12:00:00")
    assert list(visible(db)) == [f"budget_warning:{budget['id']}:2026-03-16"]
    at(monkeypatch, date(2026, 3, 25))
    sync(db)
    assert visible(db) == {}
    spend(signed_in, card, "120.00", occurred_at="2026-03-24T12:00:00")
    assert list(visible(db)) == [f"budget_exceeded:{budget['id']}:2026-03-23"]


def test_notification_params_name_the_period(signed_in, db, card, monkeypatch):
    at(monkeypatch, date(2026, 3, 18))
    make_budget(signed_in, **WEEKLY)
    spend(signed_in, card, "85.00", occurred_at="2026-03-17T12:00:00")
    row = sync(db).rows.list_visible(0, 10)[0]
    assert (row.params["period"], row.params["period_start"]) == ("WEEKLY", "2026-03-16")


def test_changing_period_recalculates_and_clears_alerts(signed_in, db, card, monkeypatch):
    at(monkeypatch, date(2026, 3, 18))
    budget = make_budget(signed_in)
    spend(signed_in, card, "90.00", occurred_at="2026-03-02T12:00:00")
    assert kinds(db) == ["budget_warning"] and len(alerts(db)) == 1
    changed = signed_in.put(f"{BUDGETS}/{budget['id']}", json={"limit_amount": "100.00", **WEEKLY})
    assert changed.json()["period"] == "WEEKLY"
    found = weekly_item(signed_in)
    assert (found["spent"], found["state"], found["period_start"]) == ("0.00", "ok", "2026-03-16")
    assert visible(db) == {}
    spend(signed_in, card, "85.00", occurred_at="2026-03-17T12:00:00")
    assert len(alerts(db)) == 2


def test_changing_period_to_existing_one_conflicts(signed_in):
    make_budget(signed_in)
    weekly = make_budget(signed_in, **WEEKLY)
    assert signed_in.put(f"{BUDGETS}/{weekly['id']}", json={"limit_amount": "5.00", "period": "MONTHLY"}).status_code == 409


def test_update_without_period_keeps_it(signed_in):
    weekly = make_budget(signed_in, **WEEKLY)
    assert signed_in.put(f"{BUDGETS}/{weekly['id']}", json={"limit_amount": "5.00"}).json()["period"] == "WEEKLY"


def test_deleting_clears_alerts_and_audits(signed_in, db, card, monkeypatch):
    at(monkeypatch, date(2026, 3, 18))
    budget = make_budget(signed_in, **WEEKLY)
    spend(signed_in, card, "85.00", occurred_at="2026-03-17T12:00:00")
    signed_in.put(f"{BUDGETS}/{budget['id']}", json={"limit_amount": "200.00"})
    signed_in.delete(f"{BUDGETS}/{budget['id']}")
    assert visible(db) == {}
    db.expire_all()
    events = [row.event for row in db.scalars(select(AuditLog).order_by(AuditLog.id))]
    assert [event for event in events if event.startswith("budget_")] == ["budget_create", "budget_update", "budget_delete"]


def test_other_user_cannot_touch_weekly_budget(signed_in, settings, migrated_engine, mailbox):
    created = make_budget(signed_in, **WEEKLY)
    with TestClient(create_app(settings, migrated_engine), base_url="http://localhost") as other:
        arm_csrf(other)
        register(other, OTHER_EMAIL, OTHER_PASSWORD)
        other.post("/api/auth/verify-email", json={"token": mailbox(OTHER_EMAIL)[-1]})
        login(other, OTHER_EMAIL, OTHER_PASSWORD)
        url = f"{BUDGETS}/{created['id']}"
        assert other.put(url, json={"limit_amount": "1.00", "period": "MONTHLY"}).status_code == 404
        assert other.get(STATUS).json()["items"] == []
    assert weekly_item(signed_in)["id"] == created["id"]


def test_migration_defaults_existing_budgets_to_monthly(engine):
    config = alembic_config()
    config.attributes["engine"] = engine
    command.upgrade(config, "0023")
    with Session(engine) as db:
        db.execute(
            text(
                "INSERT INTO users (email, password_hash, is_verified, is_active, preferred_currency, reminder_days, totp_enabled, failed_logins, lockout_level, created_at) VALUES "
                "('a@example.com', 'x', 0, 1, 'EUR', 3, 0, 0, 0, '2026-01-01 00:00:00'), ('b@example.com', 'x', 0, 1, 'EUR', 3, 0, 0, 0, '2026-01-01 00:00:00')"
            )
        )
        db.execute(
            text(
                "INSERT INTO budgets (user_id, category, limit_amount, currency, created_at) VALUES "
                "(1, 'Groceries', 10000, 'EUR', '2026-01-01 00:00:00'), (1, 'Transport', 5000, 'EUR', '2026-01-01 00:00:00'), (2, 'Groceries', 7000, 'EUR', '2026-01-01 00:00:00')"
            )
        )
        db.commit()
    command.upgrade(config, "head")
    with Session(engine) as db:
        rows = db.execute(text("SELECT user_id, category, period, limit_amount FROM budgets ORDER BY id")).all()
        assert rows == [(1, "Groceries", "MONTHLY", 10000), (1, "Transport", "MONTHLY", 5000), (2, "Groceries", "MONTHLY", 7000)]
        db.execute(text("INSERT INTO budgets (user_id, category, period, limit_amount, currency, created_at) VALUES (1, 'Groceries', 'WEEKLY', 2000, 'EUR', '2026-01-01 00:00:00')"))
        db.commit()
        with pytest.raises(IntegrityError):
            db.execute(text("INSERT INTO budgets (user_id, category, period, limit_amount, currency, created_at) VALUES (1, 'Groceries', 'WEEKLY', 1, 'EUR', '2026-01-01 00:00:00')"))
