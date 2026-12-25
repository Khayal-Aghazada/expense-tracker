import csv
import io

import pytest
from openpyxl import load_workbook

from tests.test_auth import csrf_client, db, login, mailbox, verified
from tests.test_balance import TRANSACTIONS, add_transaction, balance, make_card, signed_in

PREVIEW = "/api/data/import/preview"
IMPORT = "/api/data/import"
EXPORT = "/api/data/export"

BLOCK = "🔴 Expenses\n📅 01.03.26, 12:30\n💰 Expense: 1,3\n💳 Card: revolut\n"


def upload(client, text, url=IMPORT):
    data = text if isinstance(text, bytes) else text.encode("utf-8")
    return client.post(url, content=data, headers={"content-type": "text/plain"})


def block(kind="🔴 Expenses", when="01.03.26, 12:30", label="Expense", amount="1.3", card="Revolut", extra=""):
    return f"{kind}\n📅 {when}\n💰 {label}: {amount}\n💳 Card: {card}\n{extra}\n"


def test_import_requires_authentication(client):
    assert upload(client, BLOCK, PREVIEW).status_code in (401, 403)


def test_preview_counts_without_writing(signed_in):
    card = make_card(signed_in, label="Revolut")
    report = upload(signed_in, BLOCK + "\n" + block(kind="🟢 Income", label="Income", amount="20"), PREVIEW).json()
    assert (report["new"], report["duplicate"], report["invalid"]) == (2, 0, 0)
    assert signed_in.get(TRANSACTIONS).json() == []
    assert balance(signed_in, card["id"]) == "100.00"


def test_confirm_imports_and_updates_balance(signed_in):
    card = make_card(signed_in, label="Revolut")
    text = BLOCK + "\n" + block(kind="🟢 Income", label="Income", amount="20.50", extra="📂 Category: Bank\n📝 Comments: bonus")
    assert upload(signed_in, text).json()["new"] == 2
    assert balance(signed_in, card["id"]) == "119.20"
    income = next(item for item in signed_in.get(TRANSACTIONS).json() if item["type"] == "INCOME")
    assert (income["category"], income["comments"]) == ("Bank", "bonus")


def test_vienna_time_is_stored_as_utc(signed_in, db):
    from app.models.transaction import Transaction

    make_card(signed_in, label="Revolut")
    upload(signed_in, block(when="01.07.26, 12:00"))
    assert db.query(Transaction).one().occurred_at.hour == 10


def test_reimport_skips_duplicates(signed_in):
    card = make_card(signed_in, label="Revolut")
    upload(signed_in, BLOCK)
    report = upload(signed_in, BLOCK).json()
    assert (report["new"], report["duplicate"]) == (0, 1)
    assert balance(signed_in, card["id"]) == "98.70"


def test_manual_transaction_counts_as_duplicate(signed_in):
    card = make_card(signed_in, label="Revolut")
    add_transaction(signed_in, card["id"], occurred_at="2026-03-01T12:30:45", amount="1.30")
    assert upload(signed_in, BLOCK, PREVIEW).json()["duplicate"] == 1


def test_identical_entries_in_one_file_are_both_imported(signed_in):
    make_card(signed_in, label="Revolut")
    assert upload(signed_in, BLOCK + "\n" + BLOCK).json()["new"] == 2


def test_category_aliases_and_emoji_stripping(signed_in):
    make_card(signed_in, label="Revolut")
    upload(signed_in, block(extra="🚕 Category: Taxi"))
    assert signed_in.get(TRANSACTIONS).json()[0]["category"] == "Transport"


def test_card_matched_by_unique_last_digits(signed_in):
    first = make_card(signed_in, label="A", number="4111111111111111")
    make_card(signed_in, label="B", number="5500000000002222")
    upload(signed_in, block(card="2222"))
    assert signed_in.get(TRANSACTIONS).json()[0]["card_label"] == "B"
    assert balance(signed_in, first["id"]) == "100.00"


def test_ambiguous_last_digits_are_invalid(signed_in):
    make_card(signed_in, label="A", number="4111111111111111")
    make_card(signed_in, label="B", number="5500000000001111")
    assert upload(signed_in, block(card="1111"), PREVIEW).json()["invalid"] == 1


def test_unknown_card_fails_listing_active_cards(signed_in):
    make_card(signed_in, label="Revolut")
    response = upload(signed_in, block(card="Nowhere"), PREVIEW).json()
    assert response["issues"][0]["line"] == 1
    assert response["issues"][0]["code"] == "unknown_card"
    assert "Revolut" in response["issues"][0]["detail"]


