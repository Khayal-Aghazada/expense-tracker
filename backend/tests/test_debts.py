import csv
import io
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.timeutil import vienna_today
from app.main import create_app
from app.models.audit import AuditLog
from app.models.debt import Debt, DebtRepayment
from app.models.email_queue import EmailQueueItem
from app.models.reminder_log import ReminderLog
from app.services.audit import AuditService
from app.services.reminder import ReminderKind
from tests.test_auth import OTHER_PASSWORD, arm_csrf, csrf_client, db, login, mailbox, register, verified
from tests.test_balance import add_transaction, balance, make_card, signed_in
from tests.test_reminders import queued, reminders_for

DEBTS = "/api/debts"
DASHBOARD = "/api/dashboard"
TRANSACTIONS = "/api/transactions"
EXPORT = "/api/data/export/debts"
OTHER_EMAIL = "other@example.com"


def day(offset):
    return (vienna_today() + timedelta(days=offset)).isoformat()


def debt_payload(**overrides):
    return {"person": "Anna", "direction": "OWED_TO_ME", "amount": "100.00", "currency": "EUR", "started_on": day(-30), **overrides}


def add_debt(client, **overrides):
    response = client.post(DEBTS, json=debt_payload(**overrides))
    assert response.status_code == 201, response.text
    return response.json()


def repay(client, debt_id, **overrides):
    return client.post(f"{DEBTS}/{debt_id}/repayments", json={"amount": "10.00", "repaid_on": day(0), **overrides})


def transactions(client):
    return client.get(TRANSACTIONS).json()


def test_debts_require_authentication(client):
    assert client.get(DEBTS).status_code == 401
    assert client.get(f"{DEBTS}/summary").status_code == 401


@pytest.mark.parametrize(
    "overrides",
    [
        {"person": ""},
        {"person": "x" * 61},
        {"amount": "0"},
        {"amount": "-5"},
        {"currency": "GBP"},
        {"direction": "BORROWED"},
        {"due_on": day(-31)},
        {"note": "x" * 1001},
    ],
)
def test_debt_rejects_invalid_input(signed_in, overrides):
    assert signed_in.post(DEBTS, json=debt_payload(**overrides)).status_code == 422


def test_create_returns_open_debt_with_full_remaining(signed_in):
    created = add_debt(signed_in, person="  Anna  ", note="lent for rent", due_on=day(5))
    assert (created["person"], created["status"], created["remaining"], created["paid"]) == ("Anna", "open", "100.00", "0.00")
    assert (created["overdue"], created["note"], created["repayments"]) == (False, "lent for rent", [])
    assert signed_in.get(f"{DEBTS}/{created['id']}").json() == created


def test_note_and_comment_are_encrypted_at_rest(signed_in, db):
    created = add_debt(signed_in, note="secret note")
    repay(signed_in, created["id"], comment="secret comment")
    assert "secret note" not in db.get(Debt, created["id"]).note
    assert "secret comment" not in db.scalar(select(DebtRepayment.comment))
    assert signed_in.get(f"{DEBTS}/{created['id']}").json()["repayments"][0]["comment"] == "secret comment"


def test_remaining_math_and_auto_settle_and_reopen(signed_in):
    debt = add_debt(signed_in)
    first = repay(signed_in, debt["id"], amount="30.25").json()
    assert (first["paid"], first["remaining"], first["status"]) == ("30.25", "69.75", "open")
    second = repay(signed_in, debt["id"], amount="69.75").json()
    assert (second["remaining"], second["status"]) == ("0.00", "settled")
    assert len(second["repayments"]) == 2
    reopened = signed_in.delete(f"{DEBTS}/{debt['id']}/repayments/{second['repayments'][1]['id']}").json()
    assert (reopened["remaining"], reopened["status"]) == ("69.75", "open")


