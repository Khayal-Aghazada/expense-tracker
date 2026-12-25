from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from pydantic import BeforeValidator

from app.models.debt import DebtDirection
from app.models.recurring import Frequency
from app.schemas.base import ORMModel, StrictModel
from app.schemas.card import CardCurrency
from app.schemas.dashboard import SummaryOut
from app.schemas.insight import parse_month
from app.schemas.transaction import TransactionOut


class GoalMark(StrEnum):
    TARGET = "target"
    ENDED = "ended"


class CalendarQuery(StrictModel):
    month: Annotated[date | None, BeforeValidator(parse_month)] = None


class CalendarDayQuery(StrictModel):
    date: date


class CalendarBillOut(ORMModel):
    bill_id: int
    title: str
    amount: Decimal
    currency: CardCurrency
    frequency: Frequency
    category: str
    paid: bool
    payable: bool


class CalendarGoalOut(ORMModel):
    goal_id: int
    title: str
    mark: GoalMark
    needed: Decimal
    have: Decimal
    currency: CardCurrency


class CalendarDebtOut(ORMModel):
    debt_id: int
    person: str
    direction: DebtDirection
    currency: CardCurrency
    remaining: Decimal


class CalendarDayOut(ORMModel):
    date: date
    income: Decimal
    expense: Decimal
    bills: list[CalendarBillOut]
    goals: list[CalendarGoalOut]
    debts: list[CalendarDebtOut]


class CalendarOut(ORMModel):
    month: str
    currency: CardCurrency
    summary: SummaryOut
    days: list[CalendarDayOut]


class CalendarDayDetailOut(CalendarDayOut):
    currency: CardCurrency
    transactions: list[TransactionOut]
