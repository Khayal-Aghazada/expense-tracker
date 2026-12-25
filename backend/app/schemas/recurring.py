from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import Field, StringConstraints

from app.models.recurring import Frequency
from app.schemas.base import ORMModel, StrictModel
from app.schemas.card import CardCurrency
from app.schemas.transaction import Comments, TransactionAmount, TransactionOut

MAX_TITLE_LENGTH = 200
MAX_NOTE_LENGTH = 1000
DEFAULT_CATEGORY = "Other"

Title = Annotated[str, StringConstraints(min_length=1, max_length=MAX_TITLE_LENGTH)]
Note = Annotated[str, StringConstraints(max_length=MAX_NOTE_LENGTH)]
BillAmount = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=2)]


class RecurringWrite(StrictModel):
    title: Title
    amount: BillAmount
    currency: CardCurrency
    frequency: Frequency
    category: str = DEFAULT_CATEGORY
    next_occurrence: date
    active: bool = True
    note: Note | None = None


class RecurringOut(ORMModel):
    id: int
    title: str
    amount: Decimal
    currency: CardCurrency
    frequency: Frequency
    category: str
    next_occurrence: date
    active: bool
    paid: bool
    note: str | None


class RecurringPay(StrictModel):
    card_id: int
    amount: TransactionAmount | None = None
    occurred_at: datetime | None = None
    comments: Comments | None = None
    category: str | None = None


class RecurringPaidOut(ORMModel):
    bill: RecurringOut
    transaction: TransactionOut


class RemindersSentOut(ORMModel):
    sent: int
