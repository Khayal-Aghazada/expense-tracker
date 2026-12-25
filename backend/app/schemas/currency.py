from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import Field

from app.core.money import MAX_RATE, MIN_RATE
from app.schemas.base import ORMModel, StrictModel
from app.schemas.card import Balance, CardCurrency

RateValue = Annotated[Decimal, Field(ge=MIN_RATE, le=MAX_RATE, decimal_places=8)]


class RateUpdate(StrictModel):
    rate: RateValue


class RateOut(ORMModel):
    code: CardCurrency
    rate: Decimal
    is_manual: bool
    fetched_at: datetime | None


class RatesOut(ORMModel):
    rates: list[RateOut]
    stale: bool
    stale_since: datetime | None


class ConvertOut(ORMModel):
    amount: Balance
    currency: CardCurrency
