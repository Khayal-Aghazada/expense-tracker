from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.core.crypto import Cipher
from app.core.timeutil import vienna_today
from app.models.user import User
from app.repositories.aggregate import AggregateRepository
from app.schemas.card import CardCreate
from app.schemas.transaction import TransactionCreate
from app.services.card import CardService
from app.services.transaction import TransactionService
from tests.test_auth import csrf_client, db, login, mailbox, verified
from tests.test_balance import add_transaction, make_card, signed_in

DASHBOARD = "/api/dashboard"
GOALS = "/api/goals"
MARCH = {"date_from": "2026-03-01", "date_to": "2026-03-31"}


@pytest.fixture
def march_data(signed_in):
    eur = make_card(signed_in, label="Euro", currency="EUR")
    azn = make_card(signed_in, label="Manat", currency="AZN")
    add_transaction(signed_in, eur["id"], type="INCOME", amount="100.00", category="Salary")
    add_transaction(signed_in, eur["id"], amount="25.50", category="Groceries")
    add_transaction(signed_in, azn["id"], amount="100.00", category="Groceries", occurred_at="2026-03-02T09:00:00")
    add_transaction(signed_in, eur["id"], amount="40.00", occurred_at="2026-04-01T09:00:00")
    return signed_in


def test_dashboard_requires_authentication(client):
    assert client.get(DASHBOARD).status_code == 401


def test_summary_converts_and_respects_range(march_data):
    body = march_data.get(DASHBOARD, params=MARCH).json()
    assert body["currency"] == "EUR"
    assert body["summary"] == {"income": "100.00", "expenses": "80.13", "net": "19.87"}


def test_summary_without_filter_covers_everything(march_data):
    assert march_data.get(DASHBOARD).json()["summary"]["expenses"] == "120.13"


def test_currency_parameter_overrides_preferred(march_data):
    body = march_data.get(DASHBOARD, params={**MARCH, "currency": "USD"}).json()
    assert body["currency"] == "USD"
    assert Decimal(body["summary"]["income"]) == Decimal("108.00")


def test_range_is_swapped_when_reversed(march_data):
    body = march_data.get(DASHBOARD, params={"date_from": "2026-03-31", "date_to": "2026-03-01"}).json()
    assert body["summary"]["income"] == "100.00"


def test_daily_series_has_only_days_with_data(march_data):
    daily = march_data.get(DASHBOARD, params=MARCH).json()["daily"]
    assert daily == [
        {"date": "2026-03-01", "income": "100.00", "expense": "25.50"},
        {"date": "2026-03-02", "income": "0.00", "expense": "54.63"},
    ]


def test_daily_uses_vienna_day_boundary(signed_in):
    card = make_card(signed_in)
    add_transaction(signed_in, card["id"], occurred_at="2026-03-01T00:30:00", amount="5.00")
    add_transaction(signed_in, card["id"], occurred_at="2026-03-01T23:30:00", amount="7.00")
    daily = signed_in.get(DASHBOARD, params={"date_from": "2026-03-01", "date_to": "2026-03-01"}).json()["daily"]
    assert daily == [{"date": "2026-03-01", "income": "0.00", "expense": "12.00"}]


def test_monthly_series_groups_by_month(march_data):
    monthly = march_data.get(DASHBOARD, params={"date_from": "2026-03-01", "date_to": "2026-04-30"}).json()["monthly"]
    assert [(point["month"], point["expense"]) for point in monthly] == [("2026-03", "80.13"), ("2026-04", "40.00")]


def test_categories_are_converted_and_typed(march_data):
    categories = march_data.get(DASHBOARD, params=MARCH).json()["categories"]
    assert categories == [
        {"category": "Groceries", "type": "EXPENSE", "amount": "80.13"},
        {"category": "Salary", "type": "INCOME", "amount": "100.00"},
    ]


def test_default_window_and_comparisons_use_today(signed_in):
    card = make_card(signed_in)
    today = vienna_today()
    add_transaction(signed_in, card["id"], occurred_at=f"{today.isoformat()}T12:00:00", amount="30.00")
    body = signed_in.get(DASHBOARD).json()
    assert [point["date"] for point in body["daily"]] == [today.isoformat()]
    assert body["month_over_month"] == {"current": "30.00", "previous": "0.00", "change_percent": None}
    assert body["week_over_week"]["current"] == "30.00"
    assert body["monthly"][-1]["month"] == today.strftime("%Y-%m")


def test_change_percent_against_previous_week(signed_in):
    card = make_card(signed_in)
    today = vienna_today()
    week_start = today.fromordinal(today.toordinal() - today.weekday())
    previous = week_start.fromordinal(week_start.toordinal() - 7)
    add_transaction(signed_in, card["id"], occurred_at=f"{previous.isoformat()}T12:00:00", amount="100.00")
    add_transaction(signed_in, card["id"], occurred_at=f"{today.isoformat()}T12:00:00", amount="150.00")
    comparison = signed_in.get(DASHBOARD).json()["week_over_week"]
    assert comparison == {"current": "150.00", "previous": "100.00", "change_percent": "50.0"}


def test_future_spendings_sum_open_goals_only(signed_in):
    base = {"target_date": "2027-01-01"}
    signed_in.post(GOALS, json={**base, "title": "Laptop", "needed": "100.00", "have": "30.00"})
    signed_in.post(GOALS, json={**base, "title": "Over", "needed": "50.00", "have": "80.00"})
    done = signed_in.post(GOALS, json={**base, "title": "Done", "needed": "500.00"}).json()
    signed_in.post(f"{GOALS}/{done['id']}/achieve")
    assert signed_in.get(DASHBOARD).json()["future_spendings"] == "70.00"
    assert signed_in.get(DASHBOARD, params={"currency": "USD"}).json()["future_spendings"] == "75.60"


