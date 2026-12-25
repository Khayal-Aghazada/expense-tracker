import io

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.cli import recalc_balances
from app.main import create_app
from app.models.transfer import Transfer
from app.services.audit import AuditService
from tests.test_auth import OTHER_PASSWORD, arm_csrf, csrf_client, db, login, mailbox, register, verified
from tests.test_balance import CARDS, add_transaction, balance, make_card, signed_in

TRANSFERS = "/api/transfers"
DASHBOARD = "/api/dashboard"
TOP = "/api/reports/top"
EXPORT = "/api/data/export"
OTHER_EMAIL = "other@example.com"


def transfer_payload(from_id, to_id, **overrides):
    return {"occurred_at": "2026-03-01T12:00:00", "from_card_id": from_id, "to_card_id": to_id, "amount_out": "40.00", **overrides}


def add_transfer(client, from_id, to_id, **overrides):
    response = client.post(TRANSFERS, json=transfer_payload(from_id, to_id, **overrides))
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
def pair(signed_in):
    return make_card(signed_in, label="A"), make_card(signed_in, label="B", amount="10.00")


@pytest.fixture
def cross(signed_in):
    return make_card(signed_in, label="Euro", currency="EUR"), make_card(signed_in, label="Manat", amount="0", currency="AZN")


def test_transfers_require_authentication(client):
    assert client.get(TRANSFERS).status_code == 401


def test_same_currency_moves_balance_and_forces_equal_amounts(signed_in, pair):
    first, second = pair
    created = add_transfer(signed_in, first["id"], second["id"])
    assert (created["amount_out"], created["amount_in"]) == ("40.00", "40.00")
    assert (balance(signed_in, first["id"]), balance(signed_in, second["id"])) == ("60.00", "50.00")
    mismatch = transfer_payload(first["id"], second["id"], amount_in="39.00")
    assert signed_in.post(TRANSFERS, json=mismatch).status_code == 422
    assert balance(signed_in, first["id"]) == "60.00"


def test_cross_currency_defaults_to_rate_and_accepts_override(signed_in, cross):
    euro, manat = cross
    converted = add_transfer(signed_in, euro["id"], manat["id"], amount_out="10.00")
    assert converted["amount_in"] == "18.31"
    custom = add_transfer(signed_in, euro["id"], manat["id"], amount_out="10.00", amount_in="17.00")
    assert custom["amount_in"] == "17.00"
    assert (balance(signed_in, euro["id"]), balance(signed_in, manat["id"])) == ("80.00", "35.31")


@pytest.mark.parametrize("overrides", [{"amount_out": "0"}, {"amount_out": "-1"}, {"amount_in": "0"}, {"comments": "x" * 1001}])
def test_transfer_rejects_invalid_amounts(signed_in, pair, overrides):
    assert signed_in.post(TRANSFERS, json=transfer_payload(pair[0]["id"], pair[1]["id"], **overrides)).status_code == 422


def test_transfer_requires_different_cards(signed_in, pair):
    assert signed_in.post(TRANSFERS, json=transfer_payload(pair[0]["id"], pair[0]["id"])).status_code == 422


def test_edit_reverses_old_effect_and_applies_new(signed_in, pair):
    first, second = pair
    third = make_card(signed_in, label="C", amount="0")
    created = add_transfer(signed_in, first["id"], second["id"])
    payload = transfer_payload(first["id"], third["id"], amount_out="15.00", version=created["version"])
    response = signed_in.put(f"{TRANSFERS}/{created['id']}", json=payload)
    assert response.status_code == 200
    assert [balance(signed_in, card["id"]) for card in (first, second, third)] == ["85.00", "10.00", "15.00"]


def test_stale_version_returns_conflict_and_keeps_balance(signed_in, pair):
    first, second = pair
    created = add_transfer(signed_in, first["id"], second["id"])
    payload = transfer_payload(first["id"], second["id"], amount_out="10.00", version=created["version"])
    assert signed_in.put(f"{TRANSFERS}/{created['id']}", json=payload).status_code == 200
    assert signed_in.put(f"{TRANSFERS}/{created['id']}", json=payload).status_code == 409
    assert (balance(signed_in, first["id"]), balance(signed_in, second["id"])) == ("90.00", "20.00")


