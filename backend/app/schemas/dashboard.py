from datetime import date
from decimal import Decimal

from app.models.transaction import TransactionType
from app.schemas.base import ORMModel
from app.schemas.budget import BudgetSummaryOut
from app.schemas.card import CardCurrency
from app.schemas.insight import InsightOut


class SummaryOut(ORMModel):
    income: Decimal
    expenses: Decimal
    net: Decimal


class ComparisonOut(ORMModel):
    current: Decimal
    previous: Decimal
    change_percent: Decimal | None


class DayPoint(ORMModel):
    date: date
    income: Decimal
    expense: Decimal


class MonthPoint(ORMModel):
    month: str
    income: Decimal
    expense: Decimal


class CategoryPoint(ORMModel):
    category: str
    type: TransactionType
    amount: Decimal


class DashboardOut(ORMModel):
    currency: CardCurrency
    summary: SummaryOut
    total_balance: Decimal
    future_spendings: Decimal
    repetitive_spendings: Decimal
    debts_owed_to_me: Decimal
    debts_i_owe: Decimal
    month_over_month: ComparisonOut
    week_over_week: ComparisonOut
    daily: list[DayPoint]
    monthly: list[MonthPoint]
    categories: list[CategoryPoint]
    budgets: BudgetSummaryOut
    insights: list[InsightOut]
    flagged_count: int
