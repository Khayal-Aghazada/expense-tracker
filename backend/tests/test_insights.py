from datetime import date, timedelta

import pytest
from sqlalchemy import delete, select

from app.core.crypto import Cipher
from app.models.email_queue import EmailQueueItem
from app.models.job_lock import JobLock
from app.services import report
from app.services.insight_rules import MAX_INSIGHTS
from tests.test_auth import csrf_client, db, login, mailbox, verified
from tests.test_balance import add_transaction, make_card, signed_in
from tests.test_reminders import REPORT_SUBJECT, make_scheduler, queued, vienna
from tests.test_transfers import add_transfer

INSIGHTS = "/api/insights"
DASHBOARD = "/api/dashboard"
MARCH = {"month": "2026-03"}


@pytest.fixture
def freeze(monkeypatch):
    def apply(day: date) -> None:
        monkeypatch.setattr("app.services.insights.vienna_today", lambda: day)

    return apply


@pytest.fixture
def card(signed_in):
    return make_card(signed_in, amount="100000.00")


def spend(client, card_id, day, amount, category="Groceries", time="12:00:00", **extra):
    return add_transaction(client, card_id, occurred_at=f"{day}T{time}", amount=amount, category=category, **extra)


def earn(client, card_id, day, amount):
    return spend(client, card_id, day, amount, category="Salary", type="INCOME")


