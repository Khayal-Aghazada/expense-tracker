from calendar import monthrange
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.core.timeutil import to_vienna, vienna_bounds, vienna_today
from app.models.transaction import TransactionType
from app.models.user import User
from app.repositories.aggregate import AggregateRepository, vienna_hour
from app.schemas.card import CardCurrency
from app.schemas.insight import MONTH_FORMAT, InsightsOut
from app.services.currency import CurrencyService
from app.services.insight_rules import Biggest, Snapshot, Stats, rank
from app.services.totals import Convert, converted_total

DASHBOARD_LIMIT = 3


def _first_of(day: date) -> date:
    return day.replace(day=1)


def _days_in(first: date) -> int:
    return monthrange(first.year, first.month)[1]


class InsightsService:
    def __init__(self, session: Session, user: User, currency: CurrencyService):
        self.aggregates = AggregateRepository(session, user.id)
        self.preferred = user.preferred_currency
        self.currency = currency

    def build(self, month: date | None) -> InsightsOut:
        today = vienna_today()
        first = _first_of(month or today)
        convert = self.currency.converter(self.preferred)
        days_in_month = _days_in(first)
        elapsed = today.day if first == _first_of(today) else days_in_month
        previous_first = _first_of(first - timedelta(days=1))
        span = min(elapsed, _days_in(previous_first))
        current = (first, first + timedelta(days=elapsed - 1))
        previous = (previous_first, previous_first + timedelta(days=span - 1))
        snapshot = Snapshot(
            days_elapsed=elapsed,
            days_in_month=days_in_month,
            current=self._expense_stats(current, convert),
            previous=self._expense_stats(previous, convert),
            income=converted_total(self.aggregates.totals(*vienna_bounds(*current)), TransactionType.INCOME, convert),
            biggest=self._biggest(current, convert),
            spend_by_day=self._spend_by_day(current, convert),
        )
        return InsightsOut(month=first.strftime(MONTH_FORMAT), currency=self.preferred, items=rank(snapshot))

    def _expense_stats(self, period: tuple[date, date], convert: Convert) -> Stats:
        stats: Stats = {}
        for currency, category, minor, count in self.aggregates.expense_stats(*vienna_bounds(*period)):
            total, seen = stats.get(category, (0, 0))
            stats[category] = (total + convert(minor, currency), seen + count)
        return stats

    def _biggest(self, period: tuple[date, date], convert: Convert) -> Biggest | None:
        found = []
        for code in CardCurrency:
            for transaction, _ in self.aggregates.top(TransactionType.EXPENSE.value, code.value, *vienna_bounds(*period), 1):
                found.append((convert(transaction.amount, code.value), transaction.id, transaction))
        if not found:
            return None
        minor, _, transaction = max(found, key=lambda item: item[:2])
        return Biggest(transaction.category, minor, to_vienna(transaction.occurred_at).date())

    def _spend_by_day(self, period: tuple[date, date], convert: Convert) -> dict[date, int]:
        days: dict[date, int] = {}
        for bucket, currency, kind, minor in self.aggregates.by_hour(*vienna_bounds(*period)):
            if kind == TransactionType.EXPENSE.value:
                day = vienna_hour(bucket).date()
                days[day] = days.get(day, 0) + convert(minor, currency)
        return days