def test_over_repayment_is_rejected(signed_in):
    debt = add_debt(signed_in, amount="50.00")
    repay(signed_in, debt["id"], amount="20.00")
    assert repay(signed_in, debt["id"], amount="30.01").status_code == 422
    assert repay(signed_in, debt["id"], amount="0").status_code == 422
    assert signed_in.get(f"{DEBTS}/{debt['id']}").json()["remaining"] == "30.00"
    assert repay(signed_in, debt["id"], amount="30.00").json()["status"] == "settled"
    assert repay(signed_in, debt["id"], amount="0.01").status_code == 422


def test_recording_requires_card(signed_in):
    debt = add_debt(signed_in)
    assert repay(signed_in, debt["id"], record_transaction=True).status_code == 422


def test_filters_by_direction_status_and_person(signed_in):
    owed = add_debt(signed_in, person="Anna")
    add_debt(signed_in, person="Bob", direction="I_OWE")
    repay(signed_in, owed["id"], amount="100.00")
    assert len(signed_in.get(DEBTS).json()) == 2
    assert [item["person"] for item in signed_in.get(DEBTS, params={"direction": "I_OWE"}).json()] == ["Bob"]
    assert [item["person"] for item in signed_in.get(DEBTS, params={"status": "settled"}).json()] == ["Anna"]
    assert [item["person"] for item in signed_in.get(DEBTS, params={"person": "ann"}).json()] == ["Anna"]
    assert signed_in.get(DEBTS, params={"person": "%"}).json() == []


def test_update_checks_version_paid_amount_and_currency(signed_in):
    debt = add_debt(signed_in)
    repay(signed_in, debt["id"], amount="40.00")
    url = f"{DEBTS}/{debt['id']}"
    current = signed_in.get(url).json()
    assert signed_in.put(url, json=debt_payload(amount="30.00", version=current["version"])).status_code == 422
    assert signed_in.put(url, json=debt_payload(currency="USD", version=current["version"])).status_code == 422
    updated = signed_in.put(url, json=debt_payload(amount="40.00", person="Anya", version=current["version"]))
    assert updated.status_code == 200
    assert (updated.json()["status"], updated.json()["remaining"], updated.json()["person"]) == ("settled", "0.00", "Anya")
    assert signed_in.put(url, json=debt_payload(version=current["version"])).status_code == 409


def test_delete_removes_repayments_and_keeps_recorded_transactions(signed_in):
    card = make_card(signed_in)
    debt = add_debt(signed_in)
    repay(signed_in, debt["id"], amount="10.00", record_transaction=True, card_id=card["id"])
    assert signed_in.delete(f"{DEBTS}/{debt['id']}").status_code == 204
    assert signed_in.get(f"{DEBTS}/{debt['id']}").status_code == 404
    assert len(transactions(signed_in)) == 1
    assert balance(signed_in, card["id"]) == "110.00"


def test_repayment_without_transaction_leaves_cards_and_dashboard_untouched(signed_in):
    card = make_card(signed_in)
    add_transaction(signed_in, card["id"], type="INCOME", amount="50.00", category="Salary")
    before = signed_in.get(DASHBOARD).json()
    debt = add_debt(signed_in)
    add_debt(signed_in, person="Bob", direction="I_OWE", amount="20.00")
    repay(signed_in, debt["id"], amount="15.00")
    after = signed_in.get(DASHBOARD).json()
    assert balance(signed_in, card["id"]) == "150.00"
    assert after["summary"] == before["summary"] and after["total_balance"] == before["total_balance"]
    assert after["categories"] == before["categories"]
    assert (after["debts_owed_to_me"], after["debts_i_owe"]) == ("85.00", "20.00")
    assert len(transactions(signed_in)) == 1


