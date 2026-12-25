import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import TooManyRequestsError
from app.core.money import from_minor
from app.core.ratelimit import RateLimiter
from app.core.timeutil import to_vienna, utc_now, vienna_today
from app.models.debt import is_overdue
from app.models.recurring import RecurringBill
from app.models.notification import EntityType, Notification, NotificationKind, NotificationSeverity
from app.models.user import User
from app.repositories.debt import DebtRepository
from app.repositories.goal import GoalRepository
from app.repositories.notification import NotificationRepository
from app.repositories.rate_limit import RateLimitRepository
from app.repositories.recurring import RecurringRepository
from app.schemas.budget import BudgetState
from app.schemas.notification import NotificationListOut, NotificationOut, NotificationPage
from app.services.budget import BudgetService
from app.services.currency import CurrencyService, RateSource
from app.services.recurring import period_end
from app.services.reminder import ReminderKind, classify_state

logger = logging.getLogger("app.notifications")

SYNC_INTERVAL = timedelta(seconds=60)
RETENTION = timedelta(days=30)
WRITE_LIMIT = 120
SYNC_SCOPE = "notif_sync"
WRITE_SCOPE = "notif_write"

BILL_KINDS = {
    ReminderKind.UPCOMING: (NotificationKind.BILL_UPCOMING, NotificationSeverity.INFO),
    ReminderKind.DUE: (NotificationKind.BILL_DUE, NotificationSeverity.WARNING),
    ReminderKind.OVERDUE: (NotificationKind.BILL_OVERDUE, NotificationSeverity.DANGER),
}
BUDGET_KINDS = {
    BudgetState.WARNING: (NotificationKind.BUDGET_WARNING, NotificationSeverity.WARNING),
    BudgetState.EXCEEDED: (NotificationKind.BUDGET_EXCEEDED, NotificationSeverity.DANGER),
}


@dataclass(frozen=True)
class Candidate:
    kind: NotificationKind
    severity: NotificationSeverity
    entity_type: EntityType
    entity_id: int
    key: str
    params: dict


def _position(bill: RecurringBill, today: date) -> tuple[date, bool]:
    due = period_end(bill.next_occurrence, bill.frequency)
    return (due, False) if bill.paid and today >= due else (bill.next_occurrence, bill.paid)


def _days_apart(first: date, second: date) -> int:
    return abs((first - second).days)


