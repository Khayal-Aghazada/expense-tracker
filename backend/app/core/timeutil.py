from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

VIENNA = ZoneInfo("Europe/Vienna")
MAX_MONTH_DAYS = 31


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def to_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        value = value.replace(tzinfo=VIENNA)
    return value.astimezone(timezone.utc)


def from_storage(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def to_vienna(value: datetime) -> datetime:
    return from_storage(value).astimezone(VIENNA)


def vienna_today():
    return utc_now().astimezone(VIENNA).date()


def vienna_day_start(day: date) -> datetime:
    return to_utc(datetime.combine(day, time.min))


def vienna_month_bounds(day: date) -> tuple[datetime, datetime]:
    first = day.replace(day=1)
    following = (first + timedelta(days=MAX_MONTH_DAYS)).replace(day=1)
    return vienna_day_start(first), vienna_day_start(following)


def vienna_bounds(date_from: date | None, date_to: date | None) -> tuple[datetime | None, datetime | None]:
    start = None if date_from is None else vienna_day_start(date_from)
    end = None if date_to is None else vienna_day_start(date_to + timedelta(days=1))
    return start, end
