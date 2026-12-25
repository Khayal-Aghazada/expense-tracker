from datetime import datetime, timedelta

from app.core.security import hash_token
from app.core.timeutil import utc_now

RATE_LIMIT_MAX = 10
RATE_LIMIT_WINDOW = timedelta(seconds=60)


class RateLimiter:
    def __init__(self, repository, limit: int = RATE_LIMIT_MAX, window: timedelta = RATE_LIMIT_WINDOW):
        self.repository = repository
        self.limit = limit
        self.window = window

    @staticmethod
    def keys(scope: str, ip: str | None, account: str | None) -> list[str]:
        keys = [f"{scope}:ip:{ip or '-'}"]
        if account:
            keys.append(f"{scope}:acct:{hash_token(account)}")
        return keys

    def hit(self, scope: str, ip: str | None, account: str | None = None, now: datetime | None = None) -> bool:
        now = now or utc_now()
        counts = [self.repository.hit(key, now, self.window) for key in self.keys(scope, ip, account)]
        return any(count > self.limit for count in counts)
