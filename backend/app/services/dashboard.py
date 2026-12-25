from collections import Counter
from collections.abc import Callable
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.crypto import Cipher
from app.core.money import from_minor
from app.core.timeutil import vienna_bounds, vienna_today
from app.models.transaction import TransactionType
from app.models.user import User
from app.repositories.aggregate import AggregateRepository, vienna_hour
from app.repositories.card import CardRepository
from app.repositories.goal import GoalRepository
from app.repositories.recurring import RecurringRepository
from app.schemas.dashboard import CategoryPoint, ComparisonOut, DashboardOut, DayPoint, MonthPoint, SummaryOut
from app.schemas.period import CurrencyRange
from app.schemas.tag import TagFilter
from app.services.anomalies import AnomalyService
from app.services.budget import BudgetService
from app.services.currency import CurrencyService
from app.services.debt_totals import DebtTotalsService
from app.services.insights import DASHBOARD_LIMIT, InsightsService
from app.services.totals import Convert, change_percent, converted_total

MONTHS_BACK = 5
DAYS_PER_WEEK = 7
MONTH_FORMAT = "%Y-%m"


def _months_back(day: date, months: int) -> date:
    index = day.year * 12 + day.month - 1 - months
    return date(index // 12, index % 12 + 1, 1)


def _day_key(moment: datetime) -> date:
    return moment.date()


def _month_key(moment: datetime) -> str:
    return moment.strftime(MONTH_FORMAT)


class DashboardService:
    def __init__(self, session: Session, cipher: Cipher, user: User, currency: CurrencyService):
        self.aggregates = AggregateRepository(session, user.id)
        self.cards = CardRepository(session, user.id)
        self.goals = GoalRepository(session, user.id)
        self.recurring = RecurringRepository(session, user.id)
        self.budgets = BudgetService(session, user, currency)
        self.debts = DebtTotalsService(session, user, currency)
        self.insights = InsightsService(session, user, currency)
        self.anomalies = AnomalyService(session, cipher, user.id)
        self.preferred = user.preferred_currency
        self.currency = currency

    def build(self, query: CurrencyRange) -> DashboardOut:
        target = query.currency.value if query.currency else self.preferred
        convert = self.currency.converter(target)
        today = vienna_today()
        entries = self.aggregates.totals(*vienna_bounds(query.date_from, query.date_to), query)
        income = converted_total(entries, TransactionType.INCOME, convert)
        expenses = converted_total(entries, TransactionType.EXPENSE, convert)
        daily_span = self._daily_span(query, today)
        monthly_span = daily_span if query.date_from or query.date_to else (_months_back(today, MONTHS_BACK), today)
        week_start = today - timedelta(days=today.weekday())
        debts = self.debts.build(target)
        return DashboardOut(
            currency=target,
            summary=SummaryOut(income=from_minor(income), expenses=from_minor(expenses), net=from_minor(income - expenses)),
            total_balance=from_minor(sum(convert(minor, code) for code, minor in self.cards.balance_totals())),
            future_spendings=from_minor(sum(convert(remaining, code) for code, _, _, remaining in self.goals.open_totals())),
            repetitive_spendings=from_minor(sum(convert(minor, code) for code, minor in self.recurring.active_totals())),
            debts_owed_to_me=debts.owed_to_me,
            debts_i_owe=debts.i_owe,
            month_over_month=self._compare(today.replace(day=1), _months_back(today, 1), today, convert, query),
            week_over_week=self._compare(week_start, week_start - timedelta(days=DAYS_PER_WEEK), today, convert, query),
            daily=[DayPoint(date=key, income=from_minor(i), expense=from_minor(e)) for key, (i, e) in self._series(*daily_span, _day_key, convert, query)],
            monthly=[MonthPoint(month=key, income=from_minor(i), expense=from_minor(e)) for key, (i, e) in self._series(*monthly_span, _month_key, convert, query)],
            categories=self._categories(query, convert),
            budgets=self.budgets.summary(),
            insights=self.insights.build(None).items[:DASHBOARD_LIMIT],
            flagged_count=self.anomalies.flagged_count(),
        )

    @staticmethod
    def _daily_span(query: CurrencyRange, today: date) -> tuple[date, date]:
        first = query.date_from or (query.date_to or today).replace(day=1)
        return first, query.date_to or today

    def _compare(self, current_start: date, previous_start: date, today: date, convert: Convert, tags: TagFilter) -> ComparisonOut:
        current = self._expenses_between(current_start, today, convert, tags)
        previous_end = min(previous_start + (today - current_start), current_start - timedelta(days=1))
        previous = self._expenses_between(previous_start, previous_end, convert, tags)
        return ComparisonOut(current=from_minor(current), previous=from_minor(previous), change_percent=change_percent(current, previous))

    def _expenses_between(self, first: date, last: date, convert: Convert, tags: TagFilter) -> int:
        return converted_total(self.aggregates.totals(*vienna_bounds(first, last), tags), TransactionType.EXPENSE, convert)

    def _series(self, first: date, last: date, key: Callable[[datetime], object], convert: Convert, tags: TagFilter) -> list[tuple[object, tuple[int, int]]]:
        buckets: dict[object, Counter] = {}
        for bucket, currency, kind, minor in self.aggregates.by_hour(*vienna_bounds(first, last), tags):
            buckets.setdefault(key(vienna_hour(bucket)), Counter())[(currency, kind)] += minor
        series = []
        for point, counter in buckets.items():
            entries = [(currency, kind, minor) for (currency, kind), minor in counter.items()]
            series.append((point, (converted_total(entries, TransactionType.INCOME, convert), converted_total(entries, TransactionType.EXPENSE, convert))))
        return sorted(series, key=lambda item: item[0])

    def _categories(self, query: CurrencyRange, convert: Convert) -> list[CategoryPoint]:
        totals: Counter = Counter()
        for currency, kind, category, minor in self.aggregates.by_category(*vienna_bounds(query.date_from, query.date_to), query):
            totals[(kind, category)] += convert(minor, currency)
        ordered = sorted(totals.items(), key=lambda item: (item[0][0], -item[1], item[0][1]))
        return [CategoryPoint(category=category, type=kind, amount=from_minor(minor)) for (kind, category), minor in ordered]
