import pytest

from tests.test_auth import csrf_client, db, login, mailbox, verified

CARDS = "/api/cards"
TRANSACTIONS = "/api/transactions"


@pytest.fixture
def signed_in(verified):
    login(verified)
    return verified


def make_card(client, **overrides):
    payload = {"label": "Main", "amount": "100.00", **overrides}
    response = client.post(CARDS, json=payload)
    assert response.status_code == 201
    return response.json()


def transaction_payload(card_id, **overrides):
    return {"occurred_at": "2026-03-01T12:00:00", "amount": "25.50", "type": "EXPENSE", "card_id": card_id, **overrides}


def add_transaction(client, card_id, **overrides):
    response = client.post(TRANSACTIONS, json=transaction_payload(card_id, **overrides))
    assert response.status_code == 201
    return response.json()


def balance(client, card_id):
    return next(card["amount"] for card in client.get(CARDS).json() if card["id"] == card_id)


def test_cards_require_authentication(client):
    assert client.get(CARDS).status_code == 401
    assert client.get(TRANSACTIONS).status_code == 401


def test_card_number_is_masked_and_revealed_on_demand(signed_in):
    card = make_card(signed_in, number="4111111111111111")
    assert card["number_masked"] == "**** 1111"
    assert signed_in.get(f"{CARDS}/{card['id']}/number").json() == {"number": "4111 1111 1111 1111"}


@pytest.mark.parametrize("payload", [{"number": "123"}, {"number": "12ab5678"}, {"currency": "GBP"}, {"label": ""}, {"amount": "1.234"}])
def test_card_rejects_invalid(signed_in, payload):
    assert signed_in.post(CARDS, json={"label": "Main", **payload}).status_code == 422


def test_card_order_is_saved(signed_in):
    first, second = make_card(signed_in, label="A"), make_card(signed_in, label="B")
    response = signed_in.put(f"{CARDS}/order", json={"ids": [second["id"], first["id"]]})
    assert [card["label"] for card in response.json()] == ["B", "A"]
    assert signed_in.put(f"{CARDS}/order", json={"ids": [first["id"]]}).status_code == 400


def test_income_adds_and_expense_subtracts(signed_in):
    card = make_card(signed_in)
    add_transaction(signed_in, card["id"], type="INCOME", amount="50")
    add_transaction(signed_in, card["id"], amount="30.25")
    assert balance(signed_in, card["id"]) == "119.75"


def test_default_categories(signed_in):
    card = make_card(signed_in)
    assert add_transaction(signed_in, card["id"], type="INCOME")["category"] == "Salary"
    assert add_transaction(signed_in, card["id"])["category"] == "Groceries"


@pytest.mark.parametrize(
    "overrides",
    [{"category": "Salary"}, {"type": "INCOME", "category": "Groceries"}, {"amount": "0"}, {"amount": "-5"}, {"amount": "1.001"}, {"comments": "x" * 1001}],
)
def test_transaction_rejects_invalid(signed_in, overrides):
    card = make_card(signed_in)
    assert signed_in.post(TRANSACTIONS, json=transaction_payload(card["id"], **overrides)).status_code == 422


def test_edit_reverses_old_effect_and_applies_new(signed_in):
    card = make_card(signed_in)
    created = add_transaction(signed_in, card["id"], amount="40")
    response = signed_in.put(
        f"{TRANSACTIONS}/{created['id']}",
        json=transaction_payload(card["id"], type="INCOME", amount="10", version=created["version"]),
    )
    assert response.status_code == 200
    assert balance(signed_in, card["id"]) == "110.00"


def test_edit_moves_effect_between_cards(signed_in):
    first, second = make_card(signed_in, label="A"), make_card(signed_in, label="B")
    created = add_transaction(signed_in, first["id"], amount="40")
    signed_in.put(f"{TRANSACTIONS}/{created['id']}", json=transaction_payload(second["id"], amount="40", version=created["version"]))
    assert balance(signed_in, first["id"]) == "100.00"
    assert balance(signed_in, second["id"]) == "60.00"


def test_stale_version_returns_conflict_and_keeps_balance(signed_in):
    card = make_card(signed_in)
    created = add_transaction(signed_in, card["id"], amount="40")
    payload = transaction_payload(card["id"], amount="10", version=created["version"])
    assert signed_in.put(f"{TRANSACTIONS}/{created['id']}", json=payload).status_code == 200
    assert signed_in.put(f"{TRANSACTIONS}/{created['id']}", json=payload).status_code == 409
    assert balance(signed_in, card["id"]) == "90.00"


