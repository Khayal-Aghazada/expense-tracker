from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import Field, StringConstraints, model_validator

from app.models.debt import DebtDirection, DebtStatus
from app.schemas.base import ORMModel, StrictModel
from app.schemas.card import CardCurrency
from app.schemas.transaction import Comments, TransactionAmount

MAX_PERSON_LENGTH = 60

Person = Annotated[str, StringConstraints(min_length=1, max_length=MAX_PERSON_LENGTH)]


class DebtWrite(StrictModel):
    person: Person
    direction: DebtDirection
    amount: TransactionAmount
    currency: CardCurrency
    started_on: date
    due_on: date | None = None
    note: Comments | None = None

    @model_validator(mode="after")
    def _due_after_start(self):
        if self.due_on is not None and self.due_on < self.started_on:
            raise ValueError("Due date before start")
        return self


class DebtUpdate(DebtWrite):
    version: int = Field(ge=1)


class DebtFilter(StrictModel):
    direction: DebtDirection | None = None
    status: DebtStatus | None = None
    person: Annotated[str, StringConstraints(max_length=MAX_PERSON_LENGTH)] | None = None


class RepaymentCreate(StrictModel):
    amount: TransactionAmount
    repaid_on: date
    comment: Comments | None = None
    record_transaction: bool = False
    card_id: int | None = None

    @model_validator(mode="after")
    def _card_when_recording(self):
        if self.record_transaction and self.card_id is None:
            raise ValueError("Card required")
        return self


class RepaymentOut(ORMModel):
    id: int
    amount: Decimal
    repaid_on: date
    comment: str | None
    transaction_id: int | None
    created_at: datetime


class DebtOut(ORMModel):
    id: int
    person: str
    direction: DebtDirection
    amount: Decimal
    paid: Decimal
    remaining: Decimal
    currency: CardCurrency
    started_on: date
    due_on: date | None
    note: str | None
    status: DebtStatus
    overdue: bool
    version: int
    created_at: datetime
    updated_at: datetime
    repayments: list[RepaymentOut]


class PersonTotalOut(ORMModel):
    person: str
    owed_to_me: Decimal
    i_owe: Decimal


class DebtSummaryOut(ORMModel):
    currency: CardCurrency
    owed_to_me: Decimal
    i_owe: Decimal
    people: list[PersonTotalOut]
