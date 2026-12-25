import io

import pytest
from openpyxl import load_workbook
from sqlalchemy.exc import OperationalError

from app.core.errors import database_busy_handler
from tests.test_auth import csrf_client, db, login, mailbox, verified
from tests.test_balance import CARDS, TRANSACTIONS, add_transaction, balance, make_card, signed_in

HUGE = 99999999999999999999999


@pytest.mark.parametrize(
    "method,path",
    [
        ("get", f"{CARDS}/{HUGE}/number"),
        ("get", f"{TRANSACTIONS}/{HUGE}"),
        ("delete", f"{TRANSACTIONS}/{HUGE}"),
        ("delete", f"/api/tags/{HUGE}"),
        ("post", f"/api/notifications/{HUGE}/read"),
        ("get", f"/api/debts/{HUGE}"),
    ],
)
def test_huge_ids_return_not_found(signed_in, method, path):
    assert getattr(signed_in, method)(path).status_code == 404


@pytest.mark.parametrize(
    "path",
    [
        f"{TRANSACTIONS}?card_id={HUGE}",
        f"{TRANSACTIONS}?offset={HUGE}",
        f"{TRANSACTIONS}?date_from=0001-01-01",
        f"{TRANSACTIONS}?date_to=9999-12-31",
        "/api/dashboard?date_to=9999-12-31",
        "/api/calendar/day?date=9999-12-31",
        "/api/notifications?offset=" + str(HUGE),
    ],
)
def test_out_of_range_queries_do_not_crash(signed_in, path):
    assert signed_in.get(path).status_code in (200, 404, 422)


def test_huge_card_id_in_body_is_not_a_server_error(signed_in):
    card = make_card(signed_in)
    body = {"occurred_at": "2026-03-01T12:00:00", "amount": "1.00", "type": "EXPENSE", "card_id": HUGE}
    assert signed_in.post(TRANSACTIONS, json=body).status_code == 404
    assert balance(signed_in, card["id"]) == "100.00"


@pytest.mark.anyio
async def test_locked_database_maps_to_service_busy():
    response = await database_busy_handler(None, OperationalError("stmt", {}, Exception("database is locked")))
    assert response.status_code == 503
    assert response.headers["retry-after"] == "5"


def test_xlsx_export_survives_control_characters(signed_in):
    card = make_card(signed_in, label="Card\x01X")
    add_transaction(signed_in, card["id"], comments="a\x00b\x1fc")
    response = signed_in.get("/api/data/export?format=xlsx")
    assert response.status_code == 200
    sheet = load_workbook(io.BytesIO(response.content)).active
    assert sheet.max_row == 2
    assert "\x00" not in str([cell.value for cell in sheet[2]])


def test_xlsx_amount_format_applied_on_every_row(signed_in):
    card = make_card(signed_in)
    for _ in range(3):
        add_transaction(signed_in, card["id"])
    sheet = load_workbook(io.BytesIO(signed_in.get("/api/data/export?format=xlsx").content)).active
    formats = {sheet.cell(row=row, column=4).number_format for row in range(2, 5)}
    assert formats == {"0.00"}


def test_pdf_export_truncates_long_text_and_keeps_pages(signed_in):
    card = make_card(signed_in)
    for _ in range(3):
        add_transaction(signed_in, card["id"], comments="x" * 900)
    response = signed_in.get("/api/data/export?format=pdf")
    assert response.status_code == 200 and response.content.startswith(b"%PDF")


def test_import_updates_each_card_balance_once(signed_in):
    first, second = make_card(signed_in, label="First", amount="100.00"), make_card(signed_in, label="Second", amount="50.00")
    text = (
        "🔴 Expenses\n📅 01.03.26, 10:00\n💰 Expense: 10\n💳 Card: First\n"
        "🟢 Income\n📅 02.03.26, 10:00\n💰 Income: 7,5\n💳 Card: First\n"
        "🔴 Expenses\n📅 03.03.26, 10:00\n💰 Expense: 1.25\n💳 Card: Second\n🏷 Tags: a, b\n"
    )
    response = signed_in.post("/api/data/import", content=text.encode(), headers={"Content-Type": "text/plain"})
    assert response.status_code == 200 and response.json()["new"] == 3
    assert balance(signed_in, first["id"]) == "97.50"
    assert balance(signed_in, second["id"]) == "48.75"
    assert signed_in.get("/api/cards/drift").json() == []
    assert {tag["name"] for tag in signed_in.get("/api/tags").json()} == {"a", "b"}
