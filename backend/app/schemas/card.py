from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from pydantic import Field, StringConstraints, model_validator

from app.schemas.base import ORMModel, StrictModel

NON_NULL_FIELDS = frozenset({"label", "amount"})

Label = Annotated[str, StringConstraints(min_length=1, max_length=120)]
CardNumber = Annotated[str, StringConstraints(pattern=r"^\d{4,19}$")]
Balance = Annotated[Decimal, Field(max_digits=14, decimal_places=2)]


class CardCurrency(StrEnum):
    EUR = "EUR"
    AZN = "AZN"
    USD = "USD"


class CardCreate(StrictModel):
    label: Label
    number: CardNumber | None = None
    amount: Balance = Decimal("0")
    currency: CardCurrency = CardCurrency.EUR


class CardUpdate(StrictModel):
    label: Label | None = None
    number: CardNumber | None = None
    amount: Balance | None = None

    @model_validator(mode="after")
    def _reject_null_required(self):
        if any(getattr(self, name) is None for name in self.model_fields_set & NON_NULL_FIELDS):
            raise ValueError("Field cannot be null")
        return self


class CardOrder(StrictModel):
    ids: list[int] = Field(max_length=200)


class CardOut(ORMModel):
    id: int
    label: str
    number_masked: str | None
    amount: Balance
    currency: CardCurrency
    position: int


class CardNumberOut(ORMModel):
    number: str | None


class DriftOut(ORMModel):
    card_id: int
    label: str
    stored: Balance
    expected: Balance
