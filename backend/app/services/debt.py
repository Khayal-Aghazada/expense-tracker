from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, time

from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.core.crypto import Cipher
from app.core.errors import ConflictError, NotFoundError, UnprocessableError
from app.core.money import from_minor, to_minor
from app.core.timeutil import to_vienna, utc_now, vienna_today
from app.models.debt import Debt, DebtDirection, DebtRepayment, DebtStatus, is_overdue
from app.models.transaction import TransactionType
from app.models.user import User
from app.repositories.card import CardRepository
from app.repositories.debt import DebtRepaymentRepository, DebtRepository
from app.schemas.debt import DebtFilter, DebtOut, DebtSummaryOut, DebtUpdate, DebtWrite, RepaymentCreate, RepaymentOut
from app.schemas.transaction import TransactionCreate
from app.services.audit import AuditEvent, AuditService
from app.services.category import FALLBACK_CATEGORY, CategoryService
from app.services.currency import CurrencyService
from app.services.debt_totals import DebtTotalsService
from app.services.transaction import TransactionService

RECORDED_AT = time(12)
EXPENSE_CATEGORY = "Debt"
TRANSACTION_TYPES = {DebtDirection.OWED_TO_ME.value: TransactionType.INCOME, DebtDirection.I_OWE.value: TransactionType.EXPENSE}


