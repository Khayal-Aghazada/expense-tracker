import base64
from datetime import datetime
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.crypto import Cipher
from app.models.email_queue import EmailQueueItem
from app.repositories.audit import AuditRepository
from app.schemas.transaction import TransactionOut
from app.services.email import Attachment, SmtpSender
from app.services.report import _transaction_row
from tests.test_auth import EMAIL, csrf_client, db, login, mailbox, verified
from tests.test_balance import add_transaction, make_card, signed_in

TOP = "/api/reports/top"
PDF = "/api/reports/pdf"
EMAIL_REPORT = "/api/reports/email"
RANGE = {"date_from": "2026-03-01", "date_to": "2026-03-31"}


@pytest.fixture
def mixed(signed_in):
    eur = make_card(signed_in, label="Euro", currency="EUR")
    azn = make_card(signed_in, label="Manat", currency="AZN")
    for amount in ("10.00", "20.00", "30.00", "40.00", "50.00", "60.00"):
        add_transaction(signed_in, eur["id"], amount=amount)
    add_transaction(signed_in, azn["id"], amount="100.00")
    add_transaction(signed_in, eur["id"], type="INCOME", amount="5.00", category="Salary")
    add_transaction(signed_in, eur["id"], type="INCOME", amount="9.00", category="Salary", occurred_at="2026-05-01T10:00:00")
    return signed_in


def test_reports_require_authentication(client):
    assert client.get(TOP).status_code == 401
    assert client.get(PDF, params=RANGE).status_code == 401


def test_top_expenses_are_ranked_by_converted_amount(mixed):
    body = mixed.get(TOP).json()
    assert [item["converted_amount"] for item in body["expenses"]] == ["60.00", "54.63", "50.00", "40.00", "30.00"]
    assert body["expenses"][1]["currency"] == "AZN"
    assert body["expenses"][1]["amount"] == "100.00"
    assert body["expenses"][1]["card_label"] == "Manat"


def test_top_earnings_and_range(mixed):
    assert [item["converted_amount"] for item in mixed.get(TOP).json()["earnings"]] == ["9.00", "5.00"]
    assert [item["converted_amount"] for item in mixed.get(TOP, params=RANGE).json()["earnings"]] == ["5.00"]


def test_top_respects_currency_parameter(mixed):
    body = mixed.get(TOP, params={"currency": "USD"}).json()
    assert body["currency"] == "USD"
    assert body["expenses"][0]["converted_amount"] == "64.80"


@pytest.mark.parametrize("params", [{}, {"date_from": "2026-03-01"}, {"date_to": "2026-03-31"}])
def test_pdf_requires_both_dates(signed_in, params):
    assert signed_in.get(PDF, params=params).status_code == 422


def test_pdf_rejects_range_over_five_years(signed_in):
    assert signed_in.get(PDF, params={"date_from": "2020-01-01", "date_to": "2026-03-01"}).status_code == 422
    assert signed_in.get(PDF, params={"date_from": "2021-03-01", "date_to": "2026-03-01"}).status_code == 200


def test_pdf_download(mixed):
    response = mixed.get(PDF, params=RANGE)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")
    assert "report_2026-03-01_2026-03-31.pdf" in response.headers["content-disposition"]


def test_pdf_swaps_reversed_range_and_handles_empty(signed_in):
    response = signed_in.get(PDF, params={"date_from": "2026-03-31", "date_to": "2026-03-01"})
    assert response.status_code == 200
    assert "report_2026-03-01_2026-03-31.pdf" in response.headers["content-disposition"]


def test_pdf_download_is_audited(mixed, db):
    mixed.get(PDF, params=RANGE)
    events = [entry.event for entry in AuditRepository(db, 1).recent(0, 50)]
    assert "export" in events


def test_email_report_queues_pdf_for_account_address(mixed, db, settings):
    response = mixed.post(EMAIL_REPORT, json={"date_from": "2026-03-31", "date_to": "2026-03-01"})
    assert response.status_code == 202
    item = db.scalars(select(EmailQueueItem).where(EmailQueueItem.attachment_name.is_not(None))).one()
    assert item.to_address == EMAIL
    assert item.attachment_name == "report_2026-03-01_2026-03-31.pdf"
    assert base64.b64decode(Cipher(settings.fernet_key_list).decrypt(item.attachment)).startswith(b"%PDF")
    assert "report_email" in [entry.event for entry in AuditRepository(db, 1).recent(0, 50)]


def test_email_report_rejects_invalid_range(signed_in):
    assert signed_in.post(EMAIL_REPORT, json={"date_from": "2020-01-01", "date_to": "2026-03-01"}).status_code == 422
    assert signed_in.post(EMAIL_REPORT, json={"date_from": "2026-03-01"}).status_code == 422
    assert signed_in.post(EMAIL_REPORT, json={**RANGE, "to": "other@example.com"}).status_code == 422


def test_smtp_sender_attaches_pdf(settings):
    sent = []

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def login(self, *_):
            return None

        def send_message(self, message):
            sent.append(message)

    sender = SmtpSender(settings.model_copy(update={"smtp_from": "from@example.com", "smtp_user": "user", "smtp_password": "pw"}))
    sender._connect = Connection
    sender.send("to@example.com", "Subject", "Body", Attachment("report.pdf", b"%PDF-1.4"))
    attachments = list(sent[0].iter_attachments())
    assert [(part.get_filename(), part.get_content()) for part in attachments] == [("report.pdf", b"%PDF-1.4")]


@pytest.mark.parametrize("value", ["=SUM(A1)", "+1", "-1", "@cmd"])
def test_report_rows_escape_formulas(value):
    item = TransactionOut(
        id=1,
        occurred_at=datetime(2026, 3, 1, 12, 0),
        amount=Decimal("1.00"),
        type="EXPENSE",
        category="Other",
        comments=value,
        card_id=1,
        card_label=value,
        card_deleted=False,
        currency="EUR",
        version=1,
    )
    row = _transaction_row(item)
    assert row[4] == f"'{value}"
    assert row[5] == f"'{value}"