def test_failed_edit_leaves_balance_untouched(signed_in):
    card = make_card(signed_in)
    created = add_transaction(signed_in, card["id"], amount="40")
    payload = transaction_payload(card["id"] + 99, amount="10", version=created["version"])
    assert signed_in.put(f"{TRANSACTIONS}/{created['id']}", json=payload).status_code == 404
    assert balance(signed_in, card["id"]) == "60.00"


def test_transaction_requires_active_card(signed_in):
    card = make_card(signed_in)
    signed_in.delete(f"{CARDS}/{card['id']}")
    assert signed_in.post(TRANSACTIONS, json=transaction_payload(card["id"])).status_code == 404


def test_deleted_card_hidden_but_named_on_old_transactions(signed_in):
    card = make_card(signed_in, label="Old")
    created = add_transaction(signed_in, card["id"])
    signed_in.delete(f"{CARDS}/{card['id']}")
    assert signed_in.get(CARDS).json() == []
    shown = signed_in.get(f"{TRANSACTIONS}/{created['id']}").json()
    assert (shown["card_label"], shown["card_deleted"]) == ("Old", True)


def test_deleted_card_name_stays_in_list_but_not_in_pickers(signed_in):
    old = make_card(signed_in, label="Old")
    live = make_card(signed_in, label="Live")
    add_transaction(signed_in, old["id"])
    add_transaction(signed_in, live["id"])
    signed_in.delete(f"{CARDS}/{old['id']}")
    rows = {row["card_label"]: row for row in signed_in.get(TRANSACTIONS).json()}
    assert (rows["Old"]["card_deleted"], rows["Live"]["card_deleted"]) == (True, False)
    assert [card["label"] for card in signed_in.get(CARDS).json()] == ["Live"]
    assert [row["card_label"] for row in signed_in.get(TRANSACTIONS, params={"card_id": old["id"]}).json()] == ["Old"]
    assert [row["card_label"] for row in signed_in.get(TRANSACTIONS, params={"search": "old"}).json()] == ["Old"]


def test_undo_restores_mixed_balances_exactly_across_cards(signed_in):
    first = make_card(signed_in, label="First", amount="100.00")
    second = make_card(signed_in, label="Second", amount="50.00")
    ids = [
        add_transaction(signed_in, first["id"], amount="33.33")["id"],
        add_transaction(signed_in, first["id"], type="INCOME", amount="0.07", category="Salary")["id"],
        add_transaction(signed_in, second["id"], amount="19.99")["id"],
    ]
    before = (balance(signed_in, first["id"]), balance(signed_in, second["id"]))
    signed_in.post(f"{TRANSACTIONS}/bulk-delete", json={"ids": ids})
    assert (balance(signed_in, first["id"]), balance(signed_in, second["id"])) == ("100.00", "50.00")
    signed_in.post(f"{TRANSACTIONS}/bulk-undo", json={"ids": ids})
    assert (balance(signed_in, first["id"]), balance(signed_in, second["id"])) == before == ("66.74", "30.01")


def test_second_undo_does_not_double_apply(signed_in):
    card = make_card(signed_in)
    created = add_transaction(signed_in, card["id"], amount="10.00")
    signed_in.post(f"{TRANSACTIONS}/bulk-delete", json={"ids": [created["id"]]})
    assert signed_in.post(f"{TRANSACTIONS}/bulk-undo", json={"ids": [created["id"]]}).status_code == 200
    assert signed_in.post(f"{TRANSACTIONS}/bulk-undo", json={"ids": [created["id"]]}).status_code == 404
    assert balance(signed_in, card["id"]) == "90.00"


def test_bulk_delete_reverses_and_undo_restores(signed_in):
    card = make_card(signed_in)
    ids = [add_transaction(signed_in, card["id"], amount="10")["id"] for _ in range(2)]
    assert balance(signed_in, card["id"]) == "80.00"
    assert signed_in.post(f"{TRANSACTIONS}/bulk-delete", json={"ids": ids}).json()["undo_seconds"] == 30
    assert balance(signed_in, card["id"]) == "100.00"
    assert signed_in.get(TRANSACTIONS).json() == []
    assert len(signed_in.post(f"{TRANSACTIONS}/bulk-undo", json={"ids": ids}).json()) == 2
    assert balance(signed_in, card["id"]) == "80.00"


