import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from app.core.errors import BadRequestError
from app.core.timeutil import to_utc
from app.models.transaction import TransactionType
from pydantic import TypeAdapter, ValidationError

from app.schemas.tag import TAG_SEPARATOR, TagNames
from app.schemas.transaction import MAX_COMMENT_LENGTH
from app.services.category import default_for

HEADERS = {
    "🔴 expenses": TransactionType.EXPENSE,
    "🔴 expense": TransactionType.EXPENSE,
    "🟢 income": TransactionType.INCOME,
}
AMOUNT_KEYS = {"expense": TransactionType.EXPENSE, "income": TransactionType.INCOME}
CARD_KEY = "card"
TAGS_KEY = "tags"
CATEGORY_KEY = "category"
COMMENT_KEYS = ("comment", "comments")
DATE_PATTERN = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{2}),\s*(\d{1,2}):(\d{2})")
AMOUNT_PATTERN = re.compile(r"\d{1,12}(?:[.,]\d{1,2})?")
ALLOWED_CONTROLS = ("\n", "\r", "\t")
STRIPPED_CATEGORIES = ("So", "Sk", "Cf", "Cs", "Co")
VARIATION_SELECTOR = "️"
CENTURY = 2000
_TAG_NAMES = TypeAdapter(TagNames)
ALIASES = {
    "taxi": "Transport",
    "uber": "Transport",
    "bolt": "Transport",
    "bus": "Transport",
    "metro": "Transport",
    "train": "Transport",
    "fuel": "Transport",
    "food": "Groceries",
    "supermarket": "Groceries",
    "market": "Groceries",
    "restaurant": "Cafe/Restaurants",
    "restaurants": "Cafe/Restaurants",
    "cafe": "Cafe/Restaurants",
    "coffee": "Cafe/Restaurants",
    "cinema": "Entertainment",
    "games": "Entertainment",
    "clothes": "Shopping",
    "shop": "Shopping",
    "rent": "Rent Insurance",
    "insurance": "Rent Insurance",
    "wifi": "Internet",
    "wage": "Salary",
    "gift": "Family",
}


@dataclass(frozen=True)
class ParsedEntry:
    line: int
    type: TransactionType
    occurred_at: datetime
    amount: Decimal
    category: str
    comments: str | None
    card_ref: str
    tags: tuple[str, ...]


@dataclass(frozen=True)
class ParseIssue:
    line: int
    code: str
    detail: str | None = None


@dataclass(frozen=True)
class ParseResult:
    entries: list[ParsedEntry]
    issues: list[ParseIssue]


class LineError(Exception):
    def __init__(self, line: int, code: str):
        super().__init__(code)
        self.line = line
        self.code = code


def strip_symbols(text: str) -> str:
    kept = (char for char in text if unicodedata.category(char) not in STRIPPED_CATEGORIES and char != VARIATION_SELECTOR)
    return "".join(kept).strip()


def decode_notepad(data: bytes) -> str:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise BadRequestError() from exc
    if any(unicodedata.category(char) == "Cc" and char not in ALLOWED_CONTROLS for char in text):
        raise BadRequestError()
    if not any(_header_type(line) for line in text.splitlines()):
        raise BadRequestError()
    return text


def _header_type(line: str) -> TransactionType | None:
    return HEADERS.get(" ".join(line.split()).casefold())


def _split_blocks(text: str) -> tuple[list[tuple[int, TransactionType, list[tuple[int, str]]]], list[ParseIssue]]:
    blocks, issues = [], []
    for number, line in enumerate(text.splitlines(), start=1):
        header = _header_type(line)
        if header:
            blocks.append((number, header, []))
        elif line.strip() and blocks:
            blocks[-1][2].append((number, line))
        elif line.strip():
            issues.append(ParseIssue(number, "text_outside_block"))
    return blocks, issues


