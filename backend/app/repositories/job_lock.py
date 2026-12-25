from datetime import datetime

from sqlalchemy import update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from app.models.job_lock import JobLock


class JobLockRepository:
    def __init__(self, session: Session):
        self.session = session

    def acquire(self, name: str, owner: str, now: datetime, until: datetime) -> bool:
        self.session.execute(insert(JobLock).values(name=name).on_conflict_do_nothing())
        claim = (
            update(JobLock)
            .where(JobLock.name == name, (JobLock.locked_until.is_(None)) | (JobLock.locked_until < now))
            .values(owner=owner, locked_until=until)
        )
        claimed = self.session.execute(claim).rowcount == 1
        self.session.commit()
        return claimed

    def last_period(self, name: str) -> str | None:
        lock = self.session.get(JobLock, name)
        return None if lock is None else lock.last_period

    def release(self, name: str, owner: str, period: str | None) -> None:
        lock = self.session.get(JobLock, name)
        if lock is None or lock.owner != owner:
            return
        lock.owner = None
        lock.locked_until = None
        if period is not None:
            lock.last_period = period
        self.session.commit()
