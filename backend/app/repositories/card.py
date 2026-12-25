from sqlalchemy import func, select, update

from app.models.card import Card
from app.repositories.soft_delete import SoftDeleteRepository


class CardRepository(SoftDeleteRepository[Card]):
    model = Card

    def list_active(self) -> list[Card]:
        return list(self.session.scalars(self._scoped().order_by(Card.position, Card.id)))

    def list_any(self) -> list[Card]:
        return list(self.session.scalars(self._scoped_any().order_by(Card.id)))

    def balance_totals(self) -> list[tuple[str, int]]:
        query = select(Card.currency, func.sum(Card.amount)).where(Card.user_id == self.user_id, Card.deleted_at.is_(None)).group_by(Card.currency)
        return [tuple(row) for row in self.session.execute(query)]

    def next_position(self) -> int:
        highest = self.session.scalar(select(func.max(Card.position)).where(Card.user_id == self.user_id, Card.deleted_at.is_(None)))
        return 0 if highest is None else highest + 1

    def adjust_amount(self, card: Card, delta: int) -> None:
        statement = update(Card).where(Card.id == card.id, Card.user_id == self.user_id).values(amount=Card.amount + delta)
        self.session.execute(statement.execution_options(synchronize_session=False))
        self.session.refresh(card)