def test_delete_reverses_both_sides(signed_in, cross):
    euro, manat = cross
    created = add_transfer(signed_in, euro["id"], manat["id"], amount_in="21.00")
    assert signed_in.delete(f"{TRANSFERS}/{created['id']}").status_code == 204
    assert (balance(signed_in, euro["id"]), balance(signed_in, manat["id"])) == ("100.00", "0.00")
    assert signed_in.get(TRANSFERS).json() == []
    assert signed_in.get(f"{TRANSFERS}/{created['id']}").status_code == 404
    assert signed_in.get(f"{CARDS}/drift").json() == []


def test_deleted_card_cannot_receive_new_transfers_but_old_ones_keep_name(signed_in, pair):
    first, second = pair
    created = add_transfer(signed_in, first["id"], second["id"])
    signed_in.delete(f"{CARDS}/{second['id']}")
    assert signed_in.post(TRANSFERS, json=transfer_payload(first["id"], second["id"])).status_code == 404
    assert signed_in.post(TRANSFERS, json=transfer_payload(second["id"], first["id"])).status_code == 404
    shown = signed_in.get(f"{TRANSFERS}/{created['id']}").json()
    assert (shown["to_card_label"], shown["to_card_deleted"], shown["from_card_deleted"]) == ("B", True, False)
    assert signed_in.delete(f"{TRANSFERS}/{created['id']}").status_code == 204
    assert balance(signed_in, first["id"]) == "100.00"


def test_cross_user_access_is_not_found(signed_in, pair, settings, migrated_engine, mailbox):
    first, second = pair
    created = add_transfer(signed_in, first["id"], second["id"])
    with TestClient(create_app(settings, migrated_engine), base_url="http://localhost") as other:
        arm_csrf(other)
        register(other, OTHER_EMAIL, OTHER_PASSWORD)
        other.post("/api/auth/verify-email", json={"token": mailbox(OTHER_EMAIL)[-1]})
        login(other, OTHER_EMAIL, OTHER_PASSWORD)
        own = make_card(other, label="Mine")
        url = f"{TRANSFERS}/{created['id']}"
        payload = transfer_payload(own["id"], own["id"] + 1, version=1)
        assert other.get(url).status_code == 404
        assert other.put(url, json=payload).status_code == 404
        assert other.delete(url).status_code == 404
        assert other.get(TRANSFERS).json() == []
        assert other.post(TRANSFERS, json=transfer_payload(first["id"], own["id"])).status_code == 404
        assert other.post(TRANSFERS, json=transfer_payload(own["id"], second["id"])).status_code == 404
    assert (balance(signed_in, first["id"]), balance(signed_in, second["id"])) == ("60.00", "50.00")


def test_failure_rolls_back_transfer_and_balances(signed_in, pair, monkeypatch):
    first, second = pair

    def explode(*_args, **_kwargs):
        raise RuntimeError

    monkeypatch.setattr(AuditService, "record", explode)
    assert signed_in.post(TRANSFERS, json=transfer_payload(first["id"], second["id"])).status_code == 500
    monkeypatch.undo()
    assert (balance(signed_in, first["id"]), balance(signed_in, second["id"])) == ("100.00", "10.00")
    assert signed_in.get(TRANSFERS).json() == []


def test_comments_are_encrypted_at_rest(signed_in, pair, db):
    created = add_transfer(signed_in, pair[0]["id"], pair[1]["id"], comments="secret note")
    assert signed_in.get(f"{TRANSFERS}/{created['id']}").json()["comments"] == "secret note"
    assert "secret note" not in db.get(Transfer, created["id"]).comments


def test_vienna_display_and_utc_storage(signed_in, pair, db):
    created = add_transfer(signed_in, pair[0]["id"], pair[1]["id"], occurred_at="2026-07-01T12:00:00")
    assert created["occurred_at"].startswith("2026-07-01T12:00:00")
    assert db.get(Transfer, created["id"]).occurred_at.hour == 10


def test_filters_by_date_card_and_search(signed_in, pair):
    first, second = pair
    third = make_card(signed_in, label="Savings", amount="0")
    add_transfer(signed_in, first["id"], second["id"], occurred_at="2026-01-10T10:00:00")
    add_transfer(signed_in, second["id"], third["id"], occurred_at="2026-02-10T10:00:00", amount_out="5.00")
    assert len(signed_in.get(TRANSFERS, params={"date_from": "2026-02-01", "date_to": "2026-02-28"}).json()) == 1
    assert len(signed_in.get(TRANSFERS, params={"card_id": second["id"]}).json()) == 2
    assert len(signed_in.get(TRANSFERS, params={"card_id": first["id"]}).json()) == 1
    assert len(signed_in.get(TRANSFERS, params={"search": "sav"}).json()) == 1
    assert signed_in.get(TRANSFERS, params={"search": "%"}).json() == []


