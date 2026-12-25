from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.core.crypto import Cipher
from app.core.errors import ConflictError, NotFoundError, UnprocessableError
from app.core.money import from_minor, to_minor
from app.core.timeutil import to_utc, to_vienna, utc_now
from app.models.card import Card
from app.models.transfer import Transfer
from app.repositories.card import CardRepository
from app.repositories.transfer import TransferRepository
from app.schemas.transfer import TransferCreate, TransferFilter, TransferOut, TransferQuery, TransferUpdate
from app.services.audit import AuditEvent, AuditService
from app.services.balance import BalanceService
from app.services.currency import CurrencyService


class TransferService:
    def __init__(self, session: Session, cipher: Cipher, user_id: int, currency: CurrencyService):
        self.session = session
        self.cipher = cipher
        self.user_id = user_id
        self.currency = currency
        self.cards = CardRepository(session, user_id)
        self.transfers = TransferRepository(session, user_id)
        self.balances = BalanceService(session, user_id)
        self.audit = AuditService(session)

    def list_all(self, query: TransferQuery) -> list[TransferOut]:
        return [self._present(*row) for row in self.transfers.search(query)]

    def list_filtered(self, query: TransferFilter) -> list[TransferOut]:
        return [self._present(*row) for row in self.transfers.search_all(query)]

    def get(self, transfer_id: int) -> TransferOut:
        found = self.transfers.find_with_cards(transfer_id)
        if found is None:
            raise NotFoundError()
        return self._present(*found)

    def create(self, payload: TransferCreate, ip: str | None) -> TransferOut:
        source, target = self._active_cards(payload)
        transfer = Transfer()
        self._fill(transfer, payload, source, target)
        self.transfers.add(transfer)
        self.balances.apply_transfer(source, target, transfer.amount_out, transfer.amount_in)
        self.audit.record(AuditEvent.TRANSFER_CREATE, ip, self.user_id)
        self._commit()
        return self._present(transfer, source, target)

    def update(self, transfer_id: int, payload: TransferUpdate, ip: str | None) -> TransferOut:
        transfer = self.transfers.get(transfer_id)
        if payload.version != transfer.version:
            raise ConflictError()
        source, target = self._active_cards(payload)
        self._reverse(transfer)
        self._fill(transfer, payload, source, target)
        self.balances.apply_transfer(source, target, transfer.amount_out, transfer.amount_in)
        self.audit.record(AuditEvent.TRANSFER_UPDATE, ip, self.user_id)
        self._commit()
        return self._present(transfer, source, target)

    def delete(self, transfer_id: int, ip: str | None) -> None:
        transfer = self.transfers.get(transfer_id)
        self._reverse(transfer)
        transfer.deleted_at = utc_now()
        self.audit.record(AuditEvent.TRANSFER_DELETE, ip, self.user_id)
        self._commit()

    def _active_cards(self, payload: TransferCreate) -> tuple[Card, Card]:
        if payload.from_card_id == payload.to_card_id:
            raise UnprocessableError()
        return self.cards.get(payload.from_card_id), self.cards.get(payload.to_card_id)

    def _reverse(self, transfer: Transfer) -> None:
        source, target = self.cards.get_any(transfer.from_card_id), self.cards.get_any(transfer.to_card_id)
        self.balances.reverse_transfer(source, target, transfer.amount_out, transfer.amount_in)

    def _amount_in(self, payload: TransferCreate, amount_out: int, source: Card, target: Card) -> int:
        if source.currency == target.currency:
            if payload.amount_in is not None and to_minor(payload.amount_in) != amount_out:
                raise UnprocessableError()
            return amount_out
        if payload.amount_in is not None:
            return to_minor(payload.amount_in)
        return self.currency.convert(amount_out, source.currency, target.currency)

    def _fill(self, transfer: Transfer, payload: TransferCreate, source: Card, target: Card) -> None:
        transfer.from_card_id = source.id
        transfer.to_card_id = target.id
        transfer.occurred_at = to_utc(payload.occurred_at)
        transfer.amount_out = to_minor(payload.amount_out)
        transfer.amount_in = self._amount_in(payload, transfer.amount_out, source, target)
        transfer.comments = None if payload.comments is None else self.cipher.encrypt(payload.comments)

    def _commit(self) -> None:
        try:
            self.session.commit()
        except StaleDataError as exc:
            self.session.rollback()
            raise ConflictError() from exc

    def _present(self, transfer: Transfer, source: Card, target: Card) -> TransferOut:
        return TransferOut(
            id=transfer.id,
            occurred_at=to_vienna(transfer.occurred_at),
            from_card_id=source.id,
            from_card_label=source.label,
            from_card_deleted=source.deleted_at is not None,
            from_currency=source.currency,
            to_card_id=target.id,
            to_card_label=target.label,
            to_card_deleted=target.deleted_at is not None,
            to_currency=target.currency,
            amount_out=from_minor(transfer.amount_out),
            amount_in=from_minor(transfer.amount_in),
            comments=None if transfer.comments is None else self.cipher.decrypt(transfer.comments),
            version=transfer.version,
        )
