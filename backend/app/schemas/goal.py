from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from pydantic import Field, StringConstraints

from app.schemas.base import ORMModel, StrictModel
from app.schemas.card import CardCurrency

MAX_TITLE_LENGTH = 200
MAX_COMMENT_LENGTH = 1000

Title = Annotated[str, StringConstraints(min_length=1, max_length=MAX_TITLE_LENGTH)]
Comments = Annotated[str, StringConstraints(max_length=MAX_COMMENT_LENGTH)]
NeededAmount = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=2)]
HaveAmount = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]


class GoalStatus(StrEnum):
    OPEN = "open"
    ACHIEVED = "achieved"


class GoalWrite(StrictModel):
    title: Title
    needed: NeededAmount
    have: HaveAmount = Decimal("0")
    currency: CardCurrency | None = None
    target_date: date
    comments: Comments | None = None


class GoalQuery(StrictModel):
    status: GoalStatus | None = None


class GoalOut(ORMModel):
    id: int
    title: str
    needed: Decimal
    have: Decimal
    currency: str
    added_date: date
    target_date: date
    comments: str | None
    end_date: date | None
    achieved: bool


class GoalTotalsOut(ORMModel):
    currency: str
    needed: Decimal
    saved: Decimal
    remaining: Decimal
