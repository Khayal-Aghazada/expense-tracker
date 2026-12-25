from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.core.crypto import Cipher
from app.core.errors import NotFoundError
from app.core.timeutil import VIENNA
from app.models.user import User
from app.schemas.anomaly import FlagKind
from app.schemas.card import CardCreate
from app.schemas.transaction import TransactionCreate, TransactionQuery, TransactionUpdate
from app.services.anomalies import AnomalyService
from app.services.card import CardService
from app.services.transaction import TransactionService
from tests.test_auth import csrf_client, db, login, mailbox, verified
from tests.test_balance import TRANSACTIONS, add_transaction, make_card, signed_in

BASE_DAY = datetime(2026, 3, 1, 12, 0)
CHECK_DAY = datetime(2026, 3, 20, 12, 0)


def build_env(session, settings, user):
    cipher = Cipher(settings.fernet_key_list)
    cards = CardService(session, cipher, user.id)
    return SimpleNamespace(
        user=user,
        cards=cards,
        transactions=TransactionService(session, cipher, user.id),
        anomalies=AnomalyService(session, cipher, user.id),
        card=cards.create(CardCreate(label="Main", amount=Decimal("100000"))),
    )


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


@pytest.fixture
def env(session, settings, users):
    return build_env(session, settings, users[0])


def payload(card_id, amount, at, category="Groceries", comments=None, type="EXPENSE"):
    return TransactionCreate(occurred_at=at, amount=Decimal(amount), type=type, category=category, comments=comments, card_id=card_id)


def spend(env, amount, at, category="Groceries", comments=None, card=None):
    return env.transactions.create(payload((card or env.card).id, amount, at, category, comments))


def seed(env, amounts, category="Groceries", card=None, start=BASE_DAY):
    for index, amount in enumerate(amounts):
        spend(env, amount, start + timedelta(days=index), category, card=card)


def check(env, amount, at=CHECK_DAY, category="Groceries", card=None, comments=None, exclude_id=None):
    return env.anomalies.check(payload((card or env.card).id, amount, at, category, comments), exclude_id)


def kinds(flags):
    return [flag.kind for flag in flags]


def test_exactly_eight_samples_are_enough_and_threshold_is_three_medians(env):
    seed(env, ["10.00"] * 8)
    assert check(env, "30.00") == []
    flags = check(env, "30.01")
    assert kinds(flags) == [FlagKind.UNUSUAL_AMOUNT]
    assert flags[0].median == Decimal("10.00")
    assert flags[0].ratio == Decimal("3.00")
    assert flags[0].currency == "EUR"
    assert flags[0].category == "Groceries"


def test_seven_samples_are_not_enough(env):
    seed(env, ["10.00"] * 7)
    assert check(env, "500.00") == []


def test_samples_older_than_180_days_are_ignored(env):
    seed(env, ["10.00"] * 8, start=CHECK_DAY - timedelta(days=200))
    assert check(env, "500.00") == []
    seed(env, ["10.00"] * 8, start=CHECK_DAY - timedelta(days=100))
    assert kinds(check(env, "500.00")) == [FlagKind.UNUSUAL_AMOUNT]


def test_spread_term_dominates_for_scattered_history(env):
    seed(env, ["1.00"] * 4 + ["50.00"] * 4)
    assert check(env, "134.00") == []
    flags = check(env, "135.00")
    assert flags[0].median == Decimal("25.50")


def test_absolute_floor_applies_to_tiny_history(env):
    seed(env, ["2.00"] * 8)
    assert check(env, "20.00") == []
    assert kinds(check(env, "20.01")) == [FlagKind.UNUSUAL_AMOUNT]


def test_history_is_per_category_and_expense_only(env):
    seed(env, ["10.00"] * 8, category="Transport")
    assert check(env, "500.00", category="Groceries") == []
    assert check(env, "500.00", category="Transport") != []


def test_income_is_never_flagged(env):
    seed(env, ["10.00"] * 8)
    assert env.anomalies.check(payload(env.card.id, "900.00", CHECK_DAY, "Salary", type="INCOME"), None) == []


def test_history_is_converted_to_preferred_currency(env):
    usd = env.cards.create(CardCreate(label="Dollars", amount=Decimal("100000"), currency="USD"))
    seed(env, ["30.00"] * 8, card=usd)
    assert check(env, "83.00") == []
    flags = check(env, "84.00")
    assert flags[0].median == Decimal("27.78")
    assert check(env, "85.00", card=usd) == []
    assert kinds(check(env, "91.00", card=usd)) == [FlagKind.UNUSUAL_AMOUNT]


def test_deleted_card_history_still_counts(env):
    old = env.cards.create(CardCreate(label="Old", amount=Decimal("1000")))
    seed(env, ["10.00"] * 8, card=old)
    env.cards.delete(old.id)
    assert kinds(check(env, "50.00")) == [FlagKind.UNUSUAL_AMOUNT]


