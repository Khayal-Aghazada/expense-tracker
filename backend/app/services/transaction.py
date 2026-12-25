from datetime import timedelta

from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.core.crypto import Cipher
from app.core.errors import ConflictError, NotFoundError
from app.core.money import from_minor, to_minor
from app.core.timeutil import to_utc, to_vienna, utc_now
from app.models.card import Card
from app.models.transaction import Transaction, TransactionType
from app.repositories.card import CardRepository
from app.repositories.debt import DebtRepaymentRepository
from app.repositories.transaction import TransactionRepository
from app.schemas.anomaly import FlagOut
from app.schemas.transaction import BulkDeleteOut, TransactionCreate, TransactionFilter, TransactionOut, TransactionQuery, TransactionUpdate
from app.services.anomalies import AnomalyService
from app.services.audit import AuditEvent, AuditService
from app.services.balance import BalanceService
from app.services.budget_alert import BudgetAlertService
from app.services.category import CategoryService
from app.services.tag import TagService

UNDO_SECONDS = 30


class TransactionService:
    def __init__(self, session: Session, cipher: Cipher, user_id: int):
        self.session = session
        self.cipher = cipher
        self.user_id = user_id
        self.cards = CardRepository(session, user_id)
        self.repayments = DebtRepaymentRepository(session, user_id)
        self.transactions = TransactionRepository(session, user_id)
        self.balances = BalanceService(session, user_id)
        self.categories = CategoryService(session, user_id)
        self.tags = TagService(session, user_id)
        self.audit = AuditService(session)
        self.alerts = BudgetAlertService(session, cipher, user_id)
        self.anomalies = AnomalyService(session, cipher, user_id)

    def list_all(self, query: TransactionQuery) -> list[TransactionOut]:
        if query.flagged_only:
            rows = self.transactions.search_all(query)
            flags = self.anomalies.flags_for(rows)
            page = [row for row in rows if row[0].id in flags][query.offset : query.offset + query.limit]
        else:
            page = self.transactions.search(query)
            flags = self.anomalies.flags_for(page)
        return self._present_all(page, flags)

    def list_filtered(self, query: TransactionFilter) -> list[TransactionOut]:
        return self._present_all(self.transactions.search_all(query))

    def get(self, transaction_id: int) -> TransactionOut:
        found = self.transactions.find_with_card(transaction_id)
        if found is None:
            raise NotFoundError()
        return self._present_all([found])[0]

    def create(self, payload: TransactionCreate) -> TransactionOut:
        transaction, card = self.stage(payload)
        self._commit()
        created = self._present_all([(transaction, card)])[0]
        if transaction.type == TransactionType.EXPENSE.value:
            self.alerts.check(transaction.category)
        return created

    def stage(self, payload: TransactionCreate) -> tuple[Transaction, Card]:
        card = self.cards.get(payload.card_id)
        transaction = Transaction()
        self._fill(transaction, payload)
        self.transactions.add(transaction)
        self.tags.assign(transaction.id, payload.tags)
        self.balances.apply(card, transaction.type, transaction.amount)
        return transaction, card

    def update(self, transaction_id: int, payload: TransactionUpdate) -> TransactionOut:
        transaction = self.transactions.get(transaction_id)
        if payload.version != transaction.version:
            raise ConflictError()
        new_card = self.cards.get(payload.card_id)
        self.balances.reverse(self.cards.get_any(transaction.card_id), transaction.type, transaction.amount)
        before = (transaction.amount, transaction.category)
        self._fill(transaction, payload)
        if (transaction.amount, transaction.category) != before:
            transaction.flags_dismissed = False
        self.tags.assign(transaction.id, payload.tags)
        self.balances.apply(new_card, transaction.type, transaction.amount)
        self._commit()
        return self._present_all([(transaction, new_card)])[0]

    def dismiss_flags(self, transaction_id: int) -> TransactionOut:
        self.transactions.get(transaction_id).flags_dismissed = True
        self._commit()
        return self.get(transaction_id)

    def stage_delete(self, ids: list[int]) -> None:
        transactions = self._require_all(self.transactions.get_many(ids), ids)
        deleted_at = utc_now()
        for transaction in transactions:
            self.balances.reverse(self.cards.get_any(transaction.card_id), transaction.type, transaction.amount)
            transaction.deleted_at = deleted_at
        self.repayments.unlink_transactions(ids)

    def delete_many(self, ids: list[int], ip: str | None) -> BulkDeleteOut:
        self.stage_delete(ids)
        self.audit.record(AuditEvent.BULK_DELETE, ip, self.user_id)
        self._commit()
        return BulkDeleteOut(ids=ids, undo_seconds=UNDO_SECONDS)

    def restore_many(self, ids: list[int]) -> list[TransactionOut]:
        cutoff = utc_now() - timedelta(seconds=UNDO_SECONDS)
        transactions = self._require_all(self.transactions.get_deleted_since(ids, cutoff), ids)
        for transaction in transactions:
            self.balances.apply(self.cards.get_any(transaction.card_id), transaction.type, transaction.amount)
            transaction.deleted_at = None
        self._commit()
        return [self.get(transaction.id) for transaction in transactions]

    def _fill(self, transaction: Transaction, payload: TransactionCreate) -> None:
        transaction.card_id = payload.card_id
        transaction.occurred_at = to_utc(payload.occurred_at)
        transaction.amount = to_minor(payload.amount)
        transaction.type = payload.type.value
        transaction.category = self.categories.resolve(payload.type, payload.category)
        transaction.comments = None if payload.comments is None else self.cipher.encrypt(payload.comments)

    def _require_all(self, found: list[Transaction], ids: list[int]) -> list[Transaction]:
        if len(found) != len(set(ids)):
            raise NotFoundError()
        return found

    def _commit(self) -> None:
        try:
            self.session.commit()
        except StaleDataError as exc:
            self.session.rollback()
            raise ConflictError() from exc

    def _present_all(self, rows: list[tuple[Transaction, Card]], flags: dict[int, list[FlagOut]] | None = None) -> list[TransactionOut]:
        names = self.tags.names_for([transaction.id for transaction, _ in rows])
        flags = flags or {}
        return [self._present(transaction, card, names.get(transaction.id, []), flags.get(transaction.id, [])) for transaction, card in rows]

    def _present(self, transaction: Transaction, card: Card, tags: list[str], flags: list[FlagOut]) -> TransactionOut:
        return TransactionOut(
            id=transaction.id,
            occurred_at=to_vienna(transaction.occurred_at),
            amount=from_minor(transaction.amount),
            type=transaction.type,
            category=transaction.category,
            comments=None if transaction.comments is None else self.cipher.decrypt(transaction.comments),
            tags=tags,
            card_id=card.id,
            card_label=card.label,
            card_deleted=card.deleted_at is not None,
            currency=card.currency,
            flags=flags,
            flags_dismissed=transaction.flags_dismissed,
            version=transaction.version,
        )
