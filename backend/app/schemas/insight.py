from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from pydantic import BeforeValidator

from app.schemas.base import ORMModel, StrictModel
from app.schemas.card import CardCurrency

MONTH_FORMAT = "%Y-%m"


class InsightSeverity(StrEnum):
    INFO = "info"
    GOOD = "good"
    WARNING = "warning"


def parse_month(value: object) -> date | None:
    if value is None or isinstance(value, date):
        return value
    return datetime.strptime(str(value), MONTH_FORMAT).date()


class InsightsQuery(StrictModel):
    month: Annotated[date | None, BeforeValidator(parse_month)] = None


class InsightOut(ORMModel):
    code: str
    severity: InsightSeverity
    params: dict[str, Decimal | int | str]


class InsightsOut(ORMModel):
    month: str
    currency: CardCurrency
    items: list[InsightOut]
