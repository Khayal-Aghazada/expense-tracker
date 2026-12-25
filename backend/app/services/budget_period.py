from calendar import monthrange
from datetime import date, datetime, timedelta

from app.core.timeutil import vienna_day_start
from app.models.budget import BudgetPeriod

WEEK_LAST_OFFSET = 6


def period_dates(period: str, today: date) -> tuple[date, date]:
    if period == BudgetPeriod.WEEKLY:
        start = today - timedelta(days=today.weekday())
        return start, start + timedelta(days=WEEK_LAST_OFFSET)
    return today.replace(day=1), today.replace(day=monthrange(today.year, today.month)[1])


def period_window(start: date, end: date) -> tuple[datetime, datetime]:
    return vienna_day_start(start), vienna_day_start(end + timedelta(days=1))
