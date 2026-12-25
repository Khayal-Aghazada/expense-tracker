from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.core.timeutil import from_storage
from app.models.rate_limit import RateLimitEntry


class RateLimitRepository:
    def __init__(self, session: Session):
        self.session = session

    def hit(self, key: str, now: datetime, window: timedelta) -> int:
        entry = self.session.get(RateLimitEntry, key)
        if entry is None:
            entry = RateLimitEntry(key=key, window_start=now, count=0)
            self.session.add(entry)
        elif from_storage(entry.window_start) + window <= now:
            entry.window_start = now
            entry.count = 0
        entry.count += 1
        self.session.flush()
        return entry.count
