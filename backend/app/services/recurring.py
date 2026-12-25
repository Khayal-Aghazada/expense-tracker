import calendar
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.core.crypto import Cipher
from app.core.errors import ConflictError
from app.core.money import from_minor, to_minor
from app.core.timeutil import utc_now, vienna_today
from app.models.card import Card
from app.models.recurring import Frequency, RecurringBill
from app.models.transaction import TransactionType
from app.repositories.card import CardRepository
from app.repositories.recurring import RecurringRepository
from app.schemas.recurring import RecurringOut, RecurringPaidOut, RecurringPay, RecurringWrite
from app.schemas.transaction import TransactionCreate
from app.services.audit import AuditEvent, AuditService
from app.services.category import CategoryService
from app.services.currency import CurrencyService
from app.services.transaction import TransactionService

DAYS_PER_WEEK = 7
MONTHS_PER_YEAR = 12


def add_months(day: date, months: int) -> date:
    index = day.year * MONTHS_PER_YEAR + day.month - 1 + months
    year, month = index // MONTHS_PER_YEAR, index % MONTHS_PER_YEAR + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def period_end(start: date, frequency: str) -> date:
    if frequency == Frequency.WEEKLY:
        return start + timedelta(days=DAYS_PER_WEEK)
    if frequency == Frequency.MONTHLY:
        return add_months(start, 1)
    return add_months(start, MONTHS_PER_YEAR)


def settle(bill: RecurringBill, today: date) -> bool:
    if not bill.paid or today < period_end(bill.next_occurrence, bill.frequency):
        return False
    bill.next_occurrence = period_end(bill.next_occurrence, bill.frequency)
    bill.paid = False
    return True


def settle_all(bills: list[RecurringBill]) -> bool:
    today = vienna_today()
    return any([settle(bill, today) for bill in bills])


class RecurringService:
    def __init__(self, session: Session, cipher: Cipher, user_id: int, transactions: TransactionService, currency: CurrencyService):
        self.session = session
        self.cipher = cipher
        self.user_id = user_id
        self.transactions = transactions
        self.currency = currency
        self.bills = RecurringRepository(session, user_id)
        self.cards = CardRepository(session, user_id)
        self.categories = CategoryService(session, user_id)
        self.audit = AuditService(session)

    def list_all(self) -> list[RecurringOut]:
        bills = self.bills.list_all()
        if settle_all(bills):
            self.session.commit()
            bills = self.bills.list_all()
        return [self._present(bill) for bill in bills]

    def get(self, bill_id: int) -> RecurringOut:
        return self._present(self._settled(bill_id))

    def create(self, payload: RecurringWrite) -> RecurringOut:
        bill = RecurringBill(paid=False)
        self._fill(bill, payload)
        self.bills.add(bill)
        self.session.commit()
        return self._present(bill)

    def update(self, bill_id: int, payload: RecurringWrite) -> RecurringOut:
        bill = self._settled(bill_id)
        bill.paid = bill.paid and bill.next_occurrence == payload.next_occurrence
        self._fill(bill, payload)
        self.session.commit()
        return self._present(bill)

    def mark_paid(self, bill_id: int) -> RecurringOut:
        bill = self._settled(bill_id)
        self._set_paid(bill)
        self.session.commit()
        return self._present(bill)

    def pay_with_transaction(self, bill_id: int, payload: RecurringPay, ip: str | None) -> RecurringPaidOut:
        bill = self._settled(bill_id)
        card = self.cards.get(payload.card_id)
        self._set_paid(bill)
        try:
            transaction, _ = self.transactions.stage(self._expense(bill, card, payload))
            self.audit.record(AuditEvent.RECURRING_PAY_WITH_TRANSACTION, ip, self.user_id)
            self.session.commit()
        except Exception:
            self.session.rollback()
            raise
        return RecurringPaidOut(bill=self._present(bill), transaction=self.transactions.get(transaction.id))

    def delete(self, bill_id: int) -> None:
        self.bills.delete(self.bills.get(bill_id))
        self.session.commit()

    def _settled(self, bill_id: int) -> RecurringBill:
        bill = self.bills.get(bill_id)
        if settle(bill, vienna_today()):
            self.session.commit()
        return bill

    def _set_paid(self, bill: RecurringBill) -> None:
        if bill.paid:
            raise ConflictError()
        bill.paid = True

    def _expense(self, bill: RecurringBill, card: Card, payload: RecurringPay) -> TransactionCreate:
        return TransactionCreate(
            occurred_at=payload.occurred_at or utc_now(),
            amount=payload.amount or from_minor(self._card_amount(bill, card)),
            type=TransactionType.EXPENSE,
            category=payload.category or bill.category,
            comments=payload.comments,
            card_id=card.id,
        )

    def _card_amount(self, bill: RecurringBill, card: Card) -> int:
        if bill.currency == card.currency:
            return bill.amount
        return self.currency.convert(bill.amount, bill.currency, card.currency)

    def _fill(self, bill: RecurringBill, payload: RecurringWrite) -> None:
        bill.title = payload.title
        bill.amount = to_minor(payload.amount)
        bill.currency = payload.currency.value
        bill.frequency = payload.frequency.value
        bill.category = self.categories.resolve(TransactionType.EXPENSE, payload.category)
        bill.next_occurrence = payload.next_occurrence
        bill.active = payload.active
        bill.note = None if payload.note is None else self.cipher.encrypt(payload.note)

    def _present(self, bill: RecurringBill) -> RecurringOut:
        return RecurringOut(
            id=bill.id,
            title=bill.title,
            amount=from_minor(bill.amount),
            currency=bill.currency,
            frequency=bill.frequency,
            category=bill.category,
            next_occurrence=bill.next_occurrence,
            active=bill.active,
            paid=bill.paid,
            note=None if bill.note is None else self.cipher.decrypt(bill.note),
        )
