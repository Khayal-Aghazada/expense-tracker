from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.timeutil import vienna_today
from app.main import create_app
from app.models.recurring import RecurringBill
from app.models.transaction import Transaction
from app.services.audit import AuditService
from app.services.recurring import period_end
from tests.test_auth import OTHER_PASSWORD, arm_csrf, csrf_client, db, login, mailbox, register, verified
from tests.test_balance import TRANSACTIONS, balance, make_card, signed_in

RECURRING = "/api/recurring"
DASHBOARD = "/api/dashboard"
OTHER_EMAIL = "other@example.com"


def bill_payload(**overrides):
    return {
        "title": "Rent",
        "amount": "100.00",
        "currency": "EUR",
        "frequency": "monthly",
        "next_occurrence": (vienna_today() + timedelta(days=10)).isoformat(),
        "note": "Landlord",
        **overrides,
    }


def create_bill(client, **overrides):
    response = client.post(RECURRING, json=bill_payload(**overrides))
    assert response.status_code == 201
    return response.json()


@pytest.mark.parametrize(
    ("start", "frequency", "expected"),
    [
        (date(2026, 1, 31), "monthly", date(2026, 2, 28)),
        (date(2024, 1, 31), "monthly", date(2024, 2, 29)),
        (date(2026, 12, 15), "monthly", date(2027, 1, 15)),
        (date(2026, 3, 1), "weekly", date(2026, 3, 8)),
        (date(2024, 2, 29), "yearly", date(2025, 2, 28)),
    ],
)
def test_period_end(start, frequency, expected):
    assert period_end(start, frequency) == expected


def test_requires_authentication(client):
    assert client.get(RECURRING).status_code == 401


def test_create_list_and_note_encrypted(signed_in, db):
    bill = create_bill(signed_in)
    assert bill["paid"] is False and bill["active"] is True and bill["amount"] == "100.00"
    assert signed_in.get(RECURRING).json() == [bill]
    assert "Landlord" not in db.scalar(select(RecurringBill.note))


@pytest.mark.parametrize(
    "overrides",
    [{"title": ""}, {"amount": "0"}, {"amount": "1.234"}, {"currency": "GBP"}, {"frequency": "daily"}, {"note": "x" * 1001}, {"extra": 1}],
)
def test_rejects_invalid(signed_in, overrides):
    assert signed_in.post(RECURRING, json=bill_payload(**overrides)).status_code == 422


def test_mark_paid_once_per_period(signed_in):
    bill = create_bill(signed_in)
    paid = signed_in.post(f"{RECURRING}/{bill['id']}/pay")
    assert paid.status_code == 200 and paid.json()["paid"] is True
    assert signed_in.post(f"{RECURRING}/{bill['id']}/pay").status_code == 409


def test_paid_state_clears_and_due_date_advances(signed_in, db):
    bill = create_bill(signed_in, frequency="weekly")
    signed_in.post(f"{RECURRING}/{bill['id']}/pay")
    assert signed_in.get(f"{RECURRING}/{bill['id']}").json()["paid"] is True
    row = db.get(RecurringBill, bill["id"])
    row.next_occurrence = vienna_today() - timedelta(days=8)
    db.commit()
    advanced = signed_in.get(f"{RECURRING}/{bill['id']}").json()
    assert advanced["paid"] is False
    assert advanced["next_occurrence"] == (vienna_today() - timedelta(days=1)).isoformat()


def test_unpaid_bill_does_not_advance(signed_in):
    old = (vienna_today() - timedelta(days=40)).isoformat()
    bill = create_bill(signed_in, next_occurrence=old)
    assert signed_in.get(f"{RECURRING}/{bill['id']}").json()["next_occurrence"] == old


def test_update_and_delete(signed_in):
    bill = create_bill(signed_in)
    updated = signed_in.put(f"{RECURRING}/{bill['id']}", json=bill_payload(title="Rent 2", active=False))
    assert (updated.json()["title"], updated.json()["active"]) == ("Rent 2", False)
    assert signed_in.delete(f"{RECURRING}/{bill['id']}").status_code == 204
    assert signed_in.get(f"{RECURRING}/{bill['id']}").status_code == 404


def test_dashboard_repetitive_spendings_active_only_converted(signed_in):
    create_bill(signed_in, amount="100.00")
    create_bill(signed_in, amount="50.00", currency="EUR")
    create_bill(signed_in, amount="999.00", active=False)
    assert signed_in.get(DASHBOARD).json()["repetitive_spendings"] == "150.00"


def pay_url(bill):
    return f"{RECURRING}/{bill['id']}/pay-with-transaction"


def transaction_count(db):
    return db.scalar(select(func.count()).select_from(Transaction))


def test_category_defaults_to_other_and_validates(signed_in):
    assert create_bill(signed_in)["category"] == "Other"
    assert create_bill(signed_in, category="Internet")["category"] == "Internet"
    assert signed_in.post(RECURRING, json=bill_payload(category="Salary")).status_code == 422


