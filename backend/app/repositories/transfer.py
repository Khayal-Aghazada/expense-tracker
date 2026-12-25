from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import aliased

from app.core.timeutil import vienna_bounds
from app.models.card import Card
from app.models.transfer import Transfer
from app.repositories.soft_delete import SoftDeleteRepository
from app.schemas.transfer import TransferFilter, TransferQuery

SOURCE = aliased(Card)
TARGET = aliased(Card)


def _like_pattern(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


class TransferRepository(SoftDeleteRepository[Transfer]):
    model = Transfer

    def _with_cards(self):
        source_join = and_(SOURCE.id == Transfer.from_card_id, SOURCE.user_id == self.user_id)
        target_join = and_(TARGET.id == Transfer.to_card_id, TARGET.user_id == self.user_id)
        return (
            select(Transfer, SOURCE, TARGET)
            .join(SOURCE, source_join)
            .join(TARGET, target_join)
            .where(Transfer.user_id == self.user_id, Transfer.deleted_at.is_(None))
        )

    def _filtered(self, query: TransferFilter):
        statement = self._with_cards()
        start, end = vienna_bounds(query.date_from, query.date_to)
        if start:
            statement = statement.where(Transfer.occurred_at >= start)
        if end:
            statement = statement.where(Transfer.occurred_at < end)
        if query.card_id:
            statement = statement.where(or_(Transfer.from_card_id == query.card_id, Transfer.to_card_id == query.card_id))
        if query.search:
            pattern = _like_pattern(query.search)
            statement = statement.where(or_(SOURCE.label.ilike(pattern, escape="\\"), TARGET.label.ilike(pattern, escape="\\")))
        return statement.order_by(Transfer.occurred_at.desc(), Transfer.id.desc())

    def _rows(self, statement) -> list[tuple[Transfer, Card, Card]]:
        return [(row[0], row[1], row[2]) for row in self.session.execute(statement)]

    def find_with_cards(self, transfer_id: int) -> tuple[Transfer, Card, Card] | None:
        rows = self._rows(self._with_cards().where(Transfer.id == transfer_id))
        return rows[0] if rows else None

    def search(self, query: TransferQuery) -> list[tuple[Transfer, Card, Card]]:
        return self._rows(self._filtered(query).offset(query.offset).limit(query.limit))

    def search_all(self, query: TransferFilter) -> list[tuple[Transfer, Card, Card]]:
        return self._rows(self._filtered(query))

    def net_sums(self) -> dict[int, int]:
        sums: dict[int, int] = {}
        for column, sign in ((Transfer.from_card_id, -Transfer.amount_out), (Transfer.to_card_id, Transfer.amount_in)):
            query = select(column, func.sum(sign)).where(Transfer.user_id == self.user_id, Transfer.deleted_at.is_(None)).group_by(column)
            for card_id, total in self.session.execute(query):
                sums[card_id] = sums.get(card_id, 0) + total
        return sums
