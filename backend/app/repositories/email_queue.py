from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.email_queue import EmailQueueItem, EmailStatus


class EmailQueueRepository:
    def __init__(self, session: Session):
        self.session = session

    def add(self, item: EmailQueueItem) -> EmailQueueItem:
        self.session.add(item)
        self.session.flush()
        return item

    def pending(self, limit: int) -> list[EmailQueueItem]:
        query = select(EmailQueueItem).where(EmailQueueItem.status == EmailStatus.PENDING.value).order_by(EmailQueueItem.id).limit(limit)
        return list(self.session.scalars(query))
