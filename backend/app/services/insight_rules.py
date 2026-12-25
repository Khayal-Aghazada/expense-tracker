from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.core.money import from_minor
from app.schemas.insight import InsightOut, InsightSeverity
from app.services.totals import change_percent, share_percent

MIN_CATEGORY_MINOR = 2000
MIN_CATEGORY_COUNT = 3
MIN_DAYS = 3
MIN_WEEKDAYS = 2
MIN_TOP_CATEGORIES = 2
GOOD_SAVINGS_PERCENT = 20
CHANGE_BONUS_CAP = 50
MAX_INSIGHTS = 6

Stats = dict[str, tuple[int, int]]
Candidate = tuple[int, InsightOut]


@dataclass(frozen=True)
class Biggest:
    category: str
    minor: int
    day: date


@dataclass(frozen=True)
class Snapshot:
    days_elapsed: int
    days_in_month: int
    current: Stats
    previous: Stats
    income: int
    biggest: Biggest | None
    spend_by_day: dict[date, int]

    @property
    def spent(self) -> int:
        return _total(self.current)


def _total(stats: Stats) -> int:
    return sum(minor for minor, _ in stats.values())


def _candidate(score: int, code: str, severity: InsightSeverity, **params: Decimal | int | str) -> Candidate:
    return score, InsightOut(code=code, severity=severity, params=params)


def _bonus(percent: Decimal) -> int:
    return int(min(abs(percent), CHANGE_BONUS_CAP))


def _qualifies(snapshot: Snapshot, category: str) -> bool:
    stats = (period.get(category, (0, 0)) for period in (snapshot.current, snapshot.previous))
    return any(minor >= MIN_CATEGORY_MINOR and count >= MIN_CATEGORY_COUNT for minor, count in stats)


def _category_deltas(snapshot: Snapshot) -> list[tuple[str, int, Decimal]]:
    deltas = []
    for category, (before, _) in snapshot.previous.items():
        after = snapshot.current.get(category, (0, 0))[0]
        if before > 0 and after != before and _qualifies(snapshot, category):
            deltas.append((category, after - before, change_percent(after, before)))
    return deltas


def biggest_expense(snapshot: Snapshot) -> Candidate | None:
    if snapshot.biggest is None:
        return None
    biggest = snapshot.biggest
    return _candidate(50, "biggest_expense", InsightSeverity.INFO, category=biggest.category, amount=from_minor(biggest.minor), date=biggest.day.isoformat())


def top_category(snapshot: Snapshot) -> Candidate | None:
    if len(snapshot.current) < MIN_TOP_CATEGORIES or snapshot.spent <= 0:
        return None
    category, (minor, _) = max(snapshot.current.items(), key=lambda item: (item[1][0], item[0]))
    return _candidate(55, "top_category", InsightSeverity.INFO, category=category, amount=from_minor(minor), percent=share_percent(minor, snapshot.spent))


def category_increase(snapshot: Snapshot) -> Candidate | None:
    rises = [item for item in _category_deltas(snapshot) if item[1] > 0]
    if not rises:
        return None
    category, delta, percent = max(rises, key=lambda item: (item[1], item[0]))
    return _candidate(90 + _bonus(percent), "category_increase", InsightSeverity.WARNING, category=category, amount=from_minor(delta), percent=percent)


def category_decrease(snapshot: Snapshot) -> Candidate | None:
    drops = [item for item in _category_deltas(snapshot) if item[1] < 0]
    if not drops:
        return None
    category, delta, percent = min(drops, key=lambda item: (item[1], item[0]))
    return _candidate(70 + _bonus(percent), "category_decrease", InsightSeverity.GOOD, category=category, amount=from_minor(-delta), percent=abs(percent))


def total_change(snapshot: Snapshot) -> Candidate | None:
    current, previous = snapshot.spent, _total(snapshot.previous)
    if current <= 0 or previous <= 0 or current == previous:
        return None
    percent = change_percent(current, previous)
    rising = current > previous
    return _candidate(
        85 + _bonus(percent),
        "total_up" if rising else "total_down",
        InsightSeverity.WARNING if rising else InsightSeverity.GOOD,
        percent=abs(percent),
        amount=from_minor(abs(current - previous)),
        current=from_minor(current),
        previous=from_minor(previous),
    )


def savings_rate(snapshot: Snapshot) -> Candidate | None:
    if snapshot.income <= 0:
        return None
    net = snapshot.income - snapshot.spent
    percent = share_percent(net, snapshot.income)
    severity = InsightSeverity.WARNING if net < 0 else InsightSeverity.GOOD if percent >= GOOD_SAVINGS_PERCENT else InsightSeverity.INFO
    return _candidate(80 if net < 0 else 65, "savings_rate", severity, percent=percent, net=from_minor(net), income=from_minor(snapshot.income))


def daily_average(snapshot: Snapshot) -> Candidate | None:
    if snapshot.days_elapsed < MIN_DAYS or snapshot.spent <= 0:
        return None
    return _candidate(
        60,
        "daily_average",
        InsightSeverity.INFO,
        average=from_minor(snapshot.spent // snapshot.days_elapsed),
        projected=from_minor(snapshot.spent * snapshot.days_in_month // snapshot.days_elapsed),
    )


def busiest_weekday(snapshot: Snapshot) -> Candidate | None:
    totals: Counter = Counter()
    for day, minor in snapshot.spend_by_day.items():
        totals[day.weekday()] += minor
    if len(totals) < MIN_WEEKDAYS:
        return None
    weekday, minor = max(totals.items(), key=lambda item: (item[1], -item[0]))
    return _candidate(30, "busiest_weekday", InsightSeverity.INFO, weekday=weekday, amount=from_minor(minor))


def no_spend_days(snapshot: Snapshot) -> Candidate | None:
    free = snapshot.days_elapsed - len(snapshot.spend_by_day)
    if snapshot.days_elapsed < MIN_DAYS or not snapshot.spend_by_day or free <= 0:
        return None
    return _candidate(40, "no_spend_days", InsightSeverity.GOOD, count=free, days=snapshot.days_elapsed)


RULES: tuple[Callable[[Snapshot], Candidate | None], ...] = (
    biggest_expense,
    top_category,
    category_increase,
    category_decrease,
    total_change,
    savings_rate,
    daily_average,
    busiest_weekday,
    no_spend_days,
)


def rank(snapshot: Snapshot) -> list[InsightOut]:
    candidates = [candidate for candidate in (rule(snapshot) for rule in RULES) if candidate is not None]
    candidates.sort(key=lambda candidate: -candidate[0])
    return [insight for _, insight in candidates[:MAX_INSIGHTS]]
