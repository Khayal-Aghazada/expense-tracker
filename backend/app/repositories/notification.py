from datetime import datetime

from sqlalchemy import delete, func, or_, select, update

from app.models.notification import Notification
from app.repositories.base import BaseRepository


class NotificationRepository(BaseRepository[Notification]):
    model = Notification

    def _visible(self):
        return self._scoped().where(Notification.resolved_at.is_(None), Notification.dismissed_at.is_(None))

    def list_visible(self, offset: int, limit: int) -> list[Notification]:
        query = self._visible().order_by(Notification.created_at.desc(), Notification.id.desc()).offset(offset).limit(limit)
        return list(self.session.scalars(query))

    def unread_count(self) -> int:
        return self.session.scalar(select(func.count()).select_from(self._visible().where(Notification.read_at.is_(None)).subquery()))

    def list_all(self) -> list[Notification]:
        return list(self.session.scalars(self._scoped()))

    def add_all(self, entities: list[Notification]) -> None:
        for entity in entities:
            entity.user_id = self.user_id
        self.session.add_all(entities)
        self.session.flush()

    def mark_all_read(self, now: datetime) -> None:
        self._update_visible(Notification.read_at.is_(None), read_at=now)

    def dismiss_all(self, now: datetime) -> None:
        self._update_visible(Notification.dismissed_at.is_(None), dismissed_at=now)

    def delete_for_entity(self, entity_type: str, entity_id: int) -> None:
        statement = delete(Notification).where(
            Notification.user_id == self.user_id, Notification.entity_type == entity_type, Notification.entity_id == entity_id
        )
        self.session.execute(statement.execution_options(synchronize_session=False))

    def purge(self, before: datetime) -> None:
        stale = or_(Notification.resolved_at < before, Notification.dismissed_at < before)
        statement = delete(Notification).where(Notification.user_id == self.user_id, stale)
        self.session.execute(statement.execution_options(synchronize_session=False))

    def _update_visible(self, condition, **values) -> None:
        statement = update(Notification).where(
            Notification.user_id == self.user_id, Notification.resolved_at.is_(None), Notification.dismissed_at.is_(None), condition
        )
        self.session.execute(statement.values(**values).execution_options(synchronize_session=False))