class DebtService:
    def __init__(self, session: Session, cipher: Cipher, user: User, transactions: TransactionService, currency: CurrencyService):
        self.session = session
        self.cipher = cipher
        self.user_id = user.id
        self.transactions = transactions
        self.currency = currency
        self.debts = DebtRepository(session, user.id)
        self.repayments = DebtRepaymentRepository(session, user.id)
        self.cards = CardRepository(session, user.id)
        self.categories = CategoryService(session, user.id)
        self.totals = DebtTotalsService(session, user, currency)
        self.audit = AuditService(session)

    def list_all(self, query: DebtFilter) -> list[DebtOut]:
        debts = self.debts.search(query)
        grouped = self.repayments.for_debts([debt.id for debt in debts])
        return [self._present(debt, grouped[debt.id]) for debt in debts]

    def get(self, debt_id: int) -> DebtOut:
        return self._present_one(self.debts.get(debt_id))

    def summary(self) -> DebtSummaryOut:
        return self.totals.build()

    def create(self, payload: DebtWrite, ip: str | None) -> DebtOut:
        debt = Debt(status=DebtStatus.OPEN.value)
        with self._atomic():
            self._fill(debt, payload)
            self.debts.add(debt)
            self.audit.record(AuditEvent.DEBT_CREATE, ip, self.user_id)
        return self._present_one(debt)

    def update(self, debt_id: int, payload: DebtUpdate, ip: str | None) -> DebtOut:
        debt = self.debts.get(debt_id)
        if payload.version != debt.version:
            raise ConflictError()
        paid = self.repayments.paid_total(debt.id)
        if to_minor(payload.amount) < paid or (paid and payload.currency.value != debt.currency):
            raise UnprocessableError()
        with self._atomic():
            self._fill(debt, payload)
            self._sync(debt)
            self.audit.record(AuditEvent.DEBT_UPDATE, ip, self.user_id)
        return self._present_one(debt)

    def delete(self, debt_id: int, ip: str | None) -> None:
        debt = self.debts.get(debt_id)
        with self._atomic():
            self.repayments.delete_for_debt(debt.id)
            self.debts.delete(debt)
            self.audit.record(AuditEvent.DEBT_DELETE, ip, self.user_id)

    def add_repayment(self, debt_id: int, payload: RepaymentCreate, ip: str | None) -> DebtOut:
        debt = self.debts.get(debt_id)
        amount = to_minor(payload.amount)
        if amount > debt.amount - self.repayments.paid_total(debt.id):
            raise UnprocessableError()
        recorded = self._recorded(debt, payload, amount) if payload.record_transaction else None
        with self._atomic():
            repayment = self.repayments.add(
                DebtRepayment(
                    debt_id=debt.id,
                    amount=amount,
                    repaid_on=payload.repaid_on,
                    comment=None if payload.comment is None else self.cipher.encrypt(payload.comment),
                )
            )
            if recorded is not None:
                repayment.transaction_id = self.transactions.stage(recorded)[0].id
            self._sync(debt)
            self.audit.record(AuditEvent.DEBT_REPAYMENT_ADD, ip, self.user_id)
        return self._present_one(debt)

    def delete_repayment(self, debt_id: int, repayment_id: int, ip: str | None) -> DebtOut:
        debt = self.debts.get(debt_id)
        repayment = self.repayments.get(repayment_id)
        if repayment.debt_id != debt.id:
            raise NotFoundError()
        with self._atomic():
            self.repayments.delete(repayment)
            if repayment.transaction_id is not None:
                self.transactions.stage_delete([repayment.transaction_id])
            self._sync(debt)
            self.audit.record(AuditEvent.DEBT_REPAYMENT_DELETE, ip, self.user_id)
        return self._present_one(debt)

    @contextmanager
    def _atomic(self) -> Iterator[None]:
        try:
            yield
            self.session.commit()
        except StaleDataError as exc:
            self.session.rollback()
            raise ConflictError() from exc
        except Exception:
            self.session.rollback()
            raise

    def _recorded(self, debt: Debt, payload: RepaymentCreate, amount: int) -> TransactionCreate:
        card = self.cards.get(payload.card_id)
        converted = amount if card.currency == debt.currency else self.currency.convert(amount, debt.currency, card.currency)
        kind = TRANSACTION_TYPES[debt.direction]
        return TransactionCreate(
            occurred_at=datetime.combine(payload.repaid_on, RECORDED_AT),
            amount=from_minor(converted),
            type=kind,
            category=self._category(kind),
            comments=debt.person if payload.comment is None else f"{debt.person}: {payload.comment}",
            card_id=card.id,
        )

    def _category(self, kind: TransactionType) -> str:
        wanted = EXPENSE_CATEGORY if kind == TransactionType.EXPENSE else FALLBACK_CATEGORY
        return wanted if wanted in self.categories.names()[kind] else FALLBACK_CATEGORY

    def _sync(self, debt: Debt) -> None:
        remaining = debt.amount - self.repayments.paid_total(debt.id)
        debt.status = DebtStatus.SETTLED.value if remaining == 0 else DebtStatus.OPEN.value
        debt.updated_at = utc_now()

    def _fill(self, debt: Debt, payload: DebtWrite) -> None:
        debt.person = payload.person
        debt.direction = payload.direction.value
        debt.amount = to_minor(payload.amount)
        debt.currency = payload.currency.value
        debt.started_on = payload.started_on
        debt.due_on = payload.due_on
        debt.note = None if payload.note is None else self.cipher.encrypt(payload.note)

    def _present_one(self, debt: Debt) -> DebtOut:
        return self._present(debt, self.repayments.for_debts([debt.id])[debt.id])

    def _present(self, debt: Debt, repayments: list[DebtRepayment]) -> DebtOut:
        paid = sum(repayment.amount for repayment in repayments)
        return DebtOut(
            id=debt.id,
            person=debt.person,
            direction=debt.direction,
            amount=from_minor(debt.amount),
            paid=from_minor(paid),
            remaining=from_minor(debt.amount - paid),
            currency=debt.currency,
            started_on=debt.started_on,
            due_on=debt.due_on,
            note=None if debt.note is None else self.cipher.decrypt(debt.note),
            status=debt.status,
            overdue=debt.status == DebtStatus.OPEN.value and is_overdue(debt.due_on, vienna_today()),
            version=debt.version,
            created_at=to_vienna(debt.created_at),
            updated_at=to_vienna(debt.updated_at),
            repayments=[self._present_repayment(repayment) for repayment in repayments],
        )

    def _present_repayment(self, repayment: DebtRepayment) -> RepaymentOut:
        return RepaymentOut(
            id=repayment.id,
            amount=from_minor(repayment.amount),
            repaid_on=repayment.repaid_on,
            comment=None if repayment.comment is None else self.cipher.decrypt(repayment.comment),
            transaction_id=repayment.transaction_id,
            created_at=to_vienna(repayment.created_at),
        )
