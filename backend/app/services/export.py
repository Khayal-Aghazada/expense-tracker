import csv
import io
from dataclasses import dataclass

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from sqlalchemy.orm import Session

from app.schemas.data import ExportFormat
from app.schemas.debt import DebtFilter, DebtOut
from app.schemas.transaction import TransactionFilter, TransactionOut
from app.schemas.transfer import TransferFilter, TransferOut
from app.services.audit import AuditEvent, AuditService
from app.services.debt import DebtService
from app.services.pdf import render_table
from app.services.transaction import TransactionService
from app.services.transfer import TransferService

HEADERS = ("Date", "Type", "Category", "Amount", "Currency", "Card", "Comments", "Tags")
COLUMN_WIDTHS = (3, 2, 3, 2, 1, 3, 5, 3)
DEBT_HEADERS = ("Date", "Type", "Person", "Amount", "Currency", "Direction", "Remaining", "Status", "Due", "Note")
DEBT_COLUMN_WIDTHS = (3, 3, 3, 2, 1, 3, 2, 2, 3, 5)
DEBT_TYPE = "DEBT"
REPAYMENT_TYPE = "REPAYMENT"
TAG_JOINER = ", "
DATE_FORMAT = "%Y-%m-%d %H:%M"
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
AMOUNT_NUMBER_FORMAT = "0.00"
AMOUNT_COLUMN = 4
TRANSFER_TYPE = "TRANSFER"
CSV_ENCODING = "utf-8-sig"
MEDIA_TYPES = {
    ExportFormat.CSV: "text/csv",
    ExportFormat.XLSX: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ExportFormat.PDF: "application/pdf",
}

Row = tuple


@dataclass(frozen=True)
class Table:
    title: str
    headers: tuple[str, ...]
    widths: tuple[int, ...]
    stem: str


TRANSACTIONS = Table("Transactions", HEADERS, COLUMN_WIDTHS, "transactions")
DEBTS = Table("Debts", DEBT_HEADERS, DEBT_COLUMN_WIDTHS, "debts")


@dataclass(frozen=True)
class ExportFile:
    content: bytes
    media_type: str
    filename: str


def safe_cell(value: str) -> str:
    value = ILLEGAL_CHARACTERS_RE.sub("", value)
    return f"'{value}" if value.startswith(FORMULA_PREFIXES) else value


def _row(item: TransactionOut) -> Row:
    return (
        item.occurred_at.strftime(DATE_FORMAT),
        item.type.value,
        safe_cell(item.category),
        item.amount,
        item.currency,
        safe_cell(item.card_label),
        safe_cell(item.comments or ""),
        safe_cell(TAG_JOINER.join(item.tags)),
    )


def _transfer_row(item: TransferOut) -> Row:
    return (
        item.occurred_at.strftime(DATE_FORMAT),
        TRANSFER_TYPE,
        f"{item.amount_in} {item.to_currency.value}",
        item.amount_out,
        item.from_currency.value,
        safe_cell(f"{item.from_card_label} -> {item.to_card_label}"),
        safe_cell(item.comments or ""),
        "",
    )


def _debt_rows(item: DebtOut) -> list[Row]:
    head = (
        item.started_on.isoformat(),
        DEBT_TYPE,
        safe_cell(item.person),
        item.amount,
        item.currency.value,
        item.direction.value,
        item.remaining,
        item.status.value,
        "" if item.due_on is None else item.due_on.isoformat(),
        safe_cell(item.note or ""),
    )
    repayments = [
        (
            repayment.repaid_on.isoformat(),
            REPAYMENT_TYPE,
            safe_cell(item.person),
            repayment.amount,
            item.currency.value,
            item.direction.value,
            "",
            "",
            "",
            safe_cell(repayment.comment or ""),
        )
        for repayment in item.repayments
    ]
    return [head, *repayments]


def _as_text(row: Row) -> tuple[str, ...]:
    return tuple(str(value) for value in row)


def _csv(table: Table, rows: list[Row]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(table.headers)
    writer.writerows(_as_text(row) for row in rows)
    return buffer.getvalue().encode(CSV_ENCODING)


def _xlsx(table: Table, rows: list[Row]) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = table.title
    sheet.append(list(table.headers))
    for index, row in enumerate(rows, start=2):
        sheet.append(list(row))
        sheet.cell(row=index, column=AMOUNT_COLUMN).number_format = AMOUNT_NUMBER_FORMAT
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _pdf(table: Table, rows: list[Row]) -> bytes:
    return render_table(table.title, table.headers, [_as_text(row) for row in rows], table.widths)


WRITERS = {ExportFormat.CSV: _csv, ExportFormat.XLSX: _xlsx, ExportFormat.PDF: _pdf}


class ExportService:
    def __init__(self, session: Session, transactions: TransactionService, transfers: TransferService, debts: DebtService, user_id: int):
        self.session = session
        self.transactions = transactions
        self.transfers = transfers
        self.debts = debts
        self.user_id = user_id
        self.audit = AuditService(session)

    def _transfer_rows(self, query: TransactionFilter) -> list[Row]:
        if query.type or query.category or query.tag_names:
            return []
        filters = TransferFilter(date_from=query.date_from, date_to=query.date_to, card_id=query.card_id, search=query.search)
        return [_transfer_row(item) for item in self.transfers.list_filtered(filters)]

    def _file(self, table: Table, rows: list[Row], file_format: ExportFormat, ip: str | None) -> ExportFile:
        content = WRITERS[file_format](table, rows)
        self.audit.record(AuditEvent.EXPORT, ip, self.user_id)
        self.session.commit()
        return ExportFile(content, MEDIA_TYPES[file_format], f"{table.stem}.{file_format.value}")

    def export(self, query: TransactionFilter, file_format: ExportFormat, ip: str | None) -> ExportFile:
        rows = [_row(item) for item in self.transactions.list_filtered(query)] + self._transfer_rows(query)
        return self._file(TRANSACTIONS, rows, file_format, ip)

    def export_debts(self, file_format: ExportFormat, ip: str | None) -> ExportFile:
        rows = [row for item in self.debts.list_all(DebtFilter()) for row in _debt_rows(item)]
        return self._file(DEBTS, rows, file_format, ip)
