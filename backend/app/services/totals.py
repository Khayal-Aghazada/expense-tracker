from collections.abc import Callable, Iterable
from decimal import Decimal

from app.models.transaction import TransactionType

PERCENT = Decimal(100)
PERCENT_PRECISION = Decimal("0.1")

Convert = Callable[[int, str], int]
Entry = tuple[str, str, int]


def converted_total(entries: Iterable[Entry], kind: TransactionType, convert: Convert) -> int:
    return sum(convert(minor, currency) for currency, entry_kind, minor in entries if entry_kind == kind.value)


def change_percent(current: int, previous: int) -> Decimal | None:
    if previous == 0:
        return None
    return ((Decimal(current) - previous) / previous * PERCENT).quantize(PERCENT_PRECISION)


def share_percent(part: int, whole: int) -> Decimal:
    return (Decimal(part) / whole * PERCENT).quantize(PERCENT_PRECISION)