def _parse_date(line: int, text: str) -> datetime:
    match = DATE_PATTERN.fullmatch(text)
    if match is None:
        raise LineError(line, "invalid_date")
    day, month, year, hour, minute = (int(part) for part in match.groups())
    try:
        return to_utc(datetime(CENTURY + year, month, day, hour, minute))
    except ValueError as exc:
        raise LineError(line, "invalid_date") from exc


def _parse_amount(line: int, value: str) -> Decimal:
    if AMOUNT_PATTERN.fullmatch(value) is None:
        raise LineError(line, "invalid_amount")
    amount = Decimal(value.replace(",", "."))
    if amount <= 0:
        raise LineError(line, "invalid_amount")
    return amount


def _parse_category(line: int, allowed: list[str], value: str) -> str:
    wanted = strip_symbols(value).casefold()
    exact = next((name for name in allowed if name.casefold() == wanted), None)
    category = exact or ALIASES.get(wanted)
    if category not in allowed:
        raise LineError(line, "unknown_category")
    return category


def _parse_comments(line: int, value: str) -> str | None:
    if len(value) > MAX_COMMENT_LENGTH:
        raise LineError(line, "comment_too_long")
    return value or None


def _parse_tags(line: int, value: str) -> tuple[str, ...]:
    try:
        return tuple(_TAG_NAMES.validate_python([part.strip() for part in value.split(TAG_SEPARATOR) if part.strip()]))
    except ValidationError as exc:
        raise LineError(line, "invalid_tags") from exc


def _collect_fields(transaction_type: TransactionType, lines: list[tuple[int, str]]) -> dict[str, tuple[int, str]]:
    fields: dict[str, tuple[int, str]] = {}
    for number, text in lines:
        name, value = _field(number, transaction_type, strip_symbols(text), text)
        if name in fields:
            raise LineError(number, "duplicate_field")
        fields[name] = (number, value)
    return fields


def _field(number: int, transaction_type: TransactionType, cleaned: str, original: str) -> tuple[str, str]:
    if DATE_PATTERN.fullmatch(cleaned):
        return "date", cleaned
    key, separator, _ = cleaned.partition(":")
    value = original.partition(":")[2].strip()
    key = key.strip().casefold()
    if not separator:
        raise LineError(number, "unknown_line")
    if key in AMOUNT_KEYS:
        if AMOUNT_KEYS[key] != transaction_type:
            raise LineError(number, "amount_type_mismatch")
        return "amount", value
    if key in (CARD_KEY, CATEGORY_KEY, TAGS_KEY):
        return key, value
    if key in COMMENT_KEYS:
        return "comments", value
    raise LineError(number, "unknown_line")


def _parse_block(header_line: int, transaction_type: TransactionType, lines: list[tuple[int, str]], allowed: list[str]) -> ParsedEntry:
    fields = _collect_fields(transaction_type, lines)
    for required in ("date", "amount", CARD_KEY):
        if required not in fields:
            raise LineError(header_line, f"Missing {required}")
    card_line, card = fields[CARD_KEY]
    if not card:
        raise LineError(card_line, "missing_card")
    category = default_for(transaction_type, allowed)
    if CATEGORY_KEY in fields:
        category_line, category_value = fields[CATEGORY_KEY]
        category = _parse_category(category_line, allowed, category_value)
    comments = _parse_comments(*fields["comments"]) if "comments" in fields else None
    tags = _parse_tags(*fields[TAGS_KEY]) if TAGS_KEY in fields else ()
    return ParsedEntry(
        line=header_line,
        type=transaction_type,
        occurred_at=_parse_date(*fields["date"]),
        amount=_parse_amount(*fields["amount"]),
        category=category,
        comments=comments,
        card_ref=card,
        tags=tags,
    )


def parse_notepad(text: str, categories: dict[TransactionType, list[str]]) -> ParseResult:
    blocks, issues = _split_blocks(text)
    entries = []
    for header_line, transaction_type, lines in blocks:
        try:
            entries.append(_parse_block(header_line, transaction_type, lines, categories[transaction_type]))
        except LineError as error:
            issues.append(ParseIssue(error.line, error.code))
    return ParseResult(entries, sorted(issues, key=lambda issue: issue.line))
