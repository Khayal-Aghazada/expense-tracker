from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.core.crypto import Cipher
from app.core.timeutil import vienna_today
from app.models.debt import Debt
from app.models.goal import Goal
from app.models.recurring import RecurringBill
from app.models.user import User
from app.repositories.debt import DebtRepository
from app.repositories.goal import GoalRepository
from app.repositories.recurring import RecurringRepository
from app.schemas.card import CardCreate
from app.schemas.transaction import TransactionCreate
from app.services.calendar import CalendarService, occurrences
from app.services.card import CardService
from app.services.currency import CurrencyService, RateSource
from app.services.transaction import TransactionService
from tests.test_auth import csrf_client, db, login, mailbox, verified
from tests.test_balance import add_transaction, make_card, signed_in
from tests.test_debts import add_debt, repay
from tests.test_goals import create_goal
from tests.test_recurring import create_bill
from tests.test_transfers import add_transfer

CALENDAR = "/api/calendar"
DAY = f"{CALENDAR}/day"
RECURRING = "/api/recurring"
GOALS = "/api/goals"


@pytest.mark.parametrize(
    ("start", "frequency", "month", "expected"),
    [
        ("2026-03-02", "weekly", "2026-03", [2, 9, 16, 23, 30]),
        ("2026-02-04", "weekly", "2026-03", [4, 11, 18, 25]),
        ("2026-03-16", "weekly", "2026-03", [16, 23, 30]),
        ("2026-04-01", "weekly", "2026-03", []),
        ("2026-03-31", "weekly", "2026-03", [31]),
        ("2026-01-31", "monthly", "2026-02", [28]),
        ("2026-01-31", "monthly", "2026-03", [31]),
        ("2026-01-31", "monthly", "2026-04", [30]),
        ("2027-12-31", "monthly", "2028-02", [29]),
        ("2026-03-10", "monthly", "2026-02", []),
        ("2020-05-15", "monthly", "2026-03", [15]),
        ("2024-02-29", "yearly", "2025-02", [28]),
        ("2024-02-29", "yearly", "2028-02", [29]),
        ("2024-02-29", "yearly", "2025-03", []),
        ("2020-03-10", "yearly", "2026-03", [10]),
    ],
)
def test_occurrences(start, frequency, month, expected):
    first = date.fromisoformat(f"{month}-01")
    last = (first + timedelta(days=31)).replace(day=1) - timedelta(days=1)
    assert [moment.day for moment in occurrences(date.fromisoformat(start), frequency, first, last)] == expected


def month_of(client, month="2026-03"):
    response = client.get(CALENDAR, params={"month": month})
    assert response.status_code == 200, response.text
    return response.json()


def day_of(body, day):
    return next(entry for entry in body["days"] if entry["date"] == day)


def money(value):
    return Decimal(str(value))


@pytest.fixture
def card(signed_in):
    return make_card(signed_in, amount="10000.00")


def test_calendar_requires_authentication(client):
    assert client.get(CALENDAR).status_code == 401
    assert client.get(DAY, params={"date": "2026-03-01"}).status_code == 401


@pytest.mark.parametrize(("month", "length"), [("2026-02", 28), ("2028-02", 29), ("2026-03", 31), ("2026-04", 30)])
def test_month_has_one_entry_per_day(signed_in, month, length):
    body = month_of(signed_in, month)
    assert body["month"] == month and len(body["days"]) == length
    assert body["days"][0]["date"] == f"{month}-01"
    assert body["currency"] == "EUR"


def test_default_month_is_current_and_bad_input_is_rejected(signed_in):
    assert signed_in.get(CALENDAR).json()["month"] == vienna_today().strftime("%Y-%m")
    assert signed_in.get(CALENDAR, params={"month": "2026-13"}).status_code == 422
    assert signed_in.get(DAY, params={"date": "nope"}).status_code == 422
    assert signed_in.get(DAY).status_code == 422


def test_vienna_midnight_boundaries(signed_in, card):
    add_transaction(signed_in, card["id"], occurred_at="2026-02-28T23:59:59", amount="1.00")
    add_transaction(signed_in, card["id"], occurred_at="2026-03-01T00:00:00", amount="2.00")
    add_transaction(signed_in, card["id"], occurred_at="2026-03-31T23:59:59", amount="4.00")
    add_transaction(signed_in, card["id"], occurred_at="2026-04-01T00:00:00", amount="8.00", type="INCOME", category="Salary")
    march = month_of(signed_in)
    assert money(day_of(march, "2026-03-01")["expense"]) == Decimal("2.00")
    assert money(day_of(march, "2026-03-31")["expense"]) == Decimal("4.00")
    assert money(march["summary"]["expenses"]) == Decimal("6.00") and money(march["summary"]["income"]) == 0
    assert money(day_of(month_of(signed_in, "2026-02"), "2026-02-28")["expense"]) == Decimal("1.00")
    assert money(day_of(month_of(signed_in, "2026-04"), "2026-04-01")["income"]) == Decimal("8.00")


