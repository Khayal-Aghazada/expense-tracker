from collections.abc import Sequence
from typing import Generic, TypeVar

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.schemas.base import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE

ModelT = TypeVar("ModelT")


def like_pattern(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


class BaseRepository(Generic[ModelT]):
    model: type[ModelT]

    def __init__(self, session: Session, user_id: int):
        self.session = session
        self.user_id = user_id

    def _scoped(self):
        return select(self.model).where(self.model.user_id == self.user_id)

    def find(self, object_id: int) -> ModelT | None:
        return self.session.scalar(self._scoped().where(self.model.id == object_id))

    def get(self, object_id: int) -> ModelT:
        entity = self.find(object_id)
        if entity is None:
            raise NotFoundError()
        return entity

    def list(self, offset: int = 0, limit: int = DEFAULT_PAGE_SIZE) -> list[ModelT]:
        query = self._scoped().order_by(self.model.id).offset(max(offset, 0)).limit(min(max(limit, 1), MAX_PAGE_SIZE))
        return list(self.session.scalars(query))

    def count(self) -> int:
        return self.session.scalar(select(func.count()).select_from(self._scoped().subquery()))

    def add(self, entity: ModelT) -> ModelT:
        entity.user_id = self.user_id
        self.session.add(entity)
        self.session.flush()
        return entity

    def add_many(self, entities: Sequence[ModelT]) -> Sequence[ModelT]:
        for entity in entities:
            entity.user_id = self.user_id
        self.session.add_all(entities)
        self.session.flush()
        return entities

    def delete(self, entity: ModelT) -> None:
        self.session.delete(self.get(entity.id))
        self.session.flush()
