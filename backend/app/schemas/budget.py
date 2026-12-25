from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from pydantic import Field, StringConstraints

from app.models.budget import BudgetPeriod
from app.schemas.base import ORMModel, StrictModel
from app.schemas.card import CardCurrency

MAX_CATEGORY_LENGTH = 64

CategoryName = Annotated[str, StringConstraints(min_length=1, max_length=MAX_CATEGORY_LENGTH)]
LimitAmount = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=2)]


class BudgetState(StrEnum):
    OK = "ok"
    WARNING = "warning"
    EXCEEDED = "exceeded"


class BudgetCreate(StrictModel):
    category: CategoryName
    period: BudgetPeriod = BudgetPeriod.MONTHLY
    limit_amount: LimitAmount
    currency: CardCurrency | None = None


class BudgetUpdate(StrictModel):
    period: BudgetPeriod | None = None
    limit_amount: LimitAmount
    currency: CardCurrency | None = None


class BudgetOut(ORMModel):
    id: int
    category: str
    period: BudgetPeriod
    limit_amount: Decimal
    currency: str


class BudgetStatusItem(BudgetOut):
    spent: Decimal
    remaining: Decimal
    percent: int
    state: BudgetState
    period_start: date
    period_end: date
    days_left: int


class BudgetStatusOut(ORMModel):
    items: list[BudgetStatusItem]


class BudgetSummaryOut(ORMModel):
    warning: int
    exceeded: int