@pytest.mark.parametrize(
    ("month", "times"),
    [
        ("2026-03", {"2026-03-29T00:30:00": "1.00", "2026-03-29T23:30:00": "2.00", "2026-03-30T00:15:00": "4.00"}),
        ("2026-10", {"2026-10-25T00:30:00": "1.00", "2026-10-25T23:30:00": "2.00", "2026-10-26T00:15:00": "4.00"}),
    ],
)
def test_days_around_clock_changes(signed_in, card, month, times):
    for moment, amount in times.items():
        add_transaction(signed_in, card["id"], occurred_at=moment, amount=amount)
    body = month_of(signed_in, month)
    expected = {}
    for moment, amount in times.items():
        expected[moment[:10]] = expected.get(moment[:10], 0) + Decimal(amount)
    for day, total in expected.items():
        assert money(day_of(body, day)["expense"]) == total
    assert money(body["summary"]["expenses"]) == Decimal("7.00")


def test_transfers_are_excluded(signed_in, card):
    other = make_card(signed_in, label="Other", amount="100.00")
    add_transfer(signed_in, card["id"], other["id"], occurred_at="2026-03-05T10:00:00", amount_out="40.00")
    body = month_of(signed_in)
    assert money(body["summary"]["expenses"]) == 0 and money(body["summary"]["income"]) == 0
    assert day_of(body, "2026-03-05")["expense"] in ("0.00", 0)
    assert signed_in.get(DAY, params={"date": "2026-03-05"}).json()["transactions"] == []


def test_totals_are_converted_to_preferred_currency(signed_in):
    dollars = make_card(signed_in, label="Dollars", amount="1000.00", currency="USD")
    euros = make_card(signed_in, label="Euros", amount="1000.00")
    add_transaction(signed_in, dollars["id"], occurred_at="2026-03-05T10:00:00", amount="100.00")
    add_transaction(signed_in, euros["id"], occurred_at="2026-03-05T11:00:00", amount="10.00")
    entry = day_of(month_of(signed_in), "2026-03-05")
    assert money(entry["expense"]) == Decimal("102.59")


def test_bills_project_weekly_and_monthly_dates(signed_in):
    weekly = create_bill(signed_in, title="Gym", frequency="weekly", next_occurrence="2026-03-02")
    create_bill(signed_in, title="Rent", frequency="monthly", next_occurrence="2026-01-31")
    create_bill(signed_in, title="Old", frequency="monthly", next_occurrence="2026-03-10", active=False)
    assert signed_in.post(f"{RECURRING}/{weekly['id']}/pay").status_code == 200
    body = month_of(signed_in)
    gym = [(entry["date"], bill["paid"]) for entry in body["days"] for bill in entry["bills"] if bill["title"] == "Gym"]
    assert gym == [("2026-03-02", True), ("2026-03-09", False), ("2026-03-16", False), ("2026-03-23", False), ("2026-03-30", False)]
    assert [bill["title"] for bill in day_of(body, "2026-03-31")["bills"]] == ["Rent"]
    assert all(bill["title"] != "Old" for entry in body["days"] for bill in entry["bills"])
    february = month_of(signed_in, "2026-02")
    assert [bill["title"] for bill in day_of(february, "2026-02-28")["bills"]] == ["Rent"]


def test_goals_show_target_and_end_dates(signed_in):
    create_goal(signed_in, title="Trip", target_date="2026-03-15")
    done = create_goal(signed_in, title="Bike", target_date="2026-03-20")
    assert signed_in.post(f"{GOALS}/{done['id']}/achieve").status_code == 200
    body = month_of(signed_in)
    assert [(goal["title"], goal["mark"]) for goal in day_of(body, "2026-03-15")["goals"]] == [("Trip", "target")]
    assert [(goal["title"], goal["mark"]) for goal in day_of(body, "2026-03-20")["goals"]] == [("Bike", "target")]
    today = vienna_today()
    ended = month_of(signed_in, today.strftime("%Y-%m"))
    assert ("Bike", "ended") in [(goal["title"], goal["mark"]) for goal in day_of(ended, today.isoformat())["goals"]]


