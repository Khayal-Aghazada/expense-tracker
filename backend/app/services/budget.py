from datetime import date

from sqlalchemy.orm import Session

from app.core.errors import ConflictError, UnprocessableError
from app.core.money import from_minor, to_minor
from app.core.timeutil import vienna_today
from app.models.budget import TOTAL_CATEGORY, Budget, BudgetPeriod
from app.models.notification import EntityType
from app.models.transaction import TransactionType
from app.models.user import User
from app.repositories.aggregate import AggregateRepository
from app.repositories.budget import BudgetRepository
from app.repositories.notification import NotificationRepository
from app.repositories.reminder_log import ReminderLogRepository
from app.schemas.budget import BudgetCreate, BudgetOut, BudgetState, BudgetStatusItem, BudgetStatusOut, BudgetSummaryOut, BudgetUpdate
from app.services.audit import AuditEvent, AuditService
from app.services.budget_period import period_dates, period_window
from app.services.category import CategoryService
from app.services.currency import CurrencyService

WARNING_PERCENT = 80
EXCEEDED_PERCENT = 100
BUDGET_LOG_PREFIX = "b"
PERCENT = 100
BUDGET_LOG_PREFIX = "b"


def percent_of(spent: int, limit: int) -> int:
    return spent * PERCENT // limit


def state_of(percent: int) -> BudgetState:
    if percent >= EXCEEDED_PERCENT:
        return BudgetState.EXCEEDED
    if percent >= WARNING_PERCENT:
        return BudgetState.WARNING
    return BudgetState.OK


class BudgetService:
    def __init__(self, session: Session, user: User, currency: CurrencyService):
        self.session = session
        self.user = user
        self.currency = currency
        self.budgets = BudgetRepository(session, user.id)
        self.aggregates = AggregateRepository(session, user.id)
        self.categories = CategoryService(session, user.id)
        self.notifications = NotificationRepository(session, user.id)
        self.reminders = ReminderLogRepository(session, user.id)
        self.audit = AuditService(session)

    def list_all(self) -> list[BudgetOut]:
        return [self._present(budget) for budget in self.budgets.list_all()]

    def create(self, payload: BudgetCreate, ip: str | None) -> BudgetOut:
        if payload.category != TOTAL_CATEGORY and payload.category not in self.categories.names()[TransactionType.EXPENSE]:
            raise UnprocessableError()
        if self.budgets.find_by_category(payload.category, payload.period.value) is not None:
            raise ConflictError()
        budget = self.budgets.add(
            Budget(
                category=payload.category,
                period=payload.period.value,
                limit_amount=to_minor(payload.limit_amount),
                currency=payload.currency.value if payload.currency else self.user.preferred_currency,
            )
        )
        self.audit.record(AuditEvent.BUDGET_CREATE, ip, self.user.id)
        self.session.commit()
        return self._present(budget)

    def update(self, budget_id: int, payload: BudgetUpdate, ip: str | None) -> BudgetOut:
        budget = self.budgets.get(budget_id)
        if payload.period is not None and payload.period.value != budget.period:
            self._change_period(budget, payload.period.value)
        budget.limit_amount = to_minor(payload.limit_amount)
        budget.currency = payload.currency.value if payload.currency else budget.currency
        self.audit.record(AuditEvent.BUDGET_UPDATE, ip, self.user.id)
        self.session.commit()
        return self._present(budget)

    def delete(self, budget_id: int, ip: str | None) -> None:
        budget = self.budgets.get(budget_id)
        self._clear_alerts(budget.id)
        self.budgets.delete(budget)
        self.audit.record(AuditEvent.BUDGET_DELETE, ip, self.user.id)
        self.session.commit()

    def status(self) -> BudgetStatusOut:
        today = vienna_today()
        spending: dict[str, list[tuple[str, str, int]]] = {}
        converters: dict = {}
        items = []
        for budget in self.budgets.list_all():
            start, end = period_dates(budget.period, today)
            if budget.period not in spending:
                spending[budget.period] = self.aggregates.expenses_by_category(*period_window(start, end))
            items.append(self._status_item(budget, spending[budget.period], converters, today, start, end))
        items.sort(key=lambda entry: (entry.period != BudgetPeriod.WEEKLY, entry.id))
        return BudgetStatusOut(items=items)

    def summary(self) -> BudgetSummaryOut:
        states = [item.state for item in self.status().items]
        return BudgetSummaryOut(warning=states.count(BudgetState.WARNING), exceeded=states.count(BudgetState.EXCEEDED))

    def _change_period(self, budget: Budget, period: str) -> None:
        if self.budgets.find_by_category(budget.category, period) is not None:
            raise ConflictError()
        budget.period = period
        self._clear_alerts(budget.id)

    def _clear_alerts(self, budget_id: int) -> None:
        self.notifications.delete_for_entity(EntityType.BUDGET.value, budget_id)
        self.reminders.clear_prefix(f"{BUDGET_LOG_PREFIX}{budget_id}:")

    def _status_item(
        self, budget: Budget, spending: list[tuple[str, str, int]], converters: dict, today: date, start: date, end: date
    ) -> BudgetStatusItem:
        convert = converters.setdefault(budget.currency, self.currency.converter(budget.currency))
        spent = sum(convert(minor, currency) for currency, category, minor in spending if budget.category in (TOTAL_CATEGORY, category))
        percent = percent_of(spent, budget.limit_amount)
        return BudgetStatusItem(
            **self._present(budget).model_dump(),
            spent=from_minor(spent),
            remaining=from_minor(budget.limit_amount - spent),
            percent=percent,
            state=state_of(percent),
            period_start=start,
            period_end=end,
            days_left=(end - today).days,
        )

    @staticmethod
    def _present(budget: Budget) -> BudgetOut:
        return BudgetOut(
            id=budget.id,
            category=budget.category,
            period=budget.period,
            limit_amount=from_minor(budget.limit_amount),
            currency=budget.currency,
        )