class NotificationService:
    def __init__(self, session: Session, user: User, budgets: BudgetService):
        self.session = session
        self.user = user
        self.budgets = budgets
        self.rows = NotificationRepository(session, user.id)
        self.bills = RecurringRepository(session, user.id)
        self.debts = DebtRepository(session, user.id)
        self.goals = GoalRepository(session, user.id)
        self.limits = RateLimitRepository(session)
        self.limiter = RateLimiter(self.limits, limit=WRITE_LIMIT)

    @classmethod
    def for_user(cls, session: Session, user: User) -> "NotificationService":
        return cls(session, user, BudgetService(session, user, CurrencyService(session, user.id, RateSource())))

    def list_visible(self, page: NotificationPage) -> NotificationListOut:
        if self.limits.hit(f"{SYNC_SCOPE}:{self.user.id}", utc_now(), SYNC_INTERVAL) == 1:
            self.sync()
        else:
            self.session.commit()
        return NotificationListOut(
            items=[self._present(row) for row in self.rows.list_visible(page.offset, page.limit)],
            unread_count=self.rows.unread_count(),
        )

    def read(self, notification_id: int, ip: str | None) -> None:
        self._guard(ip)
        self.rows.get(notification_id).read_at = utc_now()
        self.session.commit()

    def dismiss(self, notification_id: int, ip: str | None) -> None:
        self._guard(ip)
        self.rows.get(notification_id).dismissed_at = utc_now()
        self.session.commit()

    def read_all(self, ip: str | None) -> None:
        self._guard(ip)
        self.rows.mark_all_read(utc_now())
        self.session.commit()

    def dismiss_all(self, ip: str | None) -> None:
        self._guard(ip)
        self.rows.dismiss_all(utc_now())
        self.session.commit()

    def sync(self) -> None:
        wanted = self._wanted(vienna_today())
        try:
            self._apply(wanted)
        except IntegrityError:
            self.session.rollback()
            self._apply(wanted)

    def sync_quietly(self) -> None:
        try:
            self.sync()
        except Exception as exc:
            self.session.rollback()
            logger.error("Notification sync failed for user %s: %s", self.user.id, type(exc).__name__)

    def _guard(self, ip: str | None) -> None:
        exceeded = self.limiter.hit(WRITE_SCOPE, ip, str(self.user.id))
        self.session.commit()
        if exceeded:
            raise TooManyRequestsError()

    def _apply(self, wanted: dict[str, Candidate]) -> None:
        now = utc_now()
        existing = {row.dedup_key: row for row in self.rows.list_all()}
        for key, row in existing.items():
            if key not in wanted and row.resolved_at is None:
                row.resolved_at = now
        fresh = []
        for key, candidate in wanted.items():
            if key in existing:
                self._refresh(existing[key], candidate, now)
            else:
                fresh.append(self._build(candidate))
        self.rows.add_all(fresh)
        self.rows.purge(now - RETENTION)
        self.session.commit()

    @staticmethod
    def _refresh(row: Notification, candidate: Candidate, now: datetime) -> None:
        if row.resolved_at is not None:
            row.resolved_at = None
            if row.dismissed_at is None:
                row.read_at = None
                row.created_at = now
        if row.params != candidate.params:
            row.params = candidate.params

    @staticmethod
    def _build(candidate: Candidate) -> Notification:
        return Notification(
            kind=candidate.kind.value,
            severity=candidate.severity.value,
            entity_type=candidate.entity_type.value,
            entity_id=candidate.entity_id,
            dedup_key=candidate.key,
            params=candidate.params,
        )

    def _wanted(self, today: date) -> dict[str, Candidate]:
        candidates = [*self._bills(today), *self._debts(today), *self._budgets(), *self._goals(today)]
        return {candidate.key: candidate for candidate in candidates}

    def _bills(self, today: date) -> list[Candidate]:
        found = []
        for bill in self.bills.list_active():
            due, paid = _position(bill, today)
            reminder = classify_state(due, paid, bill.active, today, self.user.reminder_days)
            if reminder is None:
                continue
            kind, severity = BILL_KINDS[reminder]
            params = {
                "title": bill.title,
                "amount": str(from_minor(bill.amount)),
                "currency": bill.currency,
                "due_on": due.isoformat(),
                "days": _days_apart(due, today),
            }
            found.append(Candidate(kind, severity, EntityType.BILL, bill.id, f"{kind.value}:{bill.id}:{due.isoformat()}", params))
        return found

    def _debts(self, today: date) -> list[Candidate]:
        return [
            Candidate(
                NotificationKind.DEBT_OVERDUE,
                NotificationSeverity.DANGER,
                EntityType.DEBT,
                debt.id,
                f"{NotificationKind.DEBT_OVERDUE.value}:{debt.id}",
                {
                    "person": debt.person,
                    "direction": debt.direction,
                    "amount": str(from_minor(debt.remaining)),
                    "currency": debt.currency,
                    "due_on": debt.due_on.isoformat(),
                    "days": _days_apart(debt.due_on, today),
                },
            )
            for debt in self.debts.list_open()
            if is_overdue(debt.due_on, today)
        ]

    def _budgets(self) -> list[Candidate]:
        found = []
        for item in self.budgets.status().items:
            if item.state not in BUDGET_KINDS:
                continue
            kind, severity = BUDGET_KINDS[item.state]
            params = {
                "category": item.category,
                "percent": item.percent,
                "spent": str(item.spent),
                "limit": str(item.limit_amount),
                "currency": item.currency,
                "period": item.period.value,
                "period_start": item.period_start.isoformat(),
            }
            found.append(Candidate(kind, severity, EntityType.BUDGET, item.id, f"{kind.value}:{item.id}:{item.period_start.isoformat()}", params))
        return found

    def _goals(self, today: date) -> list[Candidate]:
        return [
            Candidate(
                NotificationKind.GOAL_OVERDUE,
                NotificationSeverity.WARNING,
                EntityType.GOAL,
                goal.id,
                f"{NotificationKind.GOAL_OVERDUE.value}:{goal.id}",
                {
                    "title": goal.title,
                    "needed": str(from_minor(goal.needed)),
                    "have": str(from_minor(goal.have)),
                    "currency": goal.currency,
                    "target_date": goal.target_date.isoformat(),
                    "days": _days_apart(goal.target_date, today),
                },
            )
            for goal in self.goals.list_overdue(today)
        ]

    @staticmethod
    def _present(row: Notification) -> NotificationOut:
        return NotificationOut(
            id=row.id,
            kind=row.kind,
            entity_type=row.entity_type,
            entity_id=row.entity_id,
            severity=row.severity,
            params=row.params,
            created_at=to_vienna(row.created_at),
            read_at=None if row.read_at is None else to_vienna(row.read_at),
        )
