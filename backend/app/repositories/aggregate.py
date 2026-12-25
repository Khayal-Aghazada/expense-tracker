from datetime import datetime, timezone

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.core.timeutil import VIENNA
from app.models.card import Card
from app.models.transaction import Transaction, TransactionType
from app.repositories.tag import tagged_transaction_ids
from app.schemas.tag import TagFilter

HOUR_FORMAT = "%Y-%m-%dT%H"


def vienna_hour(bucket: str) -> datetime:
    return datetime.strptime(bucket, HOUR_FORMAT).replace(tzinfo=timezone.utc).astimezone(VIENNA)


class AggregateRepository:
    def __init__(self, session: Session, user_id: int):
        self.session = session
        self.user_id = user_id

    def _scope(self, statement, start: datetime | None, end: datetime | None, tags: TagFilter | None = None):
        statement = statement.join(Card, and_(Card.id == Transaction.card_id, Card.user_id == self.user_id)).where(
            Transaction.user_id == self.user_id, Transaction.deleted_at.is_(None)
        )
        if start is not None:
            statement = statement.where(Transaction.occurred_at >= start)
        if end is not None:
            statement = statement.where(Transaction.occurred_at < end)
        tagged = None if tags is None else tagged_transaction_ids(self.user_id, tags)
        if tagged is not None:
            statement = statement.where(Transaction.id.in_(tagged))
        return statement

    def totals(self, start: datetime | None, end: datetime | None, tags: TagFilter | None = None) -> list[tuple[str, str, int]]:
        statement = select(Card.currency, Transaction.type, func.sum(Transaction.amount)).select_from(Transaction)
        statement = self._scope(statement, start, end, tags).group_by(Card.currency, Transaction.type)
        return [tuple(row) for row in self.session.execute(statement)]

    def by_category(self, start: datetime | None, end: datetime | None, tags: TagFilter | None = None) -> list[tuple[str, str, str, int]]:
        statement = select(Card.currency, Transaction.type, Transaction.category, func.sum(Transaction.amount)).select_from(Transaction)
        statement = self._scope(statement, start, end, tags).group_by(Card.currency, Transaction.type, Transaction.category)
        return [tuple(row) for row in self.session.execute(statement)]

    def expenses_by_category(self, start: datetime, end: datetime) -> list[tuple[str, str, int]]:
        statement = select(Card.currency, Transaction.category, func.sum(Transaction.amount)).select_from(Transaction)
        statement = self._scope(statement, start, end).where(Transaction.type == TransactionType.EXPENSE.value)
        statement = statement.group_by(Card.currency, Transaction.category)
        return [tuple(row) for row in self.session.execute(statement)]

    def expense_stats(self, start: datetime, end: datetime) -> list[tuple[str, str, int, int]]:
        statement = select(Card.currency, Transaction.category, func.sum(Transaction.amount), func.count(Transaction.id)).select_from(Transaction)
        statement = self._scope(statement, start, end).where(Transaction.type == TransactionType.EXPENSE.value)
        statement = statement.group_by(Card.currency, Transaction.category)
        return [tuple(row) for row in self.session.execute(statement)]

    def by_hour(self, start: datetime | None, end: datetime | None, tags: TagFilter | None = None) -> list[tuple[str, str, str, int]]:
        bucket = func.strftime(HOUR_FORMAT, Transaction.occurred_at)
        statement = select(bucket, Card.currency, Transaction.type, func.sum(Transaction.amount)).select_from(Transaction)
        statement = self._scope(statement, start, end, tags).group_by(bucket, Card.currency, Transaction.type)
        return [tuple(row) for row in self.session.execute(statement)]

    def top(self, kind: str, currency: str, start: datetime | None, end: datetime | None, limit: int, tags: TagFilter | None = None) -> list[tuple[Transaction, Card]]:
        statement = self._scope(select(Transaction, Card).select_from(Transaction), start, end, tags)
        statement = statement.where(Transaction.type == kind, Card.currency == currency)
        statement = statement.order_by(Transaction.amount.desc(), Transaction.id.desc()).limit(limit)
        return [(row[0], row[1]) for row in self.session.execute(statement)]