@pytest.mark.parametrize(
    ("minutes", "expected"),
    [(10, True), (-10, True), (11, False), (0, True)],
)
def test_duplicate_window_boundaries(env, minutes, expected):
    base = datetime(2026, 3, 10, 14, 7)
    first = spend(env, "12.34", base)
    flags = check(env, "12.34", base + timedelta(minutes=minutes))
    assert (kinds(flags) == [FlagKind.DUPLICATE]) is expected
    if expected:
        assert flags[0].duplicate_of_id == first.id
        assert flags[0].duplicate_of_at == base.replace(tzinfo=VIENNA)


def test_duplicate_window_edges_in_seconds(env):
    base = datetime(2026, 3, 10, 14, 7)
    spend(env, "12.34", base)
    assert check(env, "12.34", base + timedelta(minutes=10, seconds=1)) == []
    assert kinds(check(env, "12.34", base + timedelta(minutes=9, seconds=59))) == [FlagKind.DUPLICATE]


def test_duplicate_requires_same_amount_category_and_card(env):
    other = env.cards.create(CardCreate(label="Other", amount=Decimal("1000")))
    base = datetime(2026, 3, 10, 14, 7)
    spend(env, "12.34", base)
    assert check(env, "12.35", base) == []
    assert check(env, "12.34", base, category="Transport") == []
    assert check(env, "12.34", base, card=other) == []


def test_same_day_duplicate_needs_same_comment(env):
    other = env.cards.create(CardCreate(label="Other", amount=Decimal("1000")))
    spend(env, "12.34", datetime(2026, 3, 10, 0, 0), comments="lunch")
    assert kinds(check(env, "12.34", datetime(2026, 3, 10, 23, 59), card=other, comments="lunch")) == [FlagKind.DUPLICATE]
    assert check(env, "12.34", datetime(2026, 3, 11, 0, 0), card=other, comments="lunch") == []
    assert check(env, "12.34", datetime(2026, 3, 10, 20, 0), card=other, comments="dinner") == []
    assert check(env, "12.34", datetime(2026, 3, 10, 20, 0), card=other) == []


def test_missing_comments_never_match(env):
    other = env.cards.create(CardCreate(label="Other", amount=Decimal("1000")))
    spend(env, "12.34", datetime(2026, 3, 10, 9, 0))
    assert check(env, "12.34", datetime(2026, 3, 10, 20, 0), card=other) == []


def test_editing_excludes_the_edited_transaction(env):
    first = spend(env, "12.34", datetime(2026, 3, 10, 14, 7))
    assert kinds(check(env, "12.34", datetime(2026, 3, 10, 14, 7))) == [FlagKind.DUPLICATE]
    assert check(env, "12.34", datetime(2026, 3, 10, 14, 7), exclude_id=first.id) == []


def test_deleted_transactions_are_not_duplicates(env):
    first = spend(env, "12.34", datetime(2026, 3, 10, 14, 7))
    env.transactions.delete_many([first.id], None)
    assert check(env, "12.34", datetime(2026, 3, 10, 14, 7)) == []


def test_list_carries_batched_flags_and_dismissal(env):
    seed(env, ["10.00"] * 8)
    big = spend(env, "100.00", CHECK_DAY)
    listing = {item.id: item for item in env.transactions.list_all(TransactionQuery())}
    assert kinds(listing[big.id].flags) == [FlagKind.UNUSUAL_AMOUNT]
    assert listing[big.id].flags_dismissed is False
    assert all(item.flags == [] for item_id, item in listing.items() if item_id != big.id)
    dismissed = env.transactions.dismiss_flags(big.id)
    assert dismissed.flags_dismissed is True
    assert env.transactions.list_all(TransactionQuery())[0].flags == []


def test_flagged_only_filters_and_paginates(env):
    first = spend(env, "12.34", datetime(2026, 3, 10, 14, 7))
    second = spend(env, "12.34", datetime(2026, 3, 10, 14, 8))
    spend(env, "99.00", datetime(2026, 3, 10, 14, 9))
    flagged = env.transactions.list_all(TransactionQuery(flagged_only=True))
    assert sorted(item.id for item in flagged) == sorted([first.id, second.id])
    page = env.transactions.list_all(TransactionQuery(flagged_only=True, limit=1, offset=1))
    assert len(page) == 1


def update_payload(item, **overrides):
    values = {
        "occurred_at": item.occurred_at.replace(tzinfo=None),
        "amount": item.amount,
        "type": item.type,
        "category": item.category,
        "comments": item.comments,
        "card_id": item.card_id,
        "version": item.version,
        **overrides,
    }
    return TransactionUpdate(**values)


