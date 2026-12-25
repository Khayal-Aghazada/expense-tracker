from datetime import date, timedelta
from enum import StrEnum

from sqlalchemy.orm import Session

from app.core.crypto import Cipher
from app.core.money import format_minor
from app.core.timeutil import vienna_today
from app.models.debt import DebtDirection, is_overdue
from app.models.recurring import RecurringBill
from app.models.user import User
from app.repositories.debt import DebtRepository, OpenDebt
from app.repositories.recurring import RecurringRepository
from app.repositories.reminder_log import ReminderLogRepository
from app.services.email import EmailService
from app.services.recurring import settle_all


class ReminderKind(StrEnum):
    OVERDUE = "overdue"
    DUE = "due"
    UPCOMING = "upcoming"
    DEBT_OVERDUE = "debt_overdue"


SUBJECTS = {
    ReminderKind.OVERDUE: "Overdue bills",
    ReminderKind.DUE: "Bills due today",
    ReminderKind.UPCOMING: "Upcoming bills",
    ReminderKind.DEBT_OVERDUE: "Overdue debts",
}
DEBT_LABELS = {DebtDirection.OWED_TO_ME.value: "Owed to me", DebtDirection.I_OWE.value: "I owe"}


def classify_state(due: date, paid: bool, active: bool, today: date, reminder_days: int) -> ReminderKind | None:
    if paid or not active:
        return None
    if due < today:
        return ReminderKind.OVERDUE
    if due == today:
        return ReminderKind.DUE
    if reminder_days > 0 and due <= today + timedelta(days=reminder_days):
        return ReminderKind.UPCOMING
    return None


def classify(bill: RecurringBill, today: date, reminder_days: int) -> ReminderKind | None:
    return classify_state(bill.next_occurrence, bill.paid, bill.active, today, reminder_days)


def _line(bill: RecurringBill) -> str:
    return f"{bill.title}: {format_minor(bill.amount)} {bill.currency}, {bill.next_occurrence.isoformat()}"


def _debt_line(debt: OpenDebt) -> str:
    return f"{DEBT_LABELS[debt.direction]}: {debt.person}, {format_minor(debt.remaining)} {debt.currency}, due {debt.due_on.isoformat()}"


class ReminderService:
    def __init__(self, session: Session, cipher: Cipher, user: User):
        self.session = session
        self.user = user
        self.bills = RecurringRepository(session, user.id)
        self.debts = DebtRepository(session, user.id)
        self.log = ReminderLogRepository(session, user.id)
        self.emails = EmailService(session, cipher)

    def send(self, force: bool = False) -> int:
        today = vienna_today()
        bills = self.bills.list_active()
        if settle_all(bills):
            self.session.flush()
        grouped: dict[ReminderKind, list[str]] = {}
        for bill in bills:
            kind = classify(bill, today, self.user.reminder_days)
            if kind is not None:
                grouped.setdefault(kind, []).append(_line(bill))
        overdue = [_debt_line(debt) for debt in self.debts.list_open() if is_overdue(debt.due_on, today)]
        if overdue:
            grouped[ReminderKind.DEBT_OVERDUE] = overdue
        sent = 0
        for kind, items in grouped.items():
            if not force and self.log.exists(kind.value, today):
                continue
            self.emails.enqueue(self.user.email, SUBJECTS[kind], "\n".join(items))
            self.log.record(kind.value, today)
            sent += 1
        self.session.commit()
        return sent