def test_debts_show_remaining_on_due_date(signed_in):
    debt = add_debt(signed_in, due_on="2026-03-20", started_on="2026-03-01")
    assert repay(signed_in, debt["id"], repaid_on="2026-03-05").status_code == 201
    add_debt(signed_in, person="Bob", due_on="2026-04-20", started_on="2026-03-01")
    body = month_of(signed_in)
    entries = day_of(body, "2026-03-20")["debts"]
    assert [(entry["person"], money(entry["remaining"])) for entry in entries] == [("Anna", Decimal("90.00"))]
    assert sum(len(entry["debts"]) for entry in body["days"]) == 1


def test_day_detail_lists_transactions_and_items(signed_in, card):
    add_transaction(signed_in, card["id"], occurred_at="2026-03-05T18:00:00", amount="3.00")
    add_transaction(signed_in, card["id"], occurred_at="2026-03-05T08:00:00", amount="5.00", type="INCOME", category="Salary")
    add_transaction(signed_in, card["id"], occurred_at="2026-03-06T08:00:00", amount="9.00")
    create_bill(signed_in, title="Gym", frequency="weekly", next_occurrence="2026-03-05")
    create_goal(signed_in, title="Trip", target_date="2026-03-05")
    body = signed_in.get(DAY, params={"date": "2026-03-05"}).json()
    assert [item["type"] for item in body["transactions"]] == ["INCOME", "EXPENSE"]
    assert money(body["expense"]) == Decimal("3.00") and money(body["income"]) == Decimal("5.00")
    assert [bill["title"] for bill in body["bills"]] == ["Gym"] and [goal["title"] for goal in body["goals"]] == ["Trip"]
    assert body["currency"] == "EUR" and body["date"] == "2026-03-05"


@pytest.fixture
def session(migrated_engine):
    with Session(migrated_engine) as db_session:
        yield db_session


@pytest.fixture
def users(session):
    created = [User(email=f"user{index}@example.com", password_hash="x") for index in range(2)]
    session.add_all(created)
    session.commit()
    return created


def calendar_for(session, settings, user):
    cipher = Cipher(settings.fernet_key_list)
    currency = CurrencyService(session, user.id, RateSource())
    return CalendarService(session, user, currency, TransactionService(session, cipher, user.id))


def populate(session, settings, user, count):
    cipher = Cipher(settings.fernet_key_list)
    card = CardService(session, cipher, user.id).create(CardCreate(label="Main", amount=Decimal("10000")))
    transactions = TransactionService(session, cipher, user.id)
    for index in range(count):
        transactions.create(
            TransactionCreate(occurred_at=datetime(2026, 3, 1 + index % 28, 9, index % 60), amount=Decimal(index + 1), type="EXPENSE", card_id=card.id)
        )
        RecurringRepository(session, user.id).add(
            RecurringBill(title=f"Bill {index}", amount=500, currency="EUR", frequency="weekly", next_occurrence=date(2026, 3, 1 + index % 28), paid=False)
        )
        GoalRepository(session, user.id).add(Goal(title=f"Goal {index}", needed=1000, currency="EUR", have=0, target_date=date(2026, 3, 1 + index % 28)))
        DebtRepository(session, user.id).add(
            Debt(person=f"P{index}", direction="I_OWE", amount=100, currency="EUR", started_on=date(2026, 3, 1), due_on=date(2026, 3, 1 + index % 28), status="open")
        )
    session.commit()


def test_other_users_data_is_never_shown(session, settings, users):
    first, second = users
    populate(session, settings, first, 3)
    own = calendar_for(session, settings, first).month(date(2026, 3, 1))
    other = calendar_for(session, settings, second).month(date(2026, 3, 1))
    assert any(day.bills for day in own.days) and own.summary.expenses > 0
    assert all(not day.bills and not day.goals and not day.debts for day in other.days)
    assert other.summary.expenses == 0
    assert calendar_for(session, settings, second).day(date(2026, 3, 1)).transactions == []


def count_statements(session, call):
    statements = []
    session.expire_all()

    def record(connection, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    engine = session.get_bind()
    event.listen(engine, "before_cursor_execute", record)
    try:
        call()
    finally:
        event.remove(engine, "before_cursor_execute", record)
    return len(statements)


def test_query_count_does_not_grow_with_data(session, settings, users):
    user = users[0]
    service = calendar_for(session, settings, user)
    populate(session, settings, user, 2)
    service.month(date(2026, 3, 1))
    session.expire_all()
    small_month = count_statements(session, lambda: service.month(date(2026, 3, 1)))
    small_day = count_statements(session, lambda: service.day(date(2026, 3, 1)))
    populate(session, settings, user, 25)
    session.expire_all()
    assert count_statements(session, lambda: service.month(date(2026, 3, 1))) == small_month
    assert count_statements(session, lambda: service.day(date(2026, 3, 1))) == small_day
