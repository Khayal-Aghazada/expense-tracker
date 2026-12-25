from app.core.errors import NotFoundError
from app.repositories.base import BaseRepository, ModelT


class SoftDeleteRepository(BaseRepository[ModelT]):
    def _scoped_any(self):
        return super()._scoped()

    def _scoped(self):
        return self._scoped_any().where(self.model.deleted_at.is_(None))

    def get_any(self, object_id: int) -> ModelT:
        entity = self.session.scalar(self._scoped_any().where(self.model.id == object_id))
        if entity is None:
            raise NotFoundError()
        return entity