def test_pay_with_transaction_marks_paid_and_moves_balance(signed_in):
    card = make_card(signed_in)
    bill = create_bill(signed_in, category="Internet")
    response = signed_in.post(pay_url(bill), json={"card_id": card["id"], "comments": "March"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["bill"]["paid"] is True
    assert (body["transaction"]["type"], body["transaction"]["amount"], body["transaction"]["category"]) == ("EXPENSE", "100.00", "Internet")
    assert body["transaction"]["comments"] == "March"
    assert balance(signed_in, card["id"]) == "0.00"
    assert signed_in.get(f"{RECURRING}/{bill['id']}").json()["paid"] is True
    assert len(signed_in.get(TRANSACTIONS).json()) == 1


def test_pay_with_transaction_accepts_overrides(signed_in):
    card = make_card(signed_in)
    bill = create_bill(signed_in)
    payload = {"card_id": card["id"], "amount": "40.00", "occurred_at": "2026-03-01T12:00:00", "category": "Transport"}
    transaction = signed_in.post(pay_url(bill), json=payload).json()["transaction"]
    assert (transaction["amount"], transaction["category"], transaction["occurred_at"][:10]) == ("40.00", "Transport", "2026-03-01")
    assert balance(signed_in, card["id"]) == "60.00"


def test_double_pay_returns_conflict_and_creates_no_transaction(signed_in, db):
    card = make_card(signed_in)
    bill = create_bill(signed_in)
    assert signed_in.post(pay_url(bill), json={"card_id": card["id"]}).status_code == 200
    assert signed_in.post(pay_url(bill), json={"card_id": card["id"]}).status_code == 409
    assert signed_in.post(f"{RECURRING}/{bill['id']}/pay").status_code == 409
    assert transaction_count(db) == 1
    assert balance(signed_in, card["id"]) == "0.00"


def test_plain_mark_paid_creates_no_transaction(signed_in, db):
    card = make_card(signed_in)
    bill = create_bill(signed_in)
    assert signed_in.post(f"{RECURRING}/{bill['id']}/pay").json()["paid"] is True
    assert transaction_count(db) == 0
    assert balance(signed_in, card["id"]) == "100.00"
    assert signed_in.post(pay_url(bill), json={"card_id": card["id"]}).status_code == 409


def test_pay_with_transaction_converts_currency(signed_in):
    card = make_card(signed_in, currency="AZN")
    bill = create_bill(signed_in, amount="10.00", currency="EUR")
    transaction = signed_in.post(pay_url(bill), json={"card_id": card["id"]}).json()["transaction"]
    assert transaction["amount"] == "18.31" and transaction["currency"] == "AZN"
    assert balance(signed_in, card["id"]) == "81.69"


def test_pay_with_transaction_rejects_invalid_without_side_effects(signed_in, db):
    card = make_card(signed_in)
    bill = create_bill(signed_in)
    for payload in ({"card_id": card["id"], "category": "Salary"}, {"card_id": card["id"], "amount": "0"}, {"card_id": card["id"], "extra": 1}):
        assert signed_in.post(pay_url(bill), json=payload).status_code == 422
    assert signed_in.post(pay_url(bill), json={"card_id": card["id"] + 99}).status_code == 404
    assert signed_in.get(f"{RECURRING}/{bill['id']}").json()["paid"] is False
    assert transaction_count(db) == 0 and balance(signed_in, card["id"]) == "100.00"


def test_pay_with_transaction_rejects_deleted_card(signed_in):
    card = make_card(signed_in)
    bill = create_bill(signed_in)
    signed_in.delete(f"/api/cards/{card['id']}")
    assert signed_in.post(pay_url(bill), json={"card_id": card["id"]}).status_code == 404
    assert signed_in.get(f"{RECURRING}/{bill['id']}").json()["paid"] is False


def test_failure_rolls_back_paid_transaction_and_balance(signed_in, db, monkeypatch):
    card = make_card(signed_in)
    bill = create_bill(signed_in)

    def explode(*_args, **_kwargs):
        raise RuntimeError

    monkeypatch.setattr(AuditService, "record", explode)
    assert signed_in.post(pay_url(bill), json={"card_id": card["id"]}).status_code == 500
    monkeypatch.undo()
    assert signed_in.get(f"{RECURRING}/{bill['id']}").json()["paid"] is False
    assert transaction_count(db) == 0 and balance(signed_in, card["id"]) == "100.00"


def test_pay_with_transaction_is_audited(signed_in):
    card = make_card(signed_in)
    bill = create_bill(signed_in)
    signed_in.post(pay_url(bill), json={"card_id": card["id"]})
    events = [entry["event"] for entry in signed_in.get("/api/account/audit").json()]
    assert "recurring_pay_with_transaction" in events


def test_pay_with_transaction_cross_user_is_not_found(signed_in, settings, migrated_engine, mailbox, db):
    card = make_card(signed_in)
    bill = create_bill(signed_in)
    with TestClient(create_app(settings, migrated_engine), base_url="http://localhost") as other:
        arm_csrf(other)
        register(other, OTHER_EMAIL, OTHER_PASSWORD)
        other.post("/api/auth/verify-email", json={"token": mailbox(OTHER_EMAIL)[-1]})
        login(other, OTHER_EMAIL, OTHER_PASSWORD)
        own = make_card(other, label="Mine")
        assert other.post(pay_url(bill), json={"card_id": own["id"]}).status_code == 404
        mine = create_bill(other)
        assert other.post(pay_url(mine), json={"card_id": card["id"]}).status_code == 404
    assert signed_in.get(f"{RECURRING}/{bill['id']}").json()["paid"] is False
    assert transaction_count(db) == 0 and balance(signed_in, card["id"]) == "100.00"
