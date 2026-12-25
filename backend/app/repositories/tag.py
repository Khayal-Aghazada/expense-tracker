from sqlalchemy import and_, delete, func, insert, select

from app.models.tag import Tag, TransactionTag
from app.models.transaction import Transaction
from app.repositories.base import BaseRepository
from app.schemas.tag import TagFilter

NAME_CHUNK = 500


def tagged_transaction_ids(user_id: int, tags: TagFilter):
    if not tags.tag_keys:
        return None
    statement = (
        select(TransactionTag.transaction_id)
        .join(Tag, Tag.id == TransactionTag.tag_id)
        .where(Tag.user_id == user_id, Tag.name_key.in_(tags.tag_keys))
    )
    if tags.tag_mode == "all":
        statement = statement.group_by(TransactionTag.transaction_id).having(func.count(TransactionTag.tag_id) == len(tags.tag_keys))
    return statement


class TagRepository(BaseRepository[Tag]):
    model = Tag

    def _own_ids(self):
        return select(Tag.id).where(Tag.user_id == self.user_id)

    def list_with_counts(self) -> list[tuple[Tag, int]]:
        live = and_(Transaction.id == TransactionTag.transaction_id, Transaction.user_id == self.user_id, Transaction.deleted_at.is_(None))
        statement = (
            select(Tag, func.count(Transaction.id))
            .outerjoin(TransactionTag, TransactionTag.tag_id == Tag.id)
            .outerjoin(Transaction, live)
            .where(Tag.user_id == self.user_id)
            .group_by(Tag.id)
            .order_by(Tag.name_key)
        )
        return [(row[0], row[1]) for row in self.session.execute(statement)]

    def find_by_keys(self, keys: set[str] | frozenset[str]) -> list[Tag]:
        return list(self.session.scalars(self._scoped().where(Tag.name_key.in_(keys))))

    def names_for(self, transaction_ids: list[int]) -> dict[int, list[str]]:
        names: dict[int, list[str]] = {}
        for start in range(0, len(transaction_ids), NAME_CHUNK):
            chunk = transaction_ids[start : start + NAME_CHUNK]
            statement = (
                select(TransactionTag.transaction_id, Tag.name)
                .join(Tag, Tag.id == TransactionTag.tag_id)
                .where(Tag.user_id == self.user_id, TransactionTag.transaction_id.in_(chunk))
                .order_by(Tag.name_key)
            )
            for transaction_id, name in self.session.execute(statement):
                names.setdefault(transaction_id, []).append(name)
        return names

    def replace_links(self, transaction_id: int, tag_ids: list[int]) -> None:
        self.session.execute(delete(TransactionTag).where(TransactionTag.transaction_id == transaction_id, TransactionTag.tag_id.in_(self._own_ids())))
        if tag_ids:
            self.session.execute(insert(TransactionTag), [{"transaction_id": transaction_id, "tag_id": tag_id} for tag_id in tag_ids])

    def delete_links(self, tag_id: int) -> None:
        self.session.execute(delete(TransactionTag).where(TransactionTag.tag_id == tag_id, TransactionTag.tag_id.in_(self._own_ids())))

    def move_links(self, source_id: int, target_id: int) -> None:
        already = select(TransactionTag.transaction_id).where(TransactionTag.tag_id == target_id)
        moving = select(TransactionTag.transaction_id, Tag.id).join(Tag, and_(Tag.id == target_id, Tag.user_id == self.user_id)).where(
            TransactionTag.tag_id == source_id, TransactionTag.transaction_id.not_in(already)
        )
        self.session.execute(insert(TransactionTag).from_select(["transaction_id", "tag_id"], moving))
