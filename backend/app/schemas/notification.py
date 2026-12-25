from datetime import datetime

from fastapi import Query

from app.schemas.base import ORMModel

MAX_NOTIFICATIONS = 50


class NotificationOut(ORMModel):
    id: int
    kind: str
    entity_type: str
    entity_id: int
    severity: str
    params: dict
    created_at: datetime
    read_at: datetime | None


class NotificationListOut(ORMModel):
    items: list[NotificationOut]
    unread_count: int


class NotificationPage:
    def __init__(self, offset: int = Query(0, ge=0), limit: int = Query(MAX_NOTIFICATIONS, ge=1, le=MAX_NOTIFICATIONS)):
        self.offset = offset
        self.limit = limit
