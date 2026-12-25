from calendar import monthrange
from collections import Counter, defaultdict
from collections.abc import Iterator
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.core.money import from_minor
from app.core.timeutil import vienna_bounds, vienna_today
from app.models.goal import Goal
from app.models.recurring import Frequency, RecurringBill
from app.models.transaction import TransactionType
from app.models.user import User
from app.repositories.aggregate import AggregateRepository, vienna_hour
from app.repositories.debt import DebtRepository, OpenDebt
from app.repositories.goal import GoalRepository
from app.repositories.recurring import RecurringRepository
from app.schemas.calendar import CalendarBillOut, CalendarDayDetailOut, CalendarDayOut, CalendarDebtOut, CalendarGoalOut, CalendarOut, GoalMark
from app.schemas.dashboard import SummaryOut
from app.schemas.insight import MONTH_FORMAT
from app.schemas.transaction import TransactionFilter
from app.services.currency import CurrencyService
from app.services.recurring import MONTHS_PER_YEAR, add_months
from app.services.transaction import TransactionService

DAYS_PER_WEEK = 7
INCOME = 0
EXPENSE = 1


def _days(first: date, last: date) -> Iterator[date]:
    for offset in range((last - first).days + 1):
        yield first + timedelta(days=offset)


def _nth(start: date, frequency: str, index: int) -> date:
    if frequency == Frequency.WEEKLY:
        return start + timedelta(days=DAYS_PER_WEEK * index)
    return add_months(start, index * (1 if frequency == Frequency.MONTHLY else MONTHS_PER_YEAR))


def _first_index(start: date, frequency: str, first: date) -> int:
    if frequency == Frequency.WEEKLY:
        return max(0, (first - start).days // DAYS_PER_WEEK)
    step = 1 if frequency == Frequency.MONTHLY else MONTHS_PER_YEAR
    months = (first.year - start.year) * MONTHS_PER_YEAR + first.month - start.month
    return max(0, months // step - 1)


def occurrences(start: date, frequency: str, first: date, last: date) -> list[date]:
    found: list[date] = []
    index = _first_index(start, frequency, first)
    while (moment := _nth(start, frequency, index)) <= last:
        if moment >= first:
            found.append(moment)
        index += 1
    return found


class CalendarService:
    def __init__(self, session: Session, user: User, currency: CurrencyService, transactions: TransactionService):
        self.aggregates = AggregateRepository(session, user.id)
        self.bills = RecurringRepository(session, user.id)
        self.goals = GoalRepository(session, user.id)
        self.debts = DebtRepository(session, user.id)
        self.preferred = user.preferred_currency
        self.currency = currency
        self.transactions = transactions

    def month(self, month: date | None) -> CalendarOut:
        first = (month or vienna_today()).replace(day=1)
        last = first.replace(day=monthrange(first.year, first.month)[1])
        days = self._build(first, last)
        income = sum(day.income for day in days)
        expense = sum(day.expense for day in days)
        return CalendarOut(
            month=first.strftime(MONTH_FORMAT),
            currency=self.preferred,
            summary=SummaryOut(income=income, expenses=expense, net=income - expense),
            days=days,
        )

    def day(self, day: date) -> CalendarDayDetailOut:
        detail = self._build(day, day)[0]
        listed = self.transactions.list_filtered(TransactionFilter(date_from=day, date_to=day, sort_by="occurred_at", sort_dir="asc"))
        return CalendarDayDetailOut(**detail.model_dump(), currency=self.preferred, transactions=listed)

    def _build(self, first: date, last: date) -> list[CalendarDayOut]:
        totals = self._totals(first, last)
        bills = self._bills(first, last)
        goals = self._goals(first, last)
        debts = self._debts(first, last)
        return [
            CalendarDayOut(
                date=day,
                income=from_minor(totals[day][INCOME]),
                expense=from_minor(totals[day][EXPENSE]),
                bills=bills[day],
                goals=goals[day],
                debts=debts[day],
            )
            for day in _days(first, last)
        ]

    def _totals(self, first: date, last: date) -> dict[date, list[int]]:
        grouped: Counter = Counter()
        for bucket, currency, kind, minor in self.aggregates.by_hour(*vienna_bounds(first, last)):
            grouped[(vienna_hour(bucket).date(), currency, kind)] += minor
        convert = self.currency.converter(self.preferred)
        totals: dict[date, list[int]] = defaultdict(lambda: [0, 0])
        for (day, currency, kind), minor in grouped.items():
            totals[day][INCOME if kind == TransactionType.INCOME.value else EXPENSE] += convert(minor, currency)
        return totals

    def _bills(self, first: date, last: date) -> dict[date, list[CalendarBillOut]]:
        found: dict[date, list[CalendarBillOut]] = defaultdict(list)
        for bill in self.bills.active_until(last):
            for moment in occurrences(bill.next_occurrence, bill.frequency, first, last):
                found[moment].append(self._bill(bill, moment))
        return found

    def _goals(self, first: date, last: date) -> dict[date, list[CalendarGoalOut]]:
        found: dict[date, list[CalendarGoalOut]] = defaultdict(list)
        for goal in self.goals.dated_between(first, last):
            for mark, moment in ((GoalMark.TARGET, goal.target_date), (GoalMark.ENDED, goal.end_date)):
                if moment is not None and first <= moment <= last:
                    found[moment].append(self._goal(goal, mark))
        return found

    def _debts(self, first: date, last: date) -> dict[date, list[CalendarDebtOut]]:
        found: dict[date, list[CalendarDebtOut]] = defaultdict(list)
        for debt in self.debts.list_open(first, last):
            found[debt.due_on].append(self._debt(debt))
        return found

    @staticmethod
    def _bill(bill: RecurringBill, moment: date) -> CalendarBillOut:
        current = moment == bill.next_occurrence
        return CalendarBillOut(
            bill_id=bill.id,
            title=bill.title,
            amount=from_minor(bill.amount),
            currency=bill.currency,
            frequency=bill.frequency,
            category=bill.category,
            paid=current and bill.paid,
            payable=current and not bill.paid,
        )

    @staticmethod
    def _goal(goal: Goal, mark: GoalMark) -> CalendarGoalOut:
        return CalendarGoalOut(
            goal_id=goal.id, title=goal.title, mark=mark, needed=from_minor(goal.needed), have=from_minor(goal.have), currency=goal.currency
        )

    @staticmethod
    def _debt(debt: OpenDebt) -> CalendarDebtOut:
        return CalendarDebtOut(debt_id=debt.id, person=debt.person, direction=debt.direction, currency=debt.currency, remaining=from_minor(debt.remaining))
