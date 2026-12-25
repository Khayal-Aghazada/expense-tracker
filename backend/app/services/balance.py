from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models.card import Card
from app.models.transaction import TransactionType
from app.repositories.card import CardRepository
from app.repositories.transaction import TransactionRepository
from app.repositories.transfer import TransferRepository


@dataclass(frozen=True)
class Drift:
    card_id: int
    label: str
    stored: int
    expected: int


def signed_amount(transaction_type: str, amount: int) -> int:
    return amount if transaction_type == TransactionType.INCOME else -amount


class BalanceService:
    def __init__(self, session: Session, user_id: int):
        self.cards = CardRepository(session, user_id)
        self.transactions = TransactionRepository(session, user_id)
        self.transfers = TransferRepository(session, user_id)

    def apply_transfer(self, source: Card, target: Card, amount_out: int, amount_in: int) -> None:
        self.cards.adjust_amount(source, -amount_out)
        self.cards.adjust_amount(target, amount_in)

    def reverse_transfer(self, source: Card, target: Card, amount_out: int, amount_in: int) -> None:
        self.apply_transfer(source, target, -amount_out, -amount_in)

    def apply(self, card: Card, transaction_type: str, amount: int) -> None:
        self.cards.adjust_amount(card, signed_amount(transaction_type, amount))

    def reverse(self, card: Card, transaction_type: str, amount: int) -> None:
        self.cards.adjust_amount(card, -signed_amount(transaction_type, amount))

    def _drifting(self) -> list[tuple[Card, Drift]]:
        sums = self.transactions.signed_sums()
        moved = self.transfers.net_sums()
        entries = [
            (card, Drift(card.id, card.label, card.amount, card.opening_balance + sums.get(card.id, 0) + moved.get(card.id, 0)))
            for card in self.cards.list_any()
        ]
        return [(card, entry) for card, entry in entries if entry.stored != entry.expected]

    def drift(self) -> list[Drift]:
        return [entry for _, entry in self._drifting()]

    def repair(self) -> list[Drift]:
        drifting = self._drifting()
        for card, entry in drifting:
            self.cards.adjust_amount(card, entry.expected - entry.stored)
        return [entry for _, entry in drifting]
