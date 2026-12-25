from datetime import date

from sqlalchemy import delete, select

from app.models.reminder_log import ReminderLog
from app.repositories.base import BaseRepository


class ReminderLogRepository(BaseRepository[ReminderLog]):
    model = ReminderLog

    def exists(self, kind: str, day: date) -> bool:
        query = self._scoped().where(ReminderLog.kind == kind, ReminderLog.day == day)
        return self.session.scalar(query) is not None

    def record(self, kind: str, day: date) -> None:
        if not self.exists(kind, day):
            self.add(ReminderLog(kind=kind, day=day))

    def clear_prefix(self, prefix: str) -> None:
        self.session.execute(delete(ReminderLog).where(ReminderLog.user_id == self.user_id, ReminderLog.kind.like(f"{prefix}%")))