def fetch(client, **params):
    response = client.get(INSIGHTS, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def codes(body):
    return [item["code"] for item in body["items"]]


def find(body, code):
    return next(item for item in body["items"] if item["code"] == code)


def rich_march(client, card_id):
    for day in ("2026-02-02", "2026-02-03", "2026-02-04"):
        spend(client, card_id, day, "10.00", "Entertainment")
        spend(client, card_id, day, "40.00", "Groceries")
    for day in ("2026-03-02", "2026-03-03", "2026-03-04"):
        spend(client, card_id, day, "30.00", "Entertainment")
        spend(client, card_id, day, "25.00", "Groceries")
    earn(client, card_id, "2026-03-05", "1000.00")


def test_requires_authentication(client):
    assert client.get(INSIGHTS).status_code == 401


@pytest.mark.parametrize("month", ["2026-13", "abc", "2026-3-1", "2026"])
def test_rejects_invalid_month(signed_in, month):
    assert signed_in.get(INSIGHTS, params={"month": month}).status_code == 422


def test_empty_month_has_no_insights(signed_in, freeze):
    freeze(date(2026, 3, 10))
    body = fetch(signed_in)
    assert body == {"month": "2026-03", "currency": "EUR", "items": []}


def test_future_month_is_empty(signed_in, card):
    spend(signed_in, card["id"], "2026-03-05", "10.00")
    assert fetch(signed_in, month="2099-01")["items"] == []


def test_first_day_of_month_only_reports_what_is_meaningful(signed_in, card, freeze):
    freeze(date(2026, 3, 1))
    spend(signed_in, card["id"], "2026-03-01", "12.00")
    body = fetch(signed_in)
    assert codes(body) == ["biggest_expense"]
    assert find(body, "biggest_expense")["params"] == {"category": "Groceries", "amount": "12.00", "date": "2026-03-01"}


def test_single_transaction_in_closed_month(signed_in, card):
    spend(signed_in, card["id"], "2026-03-05", "40.00")
    body = fetch(signed_in, **MARCH)
    assert set(codes(body)) == {"biggest_expense", "daily_average", "no_spend_days"}
    assert find(body, "no_spend_days")["params"] == {"count": 30, "days": 31}
    assert find(body, "daily_average")["params"] == {"average": "1.29", "projected": "40.00"}


def test_zero_income_has_no_savings_rate(signed_in, card):
    spend(signed_in, card["id"], "2026-03-05", "40.00")
    assert "savings_rate" not in codes(fetch(signed_in, **MARCH))


def test_savings_rate_with_income(signed_in, card):
    earn(signed_in, card["id"], "2026-03-02", "200.00")
    spend(signed_in, card["id"], "2026-03-05", "50.00")
    item = find(fetch(signed_in, **MARCH), "savings_rate")
    assert item["severity"] == "good"
    assert item["params"] == {"percent": "75.0", "net": "150.00", "income": "200.00"}


def test_overspending_is_a_warning(signed_in, card):
    earn(signed_in, card["id"], "2026-03-02", "100.00")
    spend(signed_in, card["id"], "2026-03-05", "150.00")
    item = find(fetch(signed_in, **MARCH), "savings_rate")
    assert item["severity"] == "warning"
    assert item["params"]["net"] == "-50.00"


def test_previous_month_shorter_is_compared_in_full(signed_in, card, freeze):
    freeze(date(2026, 3, 31))
    spend(signed_in, card["id"], "2026-02-28", "100.00")
    spend(signed_in, card["id"], "2026-03-01", "150.00")
    item = find(fetch(signed_in), "total_up")
    assert item["severity"] == "warning"
    assert item["params"] == {"percent": "50.0", "amount": "50.00", "current": "150.00", "previous": "100.00"}


def test_current_month_compares_same_days_only(signed_in, card, freeze):
    freeze(date(2026, 3, 10))
    spend(signed_in, card["id"], "2026-02-05", "100.00")
    spend(signed_in, card["id"], "2026-02-20", "900.00")
    spend(signed_in, card["id"], "2026-03-05", "50.00")
    item = find(fetch(signed_in), "total_down")
    assert item["severity"] == "good"
    assert item["params"]["previous"] == "100.00"
    assert item["params"]["percent"] == "50.0"


def test_category_increase_and_decrease(signed_in, card, freeze):
    freeze(date(2026, 3, 10))
    rich_march(signed_in, card["id"])
    body = fetch(signed_in)
    assert find(body, "category_increase")["params"] == {"category": "Entertainment", "amount": "60.00", "percent": "200.0"}
    assert find(body, "category_decrease")["params"] == {"category": "Groceries", "amount": "45.00", "percent": "37.5"}
    assert find(body, "category_increase")["severity"] == "warning"
    assert find(body, "category_decrease")["severity"] == "good"


def test_small_or_rare_categories_are_ignored(signed_in, card, freeze):
    freeze(date(2026, 3, 10))
    for day in ("2026-02-02", "2026-02-03"):
        spend(signed_in, card["id"], day, "15.00", "Shopping")
    for day in ("2026-03-02", "2026-03-03"):
        spend(signed_in, card["id"], day, "60.00", "Shopping")
    for day in ("2026-02-02", "2026-02-03", "2026-02-04"):
        spend(signed_in, card["id"], day, "5.00", "Transport")
    for day in ("2026-03-02", "2026-03-03", "2026-03-04"):
        spend(signed_in, card["id"], day, "6.00", "Transport")
    body = fetch(signed_in)
    assert "category_increase" not in codes(body)
    assert "category_decrease" not in codes(body)


def test_category_dropping_to_zero_is_reported(signed_in, card, freeze):
    freeze(date(2026, 3, 10))
    for day in ("2026-02-02", "2026-02-03", "2026-02-04"):
        spend(signed_in, card["id"], day, "20.00", "Shopping")
    spend(signed_in, card["id"], "2026-03-02", "5.00", "Transport")
    assert find(fetch(signed_in), "category_decrease")["params"] == {"category": "Shopping", "amount": "60.00", "percent": "100.0"}


def test_top_category_needs_two_categories(signed_in, card):
    spend(signed_in, card["id"], "2026-03-05", "30.00", "Groceries")
    assert "top_category" not in codes(fetch(signed_in, **MARCH))
    spend(signed_in, card["id"], "2026-03-06", "10.00", "Transport")
    assert find(fetch(signed_in, **MARCH), "top_category")["params"] == {"category": "Groceries", "amount": "30.00", "percent": "75.0"}


def test_busiest_weekday(signed_in, card):
    spend(signed_in, card["id"], "2026-03-02", "10.00")
    spend(signed_in, card["id"], "2026-03-09", "10.00")
    spend(signed_in, card["id"], "2026-03-04", "5.00")
    assert find(fetch(signed_in, **MARCH), "busiest_weekday")["params"] == {"weekday": 0, "amount": "20.00"}


def test_busiest_weekday_needs_two_weekdays(signed_in, card):
    spend(signed_in, card["id"], "2026-03-02", "10.00")
    spend(signed_in, card["id"], "2026-03-09", "10.00")
    assert "busiest_weekday" not in codes(fetch(signed_in, **MARCH))


def test_no_spend_days_ignore_income_days(signed_in, card):
    spend(signed_in, card["id"], "2026-03-02", "10.00")
    earn(signed_in, card["id"], "2026-03-03", "10.00")
    assert find(fetch(signed_in, **MARCH), "no_spend_days")["params"] == {"count": 30, "days": 31}


def test_projection_for_current_month(signed_in, card, freeze):
    freeze(date(2026, 3, 10))
    spend(signed_in, card["id"], "2026-03-02", "100.00")
    assert find(fetch(signed_in), "daily_average")["params"] == {"average": "10.00", "projected": "310.00"}


def test_transfers_are_excluded(signed_in, card):
    other = make_card(signed_in, label="Other", amount="0.00")
    spend(signed_in, card["id"], "2026-03-05", "40.00")
    before = fetch(signed_in, **MARCH)
    add_transfer(signed_in, card["id"], other["id"], occurred_at="2026-03-06T12:00:00", amount_out="500.00")
    assert fetch(signed_in, **MARCH) == before


def test_amounts_are_converted_to_preferred_currency(signed_in):
    manat = make_card(signed_in, label="Manat", currency="AZN", amount="1000.00")
    spend(signed_in, manat["id"], "2026-03-05", "100.00")
    assert find(fetch(signed_in, **MARCH), "biggest_expense")["params"]["amount"] == "54.63"


def test_biggest_expense_compares_converted_amounts(signed_in, card):
    manat = make_card(signed_in, label="Manat", currency="AZN", amount="1000.00")
    spend(signed_in, manat["id"], "2026-03-05", "100.00", "Transport")
    spend(signed_in, card["id"], "2026-03-06", "60.00", "Shopping")
    assert find(fetch(signed_in, **MARCH), "biggest_expense")["params"]["category"] == "Shopping"


def test_month_boundaries_use_vienna_time(signed_in, card):
    spend(signed_in, card["id"], "2026-02-28", "70.00", time="23:30:00")
    spend(signed_in, card["id"], "2026-03-01", "12.00", time="00:30:00")
    spend(signed_in, card["id"], "2026-03-31", "9.00", time="23:30:00")
    spend(signed_in, card["id"], "2026-04-01", "99.00", time="00:30:00")
    body = fetch(signed_in, **MARCH)
    assert find(body, "biggest_expense")["params"] == {"category": "Groceries", "amount": "12.00", "date": "2026-03-01"}
    assert find(body, "total_down")["params"] == {"percent": "70.0", "amount": "49.00", "current": "21.00", "previous": "70.00"}


def test_ranking_and_limit(signed_in, card, freeze):
    freeze(date(2026, 3, 10))
    rich_march(signed_in, card["id"])
    body = fetch(signed_in)
    assert len(body["items"]) == MAX_INSIGHTS
    assert codes(body) == ["category_increase", "category_decrease", "total_up", "savings_rate", "daily_average", "top_category"]


def test_dashboard_includes_top_three(signed_in, card, freeze):
    freeze(date(2026, 3, 10))
    rich_march(signed_in, card["id"])
    assert signed_in.get(DASHBOARD).json()["insights"] == fetch(signed_in)["items"][:3]


def test_users_do_not_see_each_others_data(signed_in, card, settings, migrated_engine, mailbox):
    from tests.test_auth import arm_csrf, register
    from tests.test_transfers import OTHER_EMAIL, OTHER_PASSWORD
    from app.main import create_app
    from fastapi.testclient import TestClient

    spend(signed_in, card["id"], "2026-03-05", "40.00")
    with TestClient(create_app(settings, migrated_engine)) as other:
        arm_csrf(other)
        register(other, OTHER_EMAIL, OTHER_PASSWORD)
        assert other.get(INSIGHTS, params=MARCH).status_code == 401


def queued_bodies(db, settings):
    db.expire_all()
    cipher = Cipher(settings.fernet_key_list)
    return [cipher.decrypt(item.body) for item in db.scalars(select(EmailQueueItem).where(EmailQueueItem.subject == REPORT_SUBJECT))]


def test_monthly_email_lists_insights_once(signed_in, card, db, migrated_engine, settings, monkeypatch):
    sections = []
    original = report.render_sections
    monkeypatch.setattr(report, "render_sections", lambda title, parts: sections.append((title, [part.heading for part in parts])) or original(title, parts))
    spend(signed_in, card["id"], "2026-10-05", "40.00")
    spend(signed_in, card["id"], "2026-10-06", "10.00", "Transport")
    scheduler = make_scheduler(migrated_engine, settings)
    scheduler.tick(vienna(2026, 11, 2, 9))
    monthly = [body for body in queued_bodies(db, settings) if "Insights:" in body]
    assert len(monthly) == 1
    assert "- Biggest expense: 40.00 EUR on Groceries (2026-10-05)." in monthly[0]
    assert any(title.endswith("2026-10-01 - 2026-10-31") and "Insights" in headings for title, headings in sections)
    db.execute(delete(JobLock).where(JobLock.name == "monthly_report"))
    db.commit()
    before = queued(db, REPORT_SUBJECT)
    scheduler.tick(vienna(2026, 11, 2, 9, 1))
    assert queued(db, REPORT_SUBJECT) == before


def test_monthly_email_without_data_has_no_insights_section(signed_in, db, migrated_engine, settings):
    make_scheduler(migrated_engine, settings).tick(vienna(2026, 11, 2, 9))
    assert not any("Insights:" in body for body in queued_bodies(db, settings))
    assert queued(db, REPORT_SUBJECT) == 2