def test_dismissal_survives_unrelated_edit_and_clears_on_amount_or_category_change(env):
    seed(env, ["10.00"] * 8)
    big = spend(env, "100.00", CHECK_DAY)
    dismissed = env.transactions.dismiss_flags(big.id)
    edited = env.transactions.update(big.id, update_payload(dismissed, comments="note"))
    assert edited.flags_dismissed is True
    reflagged = env.transactions.update(big.id, update_payload(edited, amount=Decimal("200.00")))
    assert reflagged.flags_dismissed is False
    listed = next(item for item in env.transactions.list_all(TransactionQuery()) if item.id == big.id)
    assert listed.flags[0].ratio == Decimal("20.00")
    env.transactions.dismiss_flags(big.id)
    moved = env.transactions.update(big.id, update_payload(env.transactions.get(big.id), category="Other"))
    assert moved.flags_dismissed is False


def test_cross_user_access_is_not_found(session, settings, users, env):
    other = build_env(session, settings, users[1])
    first = spend(env, "12.34", datetime(2026, 3, 10, 14, 7))
    with pytest.raises(NotFoundError):
        other.transactions.dismiss_flags(first.id)
    with pytest.raises(NotFoundError):
        other.anomalies.check(payload(env.card.id, "12.34", CHECK_DAY), None)
    assert other.anomalies.check(payload(other.card.id, "12.34", datetime(2026, 3, 10, 14, 7)), None) == []


def test_other_users_history_is_not_used(session, settings, users, env):
    other = build_env(session, settings, users[1])
    seed(env, ["10.00"] * 8)
    assert check(other, "500.00") == []


def count_statements(session, call):
    statements = []

    def record(connection, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    engine = session.get_bind()
    event.listen(engine, "before_cursor_execute", record)
    try:
        call()
    finally:
        event.remove(engine, "before_cursor_execute", record)
    return len(statements)


def test_list_query_count_does_not_grow_with_rows(session, env):
    for index in range(3):
        spend(env, f"{index + 30}.00", datetime(2026, 3, 10, 9, index))
    env.transactions.list_all(TransactionQuery())
    session.expire_all()
    small = count_statements(session, lambda: env.transactions.list_all(TransactionQuery()))
    for index in range(20):
        spend(env, f"{index + 40}.00", datetime(2026, 3, 11, 9, index))
    session.expire_all()
    large = count_statements(session, lambda: env.transactions.list_all(TransactionQuery()))
    assert large == small


def test_flagged_count_counts_recent_undismissed(env):
    now = datetime.now(VIENNA).replace(tzinfo=None, microsecond=0)
    seed(env, ["10.00"] * 8, start=now - timedelta(days=70))
    spend(env, "100.00", now - timedelta(days=1))
    spend(env, "100.00", now - timedelta(days=45), comments="old")
    assert env.anomalies.flagged_count() == 1
    big = next(item for item in env.transactions.list_all(TransactionQuery()) if item.flags)
    env.transactions.dismiss_flags(big.id)
    assert env.anomalies.flagged_count() == 0


def test_check_endpoint_never_writes(signed_in):
    card = make_card(signed_in, amount="1000.00")
    add_transaction(signed_in, card["id"], amount="12.34", occurred_at="2026-03-10T14:07:00")
    body = {"occurred_at": "2026-03-10T14:09:00", "amount": "12.34", "type": "EXPENSE", "card_id": card["id"]}
    response = signed_in.post(f"{TRANSACTIONS}/check", json=body)
    assert response.status_code == 200
    assert [flag["kind"] for flag in response.json()] == ["DUPLICATE"]
    assert len(signed_in.get(TRANSACTIONS).json()) == 1
    assert signed_in.post(f"{TRANSACTIONS}/check", json={**body, "card_id": card["id"] + 99}).status_code == 404


def test_endpoints_dismiss_filter_and_dashboard_count(signed_in):
    card = make_card(signed_in, amount="1000.00")
    moment = datetime.now(VIENNA).replace(tzinfo=None, microsecond=0) - timedelta(hours=2)
    first = add_transaction(signed_in, card["id"], amount="12.34", occurred_at=moment.isoformat())
    add_transaction(signed_in, card["id"], amount="12.34", occurred_at=(moment + timedelta(minutes=1)).isoformat())
    add_transaction(signed_in, card["id"], amount="77.00", occurred_at=(moment + timedelta(minutes=30)).isoformat())
    assert signed_in.get("/api/dashboard").json()["flagged_count"] == 2
    flagged = signed_in.get(TRANSACTIONS, params={"flagged_only": "true"}).json()
    assert len(flagged) == 2 and all(item["flags"][0]["kind"] == "DUPLICATE" for item in flagged)
    dismissed = signed_in.post(f"{TRANSACTIONS}/{first['id']}/dismiss-flags")
    assert dismissed.status_code == 200 and dismissed.json()["flags_dismissed"] is True
    assert signed_in.get("/api/dashboard").json()["flagged_count"] == 1
    assert len(signed_in.get(TRANSACTIONS, params={"flagged_only": "true"}).json()) == 1
    assert signed_in.post(f"{TRANSACTIONS}/9999/dismiss-flags").status_code == 404