def test_future_spendings_convert_each_goal_currency(signed_in):
    base = {"target_date": "2027-01-01"}
    signed_in.post(GOALS, json={**base, "title": "Euro", "needed": "100.00", "have": "40.00", "currency": "EUR"})
    signed_in.post(GOALS, json={**base, "title": "Manat", "needed": "200.00", "have": "100.00", "currency": "AZN"})
    signed_in.post(GOALS, json={**base, "title": "Dollar", "needed": "10.00", "have": "20.00", "currency": "USD"})
    assert signed_in.get(DASHBOARD).json()["future_spendings"] == "114.63"
    assert signed_in.get(DASHBOARD, params={"currency": "USD"}).json()["future_spendings"] == "123.80"


def test_total_balance_converts_each_active_card(signed_in):
    make_card(signed_in, label="Euro", currency="EUR", amount="100.00")
    make_card(signed_in, label="Manat", currency="AZN", amount="200.00")
    gone = make_card(signed_in, label="Gone", currency="USD", amount="999.00")
    signed_in.delete(f"/api/cards/{gone['id']}")
    assert signed_in.get(DASHBOARD).json()["total_balance"] == "209.26"
    assert signed_in.get(DASHBOARD, params={"currency": "USD"}).json()["total_balance"] == "226.00"


def freeze_today(monkeypatch, day):
    monkeypatch.setattr("app.services.dashboard.vienna_today", lambda: date.fromisoformat(day))


@pytest.mark.parametrize(
    ("today", "previous"),
    [("2026-03-31", "44.00"), ("2026-03-28", "44.00"), ("2026-03-15", "16.00"), ("2026-03-14", "1.00"), ("2026-03-01", "1.00")],
)
def test_month_over_month_clamps_to_shorter_previous_month(signed_in, monkeypatch, today, previous):
    freeze_today(monkeypatch, today)
    card = make_card(signed_in)
    for day in (1, 15, 28):
        add_transaction(signed_in, card["id"], occurred_at=f"2026-02-{day:02d}T12:00:00", amount=f"{day}.00")
    add_transaction(signed_in, card["id"], occurred_at="2026-01-31T12:00:00", amount="500.00")
    add_transaction(signed_in, card["id"], occurred_at=f"{today}T12:00:00", amount="7.00")
    comparison = signed_in.get(DASHBOARD).json()["month_over_month"]
    assert (comparison["current"], comparison["previous"]) == ("7.00", previous)


def test_month_over_month_includes_leap_day_and_excludes_later_days(signed_in, monkeypatch):
    freeze_today(monkeypatch, "2028-03-31")
    card = make_card(signed_in)
    add_transaction(signed_in, card["id"], occurred_at="2028-02-29T23:00:00", amount="29.00")
    add_transaction(signed_in, card["id"], occurred_at="2028-03-01T00:30:00", amount="99.00")
    assert signed_in.get(DASHBOARD).json()["month_over_month"]["previous"] == "29.00"


def test_month_over_month_stops_at_same_day_of_longer_previous_month(signed_in, monkeypatch):
    freeze_today(monkeypatch, "2026-02-10")
    card = make_card(signed_in)
    add_transaction(signed_in, card["id"], occurred_at="2026-01-10T22:00:00", amount="10.00")
    add_transaction(signed_in, card["id"], occurred_at="2026-01-11T00:30:00", amount="99.00")
    assert signed_in.get(DASHBOARD).json()["month_over_month"]["previous"] == "10.00"


@pytest.mark.parametrize(("today", "previous"), [("2026-03-23", "1.00"), ("2026-03-25", "6.00"), ("2026-03-29", "110.00")])
def test_week_over_week_compares_same_weekday_span(signed_in, monkeypatch, today, previous):
    freeze_today(monkeypatch, today)
    card = make_card(signed_in)
    for index, day in enumerate((16, 17, 18, 19), start=1):
        add_transaction(signed_in, card["id"], occurred_at=f"2026-03-{day}T12:00:00", amount=f"{index}.00")
    add_transaction(signed_in, card["id"], occurred_at="2026-03-22T21:30:00", amount="100.00")
    add_transaction(signed_in, card["id"], occurred_at=f"{today}T12:00:00", amount="5.00")
    comparison = signed_in.get(DASHBOARD).json()["week_over_week"]
    assert (comparison["current"], comparison["previous"]) == ("5.00", previous)


def test_aggregates_are_scoped_to_user(migrated_engine, settings):
    with Session(migrated_engine) as session:
        users = [User(email=f"agg{index}@example.com", password_hash="x") for index in range(2)]
        session.add_all(users)
        session.commit()
        cipher = Cipher(settings.fernet_key_list)
        for user, amount in zip(users, ("10.00", "20.00")):
            card = CardService(session, cipher, user.id).create(CardCreate(label="Main", amount=Decimal("0")))
            payload = TransactionCreate(occurred_at="2026-03-01T12:00:00", amount=Decimal(amount), type="EXPENSE", card_id=card.id)
            TransactionService(session, cipher, user.id).create(payload)
        totals = [AggregateRepository(session, user.id).totals(None, None) for user in users]
        assert totals == [[("EUR", "EXPENSE", 1000)], [("EUR", "EXPENSE", 2000)]]
