from sqlalchemy.orm import Session

from app.core.crypto import Cipher
from app.core.errors import BadRequestError
from app.core.money import from_minor, to_minor
from app.core.timeutil import utc_now
from app.models.card import Card
from app.repositories.card import CardRepository
from app.schemas.card import CardCreate, CardOut, DriftOut
from app.services.balance import BalanceService

GROUP_SIZE = 4
MASK_PREFIX = "**** "


def group_number(number: str) -> str:
    return " ".join(number[index : index + GROUP_SIZE] for index in range(0, len(number), GROUP_SIZE))


def mask_number(number: str) -> str:
    return MASK_PREFIX + number[-GROUP_SIZE:]


class CardService:
    def __init__(self, session: Session, cipher: Cipher, user_id: int):
        self.session = session
        self.cipher = cipher
        self.cards = CardRepository(session, user_id)
        self.balances = BalanceService(session, user_id)

    def list_all(self) -> list[CardOut]:
        return [self._present(card) for card in self.cards.list_active()]

    def create(self, payload: CardCreate) -> CardOut:
        opening = to_minor(payload.amount)
        card = self.cards.add(
            Card(
                label=payload.label,
                number=self._seal(payload.number),
                amount=opening,
                opening_balance=opening,
                currency=payload.currency.value,
                position=self.cards.next_position(),
            )
        )
        self.session.commit()
        return self._present(card)

    def update(self, card_id: int, changes: dict) -> CardOut:
        card = self.cards.get(card_id)
        if "label" in changes:
            card.label = changes["label"]
        if "number" in changes:
            card.number = self._seal(changes["number"])
        if "amount" in changes:
            self._set_amount(card, to_minor(changes["amount"]))
        self.session.commit()
        return self._present(card)

    def delete(self, card_id: int) -> None:
        self.cards.get(card_id).deleted_at = utc_now()
        self.session.commit()

    def reorder(self, ids: list[int]) -> list[CardOut]:
        cards = {card.id: card for card in self.cards.list_active()}
        if len(set(ids)) != len(ids) or set(ids) != set(cards):
            raise BadRequestError()
        for position, card_id in enumerate(ids):
            cards[card_id].position = position
        self.session.commit()
        return self.list_all()

    def reveal_number(self, card_id: int) -> str | None:
        number = self._open(self.cards.get(card_id).number)
        return None if number is None else group_number(number)

    def drift(self) -> list[DriftOut]:
        return [
            DriftOut(card_id=entry.card_id, label=entry.label, stored=from_minor(entry.stored), expected=from_minor(entry.expected))
            for entry in self.balances.drift()
        ]

    def _set_amount(self, card: Card, amount: int) -> None:
        delta = amount - card.amount
        self.cards.adjust_amount(card, delta)
        card.opening_balance += delta

    def _seal(self, number: str | None) -> str | None:
        return None if number is None else self.cipher.encrypt(number)

    def _open(self, token: str | None) -> str | None:
        return None if token is None else self.cipher.decrypt(token)

    def _present(self, card: Card) -> CardOut:
        number = self._open(card.number)
        return CardOut(
            id=card.id,
            label=card.label,
            number_masked=None if number is None else mask_number(number),
            amount=from_minor(card.amount),
            currency=card.currency,
            position=card.position,
        )