def test_owed_to_me_repayment_records_income(signed_in):
    card = make_card(signed_in)
    debt = add_debt(signed_in, person="Anna")
    result = repay(signed_in, debt["id"], amount="25.00", comment="rent share", record_transaction=True, card_id=card["id"])
    assert result.status_code == 201
    link = result.json()["repayments"][0]["transaction_id"]
    [created] = transactions(signed_in)
    assert (created["id"], created["type"], created["category"], created["amount"]) == (link, "INCOME", "Other", "25.00")
    assert (created["comments"], created["card_id"]) == ("Anna: rent share", card["id"])
    assert balance(signed_in, card["id"]) == "125.00"
    assert signed_in.get(DASHBOARD).json()["summary"]["income"] == "25.00"


def test_i_owe_repayment_records_debt_expense(signed_in):
    card = make_card(signed_in)
    debt = add_debt(signed_in, person="Bob", direction="I_OWE")
    repay(signed_in, debt["id"], amount="40.00", record_transaction=True, card_id=card["id"])
    [created] = transactions(signed_in)
    assert (created["type"], created["category"], created["amount"], created["comments"]) == ("EXPENSE", "Debt", "40.00", "Bob")
    assert balance(signed_in, card["id"]) == "60.00"


def test_recorded_amount_converted_to_card_currency(signed_in):
    card = make_card(signed_in, label="Euro", currency="EUR")
    debt = add_debt(signed_in, currency="AZN", amount="100.00")
    repay(signed_in, debt["id"], amount="10.00", record_transaction=True, card_id=card["id"])
    [created] = transactions(signed_in)
    assert (created["amount"], created["currency"]) == ("5.46", "EUR")
    assert signed_in.get(f"{DEBTS}/{debt['id']}").json()["remaining"] == "90.00"
    assert balance(signed_in, card["id"]) == "105.46"


def test_recording_rolls_back_everything_on_failure(signed_in, monkeypatch):
    card = make_card(signed_in)
    debt = add_debt(signed_in)

    def explode(*_args, **_kwargs):
        raise RuntimeError

    monkeypatch.setattr(AuditService, "record", explode)
    assert repay(signed_in, debt["id"], record_transaction=True, card_id=card["id"]).status_code == 500
    monkeypatch.undo()
    assert transactions(signed_in) == []
    assert balance(signed_in, card["id"]) == "100.00"
    current = signed_in.get(f"{DEBTS}/{debt['id']}").json()
    assert (current["repayments"], current["remaining"]) == ([], "100.00")


def test_recording_needs_own_active_card(signed_in):
    card = make_card(signed_in)
    debt = add_debt(signed_in)
    signed_in.delete(f"/api/cards/{card['id']}")
    assert repay(signed_in, debt["id"], record_transaction=True, card_id=card["id"]).status_code == 404
    assert repay(signed_in, debt["id"], record_transaction=True, card_id=card["id"] + 99).status_code == 404
    assert signed_in.get(f"{DEBTS}/{debt['id']}").json()["repayments"] == []


def test_deleting_repayment_deletes_its_transaction_and_reverses_balance(signed_in):
    card = make_card(signed_in)
    debt = add_debt(signed_in)
    created = repay(signed_in, debt["id"], amount="30.00", record_transaction=True, card_id=card["id"]).json()
    reopened = signed_in.delete(f"{DEBTS}/{debt['id']}/repayments/{created['repayments'][0]['id']}").json()
    assert (reopened["remaining"], reopened["repayments"]) == ("100.00", [])
    assert transactions(signed_in) == []
    assert balance(signed_in, card["id"]) == "100.00"
    assert signed_in.get("/api/cards/drift").json() == []


