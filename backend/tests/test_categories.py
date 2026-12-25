import pytest

from tests.test_auth import csrf_client, db, login, mailbox, verified
from tests.test_balance import make_card, transaction_payload

CATEGORIES = "/api/categories"
TRANSACTIONS = "/api/transactions"


@pytest.fixture
def signed_in(verified):
    login(verified)
    return verified


def names(client, kind):
    return [item["name"] for item in client.get(CATEGORIES).json() if item["type"] == kind]


def find(client, kind, name):
    return next(item for item in client.get(CATEGORIES).json() if item["type"] == kind and item["name"] == name)


def test_categories_require_authentication(client):
    assert client.get(CATEGORIES).status_code == 401


def test_defaults_are_seeded(signed_in):
    assert names(signed_in, "INCOME") == ["Salary", "Bank", "Family", "Other"]
    assert "Groceries" in names(signed_in, "EXPENSE")


def test_add_makes_category_usable(signed_in):
    assert signed_in.post(CATEGORIES, json={"type": "EXPENSE", "name": "  Pets "}).status_code == 201
    card = make_card(signed_in)
    response = signed_in.post(TRANSACTIONS, json=transaction_payload(card["id"], category="Pets"))
    assert response.status_code == 201
    assert response.json()["category"] == "Pets"


def test_add_rejects_duplicates_case_insensitively(signed_in):
    assert signed_in.post(CATEGORIES, json={"type": "EXPENSE", "name": "groceries"}).status_code == 409


@pytest.mark.parametrize("payload", [{"type": "EXPENSE", "name": ""}, {"type": "EXPENSE", "name": "x" * 33}, {"type": "OTHER", "name": "A"}, {"name": "A"}])
def test_add_rejects_invalid(signed_in, payload):
    assert signed_in.post(CATEGORIES, json=payload).status_code == 422


def test_delete_reassigns_transactions_to_other(signed_in):
    card = make_card(signed_in)
    created = signed_in.post(TRANSACTIONS, json=transaction_payload(card["id"], category="Transport")).json()
    assert signed_in.delete(f"{CATEGORIES}/{find(signed_in, 'EXPENSE', 'Transport')['id']}").status_code == 204
    assert "Transport" not in names(signed_in, "EXPENSE")
    assert signed_in.get(f"{TRANSACTIONS}/{created['id']}").json()["category"] == "Other"
    assert signed_in.post(TRANSACTIONS, json=transaction_payload(card["id"], category="Transport")).status_code == 422


def test_other_cannot_be_deleted(signed_in):
    assert signed_in.delete(f"{CATEGORIES}/{find(signed_in, 'INCOME', 'Other')['id']}").status_code == 400


def test_default_falls_back_when_removed(signed_in):
    signed_in.delete(f"{CATEGORIES}/{find(signed_in, 'EXPENSE', 'Groceries')['id']}")
    card = make_card(signed_in)
    created = signed_in.post(TRANSACTIONS, json={key: value for key, value in transaction_payload(card["id"]).items()})
    assert created.json()["category"] == "Other"


def test_unknown_category_id_is_not_found(signed_in):
    assert signed_in.delete(f"{CATEGORIES}/99999").status_code == 404
