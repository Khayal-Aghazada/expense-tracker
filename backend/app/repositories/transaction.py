from datetime import date, datetime, time, timedelta

from sqlalchemy import and_, case, func, or_, select

from app.core.timeutil import to_utc
from app.models.card import Card
from app.models.transaction import Transaction, TransactionType
from app.repositories.soft_delete import SoftDeleteRepository
from app.repositories.tag import tagged_transaction_ids
from app.schemas.transaction import TransactionFilter, TransactionQuery

SORT_COLUMNS = {
    "occurred_at": Transaction.occurred_at,
    "amount": Transaction.amount,
    "category": Transaction.category,
    "type": Transaction.type,
    "card": Card.label,
}


def _day_start(day: date) -> datetime:
    return to_utc(datetime.combine(day, time.min))


def _like_pattern(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


class TransactionRepository(SoftDeleteRepository[Transaction]):
    model = Transaction

    def _with_card(self):
        join = and_(Card.id == Transaction.card_id, Card.user_id == self.user_id)
        return select(Transaction, Card).join(Card, join).where(Transaction.user_id == self.user_id, Transaction.deleted_at.is_(None))

    def find_with_card(self, transaction_id: int) -> tuple[Transaction, Card] | None:
        row = self.session.execute(self._with_card().where(Transaction.id == transaction_id)).first()
        return None if row is None else (row[0], row[1])

    def _filtered(self, query: TransactionFilter):
        statement = self._with_card()
        if query.date_from:
            statement = statement.where(Transaction.occurred_at >= _day_start(query.date_from))
        if query.date_to:
            statement = statement.where(Transaction.occurred_at < _day_start(query.date_to + timedelta(days=1)))
        if query.type:
            statement = statement.where(Transaction.type == query.type.value)
        if query.category:
            statement = statement.where(Transaction.category == query.category)
        if query.card_id:
            statement = statement.where(Transaction.card_id == query.card_id)
        tagged = tagged_transaction_ids(self.user_id, query)
        if tagged is not None:
            statement = statement.where(Transaction.id.in_(tagged))
        if query.search:
            pattern = _like_pattern(query.search)
            statement = statement.where(or_(Transaction.category.ilike(pattern, escape="\\"), Card.label.ilike(pattern, escape="\\")))
        column = SORT_COLUMNS[query.sort_by]
        ordering = column.asc() if query.sort_dir == "asc" else column.desc()
        return statement.order_by(ordering, Transaction.id.desc())

    def _rows(self, statement) -> list[tuple[Transaction, Card]]:
        return [(row[0], row[1]) for row in self.session.execute(statement)]

    def search(self, query: TransactionQuery) -> list[tuple[Transaction, Card]]:
        return self._rows(self._filtered(query).offset(query.offset).limit(query.limit))

    def search_all(self, query: TransactionFilter) -> list[tuple[Transaction, Card]]:
        return self._rows(self._filtered(query))

    def undismissed_expenses_since(self, since: datetime) -> list[tuple[Transaction, Card]]:
        statement = self._with_card().where(
            Transaction.type == TransactionType.EXPENSE.value, Transaction.occurred_at >= since, Transaction.flags_dismissed.is_(False)
        )
        return self._rows(statement)

    def between(self, start: datetime, end: datetime) -> list[Transaction]:
        query = self._scoped().where(Transaction.occurred_at >= start, Transaction.occurred_at < end)
        return list(self.session.scalars(query))

    def get_many(self, ids: list[int]) -> list[Transaction]:
        return list(self.session.scalars(self._scoped().where(Transaction.id.in_(ids))))

    def get_deleted_since(self, ids: list[int], cutoff: datetime) -> list[Transaction]:
        query = self._scoped_any().where(Transaction.id.in_(ids), Transaction.deleted_at.is_not(None), Transaction.deleted_at >= cutoff)
        return list(self.session.scalars(query))

    def signed_sums(self) -> dict[int, int]:
        signed = case((Transaction.type == TransactionType.INCOME.value, Transaction.amount), else_=-Transaction.amount)
        query = (
            select(Transaction.card_id, func.sum(signed))
            .where(Transaction.user_id == self.user_id, Transaction.deleted_at.is_(None))
            .group_by(Transaction.card_id)
        )
        return {card_id: total for card_id, total in self.session.execute(query)}
