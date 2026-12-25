from sqlalchemy.orm import Session

from app.models.audit import AuditLog
from app.repositories.base import BaseRepository
from app.schemas.base import MAX_PAGE_SIZE


class AuditRepository(BaseRepository[AuditLog]):
    model = AuditLog

    def record(self, event: str, ip: str | None) -> AuditLog:
        return self.add(AuditLog(event=event, ip=ip))

    def recent(self, offset: int, limit: int) -> list[AuditLog]:
        query = self._scoped().order_by(AuditLog.id.desc()).offset(max(offset, 0)).limit(min(max(limit, 1), MAX_PAGE_SIZE))
        return list(self.session.scalars(query))


class AnonymousAuditRepository:
    def __init__(self, session: Session):
        self.session = session

    def record(self, event: str, ip: str | None) -> AuditLog:
        entry = AuditLog(user_id=None, event=event, ip=ip)
        self.session.add(entry)
        self.session.flush()
        return entry
