from sqlalchemy.orm import Session

from app.core.crypto import Cipher
from app.models.budget import TOTAL_CATEGORY
from app.repositories.reminder_log import ReminderLogRepository
from app.repositories.user import UserRepository
from app.schemas.budget import BudgetStatusItem
from app.services.budget import BUDGET_LOG_PREFIX, EXCEEDED_PERCENT, WARNING_PERCENT, BudgetService
from app.services.currency import CurrencyService, RateSource
from app.services.email import EmailService

THRESHOLDS = (WARNING_PERCENT, EXCEEDED_PERCENT)
TOTAL_LABEL = "Total spending"


def _kind(budget_id: int, threshold: int) -> str:
    return f"{BUDGET_LOG_PREFIX}{budget_id}:{threshold}"


def _label(category: str) -> str:
    return TOTAL_LABEL if category == TOTAL_CATEGORY else category


def _body(item: BudgetStatusItem) -> str:
    return f"{item.period.value.title()} {_label(item.category)}: {item.spent:.2f} of {item.limit_amount:.2f} {item.currency} ({item.percent}%)"


class BudgetAlertService:
    def __init__(self, session: Session, cipher: Cipher, user_id: int):
        self.session = session
        self.user_id = user_id
        self.log = ReminderLogRepository(session, user_id)
        self.emails = EmailService(session, cipher)

    def check(self, category: str) -> None:
        user = UserRepository(self.session).get_by_id(self.user_id)
        if not (user.is_active and user.is_verified):
            return
        budgets = BudgetService(self.session, user, CurrencyService(self.session, self.user_id, RateSource()))
        items = [entry for entry in budgets.status().items if entry.category in (TOTAL_CATEGORY, category)]
        queued = [self._alert(user.email, item) for item in items]
        if any(queued):
            self.session.commit()

    def _alert(self, email: str, item: BudgetStatusItem) -> bool:
        fresh = [limit for limit in THRESHOLDS if item.percent >= limit and not self.log.exists(_kind(item.id, limit), item.period_start)]
        if not fresh:
            return False
        for limit in fresh:
            self.log.record(_kind(item.id, limit), item.period_start)
        title = f"Budget {_label(item.category)} ({item.period.value.title()}): {max(fresh)}% reached"
        self.emails.enqueue(email, title, _body(item))
        return True
