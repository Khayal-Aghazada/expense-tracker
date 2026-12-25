from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, InvalidOperation

MINOR_PER_MAJOR = 100
EXPONENT = Decimal("0.01")
MIN_RATE = Decimal("0.001")
MAX_RATE = Decimal("1000")


def to_minor(amount: str | int | Decimal) -> int:
    try:
        value = Decimal(str(amount) if not isinstance(amount, Decimal) else amount)
    except InvalidOperation as exc:
        raise ValueError("Invalid amount") from exc
    if not value.is_finite():
        raise ValueError("Invalid amount")
    return int((value * MINOR_PER_MAJOR).to_integral_value(rounding=ROUND_HALF_UP))


def from_minor(minor: int) -> Decimal:
    return (Decimal(minor) / MINOR_PER_MAJOR).quantize(EXPONENT)


def format_minor(minor: int) -> str:
    return f"{from_minor(minor):.2f}"


def convert_minor(minor: int, rate: Decimal) -> int:
    return to_minor(from_minor(minor) * rate)


def convert_between(minor: int, from_rate: Decimal, to_rate: Decimal) -> int:
    converted = (from_minor(minor) * (from_rate / to_rate)).quantize(EXPONENT, rounding=ROUND_HALF_EVEN)
    return to_minor(converted)