@pytest.mark.parametrize(
    "text, line",
    [
        (block(amount="0"), 3),
        (block(amount="abc"), 3),
        (block(amount="1.234"), 3),
        (block(when="32.01.26, 10:00"), 2),
        (block(label="Income"), 3),
        (block(extra="📂 Category: Nonsense"), 5),
        (block(extra="📂 Category: Bank"), 5),
        (block(extra="mystery line"), 5),
        ("🔴 Expenses\n💰 Expense: 5\n💳 Card: Revolut\n", 1),
    ],
)
def test_invalid_entries_report_line_numbers(signed_in, text, line):
    make_card(signed_in, label="Revolut")
    report = upload(signed_in, text, PREVIEW).json()
    assert (report["new"], report["invalid"], report["issues"][0]["line"]) == (0, 1, line)


def test_confirm_is_atomic_when_any_entry_is_invalid(signed_in):
    card = make_card(signed_in, label="Revolut")
    assert upload(signed_in, BLOCK + "\n" + block(amount="0")).status_code == 400
    assert signed_in.get(TRANSACTIONS).json() == []
    assert balance(signed_in, card["id"]) == "100.00"


@pytest.mark.parametrize("data", [b"\xff\xfe\x00bad", b"just some text", b"", "🔴 Expenses\x00\n".encode()])
def test_content_validation_rejects_non_notepad(signed_in, data):
    assert upload(signed_in, data, PREVIEW).status_code == 400


def test_size_limit_enforced(signed_in):
    assert upload(signed_in, b"x" * (2 * 1024 * 1024 + 1), PREVIEW).status_code == 413


def test_import_cannot_match_other_users_cards(db, settings):
    from decimal import Decimal

    from app.core.crypto import Cipher
    from app.models.user import User
    from app.schemas.card import CardCreate
    from app.services.card import CardService
    from app.services.importer import ImportService

    users = [User(email=f"user{index}@example.com", password_hash="x") for index in range(2)]
    db.add_all(users)
    db.commit()
    cipher = Cipher(settings.fernet_key_list)
    CardService(db, cipher, users[0].id).create(CardCreate(label="Revolut", amount=Decimal("1")))
    assert ImportService(db, cipher, users[1].id).preview(BLOCK.encode()).invalid == 1
    assert ImportService(db, cipher, users[0].id).preview(BLOCK.encode()).new == 1


def export_rows(client, file_format, **params):
    response = client.get(EXPORT, params={"format": file_format, **params})
    assert response.status_code == 200
    return response


@pytest.fixture
def exported(signed_in):
    card = make_card(signed_in, label="=Card")
    add_transaction(signed_in, card["id"], comments="=HYPERLINK(1)", category="Transport")
    add_transaction(signed_in, card["id"], type="INCOME", amount="10", comments="+1 note")
    return signed_in


def test_csv_export_escapes_formulas(exported):
    response = export_rows(exported, "csv")
    rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert rows[0][0] == "Date"
    cells = {cell for row in rows[1:] for cell in row}
    assert {"'=Card", "'=HYPERLINK(1)", "'+1 note"} <= cells
    assert not any(cell.startswith(("=", "+", "-", "@")) for cell in cells)


def test_xlsx_export_escapes_formulas_and_keeps_numbers(exported):
    sheet = load_workbook(io.BytesIO(export_rows(exported, "xlsx").content)).active
    values = [[cell.value for cell in row] for row in sheet.iter_rows(min_row=2)]
    assert all(row[5] == "'=Card" and row[0][:2] == "20" for row in values)
    assert sorted(float(row[3]) for row in values) == [10.0, 25.5]
    assert all(cell.data_type != "f" for row in sheet.iter_rows() for cell in row)


def test_pdf_export_and_filters(exported):
    pdf = export_rows(exported, "pdf")
    assert pdf.headers["content-type"] == "application/pdf" and pdf.content.startswith(b"%PDF")
    income_only = export_rows(exported, "csv", type="INCOME").content.decode("utf-8-sig").strip().splitlines()
    assert len(income_only) == 2


def test_export_rejects_unknown_format(exported):
    assert exported.get(EXPORT, params={"format": "docx"}).status_code == 422
    assert exported.get(EXPORT).status_code == 422


def test_export_and_import_are_audited(exported):
    export_rows(exported, "csv")
    upload(exported, block(card="=Card"))
    events = [entry["event"] for entry in exported.get("/api/account/audit").json()]
    assert {"export", "import"} <= set(events)