def dashboard_without_balance(client, **params):
    body = client.get(DASHBOARD, params=params).json()
    body.pop("total_balance")
    return body


@pytest.mark.parametrize("amount_in", [None, "30.00"])
def test_transfers_are_excluded_from_dashboard_and_reports(signed_in, cross, amount_in):
    euro, manat = cross
    other = make_card(signed_in, label="Other", amount="5.00", currency="EUR")
    add_transaction(signed_in, euro["id"], amount="12.00")
    add_transaction(signed_in, manat["id"], type="INCOME", amount="7.00", category="Salary")
    params = {"date_from": "2026-01-01", "date_to": "2026-12-31"}
    dashboard_before = dashboard_without_balance(signed_in, **params)
    top_before = signed_in.get(TOP, params=params).json()
    total_before = signed_in.get(DASHBOARD, params=params).json()["total_balance"]
    add_transfer(signed_in, euro["id"], manat["id"], amount_in=amount_in)
    add_transfer(signed_in, euro["id"], other["id"], amount_out="9.00")
    assert dashboard_without_balance(signed_in, **params) == dashboard_before
    assert signed_in.get(TOP, params=params).json() == top_before
    same_currency = signed_in.get(DASHBOARD, params=params).json()["total_balance"]
    assert same_currency != total_before or amount_in is None


def test_same_currency_transfer_keeps_total_balance(signed_in, pair):
    before = signed_in.get(DASHBOARD).json()["total_balance"]
    add_transfer(signed_in, pair[0]["id"], pair[1]["id"])
    assert signed_in.get(DASHBOARD).json()["total_balance"] == before


def test_drift_includes_transfers(signed_in, cross, db):
    from app.models.card import Card

    euro, manat = cross
    add_transfer(signed_in, euro["id"], manat["id"], amount_in="21.00")
    assert signed_in.get(f"{CARDS}/drift").json() == []
    db.get(Card, manat["id"]).amount += 100
    db.commit()
    assert signed_in.get(f"{CARDS}/drift").json() == [{"card_id": manat["id"], "label": "Manat", "stored": "22.00", "expected": "21.00"}]


def test_recalc_cli_counts_transfers(signed_in, cross, db, migrated_engine, monkeypatch, capsys):
    euro, manat = cross
    add_transfer(signed_in, euro["id"], manat["id"], amount_in="21.00")
    monkeypatch.setattr(recalc_balances, "default_engine", lambda: migrated_engine)
    assert recalc_balances.main([]) == 0
    assert "No drift" in capsys.readouterr().out
    from app.models.card import Card

    db.get(Card, euro["id"]).amount -= 300
    db.commit()
    assert recalc_balances.main([]) == 1
    assert "Euro" in capsys.readouterr().out
    assert recalc_balances.main(["--fix"]) == 0
    assert recalc_balances.main([]) == 0
    assert balance(signed_in, euro["id"]) == "60.00"


def test_exports_include_transfers(signed_in, cross):
    euro, manat = cross
    add_transaction(signed_in, euro["id"], amount="5.00")
    add_transfer(signed_in, euro["id"], manat["id"], amount_in="21.00", comments="move")
    csv_body = signed_in.get(EXPORT, params={"format": "csv"}).content.decode("utf-8-sig")
    assert "TRANSFER,21.00 AZN,40.00,EUR,Euro -> Manat,move" in csv_body
    sheet = load_workbook(io.BytesIO(signed_in.get(EXPORT, params={"format": "xlsx"}).content)).active
    assert sorted(row[1].value for row in sheet.iter_rows(min_row=2)) == ["EXPENSE", "TRANSFER"]
    only_expenses = signed_in.get(EXPORT, params={"format": "csv", "type": "EXPENSE"}).content.decode("utf-8-sig")
    assert "TRANSFER" not in only_expenses


def test_audit_log_records_transfer_events(signed_in, pair):
    created = add_transfer(signed_in, pair[0]["id"], pair[1]["id"])
    signed_in.put(f"{TRANSFERS}/{created['id']}", json=transfer_payload(pair[0]["id"], pair[1]["id"], version=created["version"]))
    signed_in.delete(f"{TRANSFERS}/{created['id']}")
    events = [entry["event"] for entry in signed_in.get("/api/account/audit").json()]
    assert {"transfer_create", "transfer_update", "transfer_delete"} <= set(events)