def test_deleting_transaction_keeps_repayment_and_clears_link(signed_in):
    card = make_card(signed_in)
    debt = add_debt(signed_in)
    created = repay(signed_in, debt["id"], amount="30.00", record_transaction=True, card_id=card["id"]).json()
    transaction_id = created["repayments"][0]["transaction_id"]
    assert signed_in.post(f"{TRANSACTIONS}/bulk-delete", json={"ids": [transaction_id]}).status_code == 200
    current = signed_in.get(f"{DEBTS}/{debt['id']}").json()
    assert (current["remaining"], current["status"], current["repayments"][0]["transaction_id"]) == ("70.00", "open", None)
    assert balance(signed_in, card["id"]) == "100.00"
    repayment_id = current["repayments"][0]["id"]
    assert signed_in.delete(f"{DEBTS}/{debt['id']}/repayments/{repayment_id}").status_code == 200
    assert balance(signed_in, card["id"]) == "100.00"


def test_summary_converts_and_groups_by_person(signed_in):
    add_debt(signed_in, person="Anna", amount="100.00")
    add_debt(signed_in, person="anna", direction="I_OWE", amount="30.00")
    add_debt(signed_in, person="Bob", amount="100.00", currency="AZN")
    settled = add_debt(signed_in, person="Carl", amount="50.00")
    repay(signed_in, settled["id"], amount="50.00")
    body = signed_in.get(f"{DEBTS}/summary").json()
    assert (body["currency"], body["owed_to_me"], body["i_owe"]) == ("EUR", "154.63", "30.00")
    assert body["people"] == [
        {"person": "Anna", "owed_to_me": "100.00", "i_owe": "30.00"},
        {"person": "Bob", "owed_to_me": "54.63", "i_owe": "0.00"},
    ]
    assert signed_in.get(DASHBOARD, params={"currency": "USD"}).json()["debts_owed_to_me"] == "167.00"


def test_overdue_flag_needs_open_status_and_past_due_date(signed_in):
    late = add_debt(signed_in, due_on=day(-1))
    add_debt(signed_in, person="Bob", due_on=day(0))
    paid = add_debt(signed_in, person="Carl", due_on=day(-1), amount="5.00")
    repay(signed_in, paid["id"], amount="5.00")
    flags = {item["person"]: item["overdue"] for item in signed_in.get(DEBTS).json()}
    assert flags == {"Anna": True, "Bob": False, "Carl": False}
    assert late["overdue"] is True


def test_overdue_debts_are_batched_into_one_idempotent_reminder(signed_in, db, settings):
    add_debt(signed_in, person="Anna", due_on=day(-2))
    add_debt(signed_in, person="Bob", direction="I_OWE", amount="20.00", due_on=day(-1))
    add_debt(signed_in, person="Future", due_on=day(3))
    add_debt(signed_in, person="NoDue")
    paid = add_debt(signed_in, person="Paid", due_on=day(-5), amount="5.00")
    repay(signed_in, paid["id"], amount="5.00")
    service = reminders_for(db, settings)
    before = queued(db)
    assert service.send() == 1
    assert queued(db) == before + 1
    entry = db.scalars(select(EmailQueueItem).order_by(EmailQueueItem.id.desc())).first()
    assert entry.subject == "Overdue debts"
    assert db.scalar(select(func.count()).select_from(ReminderLog).where(ReminderLog.kind == ReminderKind.DEBT_OVERDUE.value)) == 1
    assert service.send() == 0
    assert queued(db) == before + 1
    assert service.send(force=True) == 1
    assert db.scalar(select(func.count()).select_from(ReminderLog).where(ReminderLog.kind == ReminderKind.DEBT_OVERDUE.value)) == 1


def test_reminder_skips_users_without_overdue_debts(signed_in, db, settings):
    add_debt(signed_in, due_on=day(2))
    assert reminders_for(db, settings).send() == 0