def test_undo_expires_after_grace_period(signed_in, db):
    from datetime import timedelta

    from app.models.transaction import Transaction

    card = make_card(signed_in)
    created = add_transaction(signed_in, card["id"])
    signed_in.post(f"{TRANSACTIONS}/bulk-delete", json={"ids": [created["id"]]})
    row = db.get(Transaction, created["id"])
    row.deleted_at -= timedelta(seconds=31)
    db.commit()
    assert signed_in.post(f"{TRANSACTIONS}/bulk-undo", json={"ids": [created["id"]]}).status_code == 404
    assert balance(signed_in, card["id"]) == "100.00"


def test_bulk_delete_is_atomic_when_an_id_is_missing(signed_in):
    card = make_card(signed_in)
    created = add_transaction(signed_in, card["id"], amount="10")
    assert signed_in.post(f"{TRANSACTIONS}/bulk-delete", json={"ids": [created["id"], 9999]}).status_code == 404
    assert balance(signed_in, card["id"]) == "90.00"
    assert len(signed_in.get(TRANSACTIONS).json()) == 1


def test_comments_are_encrypted_at_rest(signed_in, db):
    from app.models.transaction import Transaction

    card = make_card(signed_in)
    created = add_transaction(signed_in, card["id"], comments="secret note")
    assert signed_in.get(f"{TRANSACTIONS}/{created['id']}").json()["comments"] == "secret note"
    assert "secret note" not in db.get(Transaction, created["id"]).comments


def test_filters_search_and_sort(signed_in):
    card = make_card(signed_in, label="Wallet")
    add_transaction(signed_in, card["id"], occurred_at="2026-01-10T10:00:00", amount="5", category="Transport")
    add_transaction(signed_in, card["id"], occurred_at="2026-02-10T10:00:00", amount="9", type="INCOME", category="Bank")
    in_february = signed_in.get(TRANSACTIONS, params={"date_from": "2026-02-01", "date_to": "2026-02-28"}).json()
    assert [item["category"] for item in in_february] == ["Bank"]
    assert len(signed_in.get(TRANSACTIONS, params={"type": "EXPENSE"}).json()) == 1
    assert len(signed_in.get(TRANSACTIONS, params={"search": "trans"}).json()) == 1
    assert len(signed_in.get(TRANSACTIONS, params={"search": "wallet"}).json()) == 2
    assert signed_in.get(TRANSACTIONS, params={"search": "%"}).json() == []
    ascending = signed_in.get(TRANSACTIONS, params={"sort_by": "amount", "sort_dir": "asc"}).json()
    assert [item["amount"] for item in ascending] == ["5.00", "9.00"]
    assert signed_in.get(TRANSACTIONS, params={"sort_by": "comments"}).status_code == 422


def test_vienna_display_and_utc_storage(signed_in, db):
    from app.models.transaction import Transaction

    card = make_card(signed_in)
    created = add_transaction(signed_in, card["id"], occurred_at="2026-07-01T12:00:00")
    assert created["occurred_at"].startswith("2026-07-01T12:00:00")
    assert db.get(Transaction, created["id"]).occurred_at.hour == 10


def test_drift_detects_tampered_balance(signed_in, db):
    from app.models.card import Card

    card = make_card(signed_in)
    add_transaction(signed_in, card["id"], amount="10")
    assert signed_in.get(f"{CARDS}/drift").json() == []
    db.get(Card, card["id"]).amount += 500
    db.commit()
    assert signed_in.get(f"{CARDS}/drift").json() == [{"card_id": card["id"], "label": "Main", "stored": "95.00", "expected": "90.00"}]


def test_card_amount_edit_keeps_balance_derivable(signed_in):
    card = make_card(signed_in)
    add_transaction(signed_in, card["id"], amount="10")
    assert signed_in.patch(f"{CARDS}/{card['id']}", json={"amount": "500"}).json()["amount"] == "500.00"
    assert signed_in.get(f"{CARDS}/drift").json() == []
    assert signed_in.patch(f"{CARDS}/{card['id']}", json={"label": None}).status_code == 422