def test_cross_user_access_is_not_found(signed_in, settings, migrated_engine, mailbox):
    card = make_card(signed_in)
    debt = add_debt(signed_in)
    created = repay(signed_in, debt["id"], record_transaction=True, card_id=card["id"]).json()
    repayment_id = created["repayments"][0]["id"]
    with TestClient(create_app(settings, migrated_engine), base_url="http://localhost") as other:
        arm_csrf(other)
        register(other, OTHER_EMAIL, OTHER_PASSWORD)
        other.post("/api/auth/verify-email", json={"token": mailbox(OTHER_EMAIL)[-1]})
        login(other, OTHER_EMAIL, OTHER_PASSWORD)
        own_card = make_card(other, label="Mine")
        own_debt = add_debt(other, person="Mine")
        url = f"{DEBTS}/{debt['id']}"
        assert other.get(url).status_code == 404
        assert other.put(url, json=debt_payload(version=1)).status_code == 404
        assert other.delete(url).status_code == 404
        assert repay(other, debt["id"]).status_code == 404
        assert other.delete(f"{url}/repayments/{repayment_id}").status_code == 404
        assert other.delete(f"{DEBTS}/{own_debt['id']}/repayments/{repayment_id}").status_code == 404
        assert repay(other, own_debt["id"], record_transaction=True, card_id=card["id"]).status_code == 404
        assert [item["person"] for item in other.get(DEBTS).json()] == ["Mine"]
        assert other.get(f"{DEBTS}/summary").json()["owed_to_me"] == "100.00"
        assert own_card["id"] != card["id"]
    assert signed_in.get(f"{DEBTS}/{debt['id']}").json()["repayments"][0]["id"] == repayment_id
    assert balance(signed_in, card["id"]) == "110.00"


def test_repayment_of_another_debt_is_not_found(signed_in):
    first, second = add_debt(signed_in), add_debt(signed_in, person="Bob")
    created = repay(signed_in, first["id"]).json()
    assert signed_in.delete(f"{DEBTS}/{second['id']}/repayments/{created['repayments'][0]['id']}").status_code == 404


def test_export_lists_debts_and_repayments(signed_in):
    debt = add_debt(signed_in, person="=Anna", note="n")
    repay(signed_in, debt["id"], amount="10.00", comment="first")
    response = signed_in.get(EXPORT, params={"format": "csv"})
    assert response.status_code == 200 and "debts.csv" in response.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert rows[0][:4] == ["Date", "Type", "Person", "Amount"]
    assert [row[1] for row in rows[1:]] == ["DEBT", "REPAYMENT"]
    assert rows[1][2] == "'=Anna" and rows[1][6] == "90.00" and rows[1][7] == "open"
    assert (rows[2][3], rows[2][9]) == ("10.00", "first")
    assert signed_in.get(EXPORT, params={"format": "xlsx"}).status_code == 200
    assert signed_in.get(EXPORT, params={"format": "pdf"}).status_code == 200


def test_export_is_scoped_to_user(signed_in, settings, migrated_engine, mailbox):
    add_debt(signed_in)
    with TestClient(create_app(settings, migrated_engine), base_url="http://localhost") as other:
        arm_csrf(other)
        register(other, OTHER_EMAIL, OTHER_PASSWORD)
        other.post("/api/auth/verify-email", json={"token": mailbox(OTHER_EMAIL)[-1]})
        login(other, OTHER_EMAIL, OTHER_PASSWORD)
        rows = list(csv.reader(io.StringIO(other.get(EXPORT, params={"format": "csv"}).content.decode("utf-8-sig"))))
    assert len(rows) == 1


def test_writes_are_audited(signed_in, db):
    debt = add_debt(signed_in)
    repayment = repay(signed_in, debt["id"]).json()["repayments"][0]
    current = signed_in.get(f"{DEBTS}/{debt['id']}").json()
    signed_in.put(f"{DEBTS}/{debt['id']}", json=debt_payload(version=current["version"]))
    signed_in.delete(f"{DEBTS}/{debt['id']}/repayments/{repayment['id']}")
    signed_in.delete(f"{DEBTS}/{debt['id']}")
    events = set(db.scalars(select(AuditLog.event)))
    assert {"debt_create", "debt_update", "debt_delete", "debt_repayment_add", "debt_repayment_delete"} <= events
