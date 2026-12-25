from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import DateTime, Integer, String, and_, case, literal, or_, select, union_all
from sqlalchemy.orm import Session

from app.core.timeutil import from_storage, to_vienna, vienna_bounds
from app.models.card import Card
from app.models.transaction import Transaction, TransactionType

CHUNK = 100
BULK_THRESHOLD = 100
NO_ID = 0
MOMENT = DateTime(timezone=True)
DUPLICATE_COLUMNS = {
    "k": Integer,
    "amount": Integer,
    "card_id": Integer,
    "category": String,
    "near_from": MOMENT,
    "near_to": MOMENT,
    "day_from": MOMENT,
    "day_to": MOMENT,
    "xid": Integer,
}


@dataclass(frozen=True)
class Probe:
    key: int
    amount: int
    card_id: int
    category: str
    occurred_at: datetime
    exclude_id: int


@dataclass
class Series:
    moments: list[datetime]
    ids: list[int]
    values: list[float]


@dataclass(frozen=True)
class HistoryStat:
    count: int
    median: float
    mad: float


def _chunks(items: list[Probe]):
    for index in range(0, len(items), CHUNK):
        yield items[index : index + CHUNK]


def _targets(columns: dict, rows: list[tuple]):
    selects = [select(*(literal(value, kind).label(name) for (name, kind), value in zip(columns.items(), row))) for row in rows]
    return union_all(*selects).subquery("targets")


def _middle(ordered: list[float]) -> float:
    half, odd = divmod(len(ordered), 2)
    return ordered[half] if odd else (ordered[half - 1] + ordered[half]) / 2


def _stat(series: Series | None, probe: Probe, lookback: timedelta) -> HistoryStat | None:
    if series is None:
        return None
    start, end = bisect_left(series.moments, probe.occurred_at - lookback), bisect_left(series.moments, probe.occurred_at)
    values = series.values[start:end]
    if probe.exclude_id in series.ids[start:end]:
        values.pop(series.ids[start:end].index(probe.exclude_id))
    if not values:
        return None
    values.sort()
    middle = _middle(values)
    deviations = sorted(map(abs, map(middle.__rsub__, values)))
    return HistoryStat(len(values), middle, _middle(deviations))


class AnomalyRepository:
    def __init__(self, session: Session, user_id: int):
        self.session = session
        self.user_id = user_id

    def history_stats(self, probes: list[Probe], lookback: timedelta, factors: dict[str, float]) -> dict[int, HistoryStat]:
        if not probes:
            return {}
        series = self._series(probes, lookback, factors)
        stats = ((probe.key, _stat(series.get(probe.category), probe, lookback)) for probe in probes)
        return {key: stat for key, stat in stats if stat is not None}

    def duplicate_candidates(self, probes: list[Probe], window: timedelta) -> dict[int, list[Transaction]]:
        if len(probes) > BULK_THRESHOLD:
            return self._bulk_duplicates(probes, window)
        found: dict[int, list[Transaction]] = defaultdict(list)
        for chunk in _chunks(probes):
            targets = _targets(DUPLICATE_COLUMNS, [self._duplicate_row(p, window) for p in chunk])
            near = and_(Transaction.card_id == targets.c.card_id, Transaction.occurred_at.between(targets.c.near_from, targets.c.near_to))
            same_day = and_(Transaction.occurred_at >= targets.c.day_from, Transaction.occurred_at < targets.c.day_to)
            match = and_(
                Transaction.user_id == self.user_id,
                Transaction.deleted_at.is_(None),
                Transaction.type == TransactionType.EXPENSE.value,
                Transaction.amount == targets.c.amount,
                Transaction.category == targets.c.category,
                Transaction.id != targets.c.xid,
                or_(near, same_day),
            )
            for key, transaction in self.session.execute(select(targets.c.k, Transaction).select_from(targets).join(Transaction, match)):
                found[key].append(transaction)
        return found

    def _bulk_duplicates(self, probes: list[Probe], window: timedelta) -> dict[int, list[Transaction]]:
        rows = [(probe, self._duplicate_row(probe, window)) for probe in probes]
        start = min(min(row[4], row[6]) for _, row in rows)
        end = max(max(row[5], row[7]) for _, row in rows)
        query = select(Transaction).where(
            Transaction.user_id == self.user_id,
            Transaction.deleted_at.is_(None),
            Transaction.type == TransactionType.EXPENSE.value,
            Transaction.occurred_at >= start,
            Transaction.occurred_at <= end,
        )
        by_signature: dict[tuple[int, str], list[Transaction]] = defaultdict(list)
        for transaction in self.session.scalars(query):
            by_signature[(transaction.amount, transaction.category)].append(transaction)
        found: dict[int, list[Transaction]] = defaultdict(list)
        for probe, (_, _, card_id, _, near_from, near_to, day_from, day_to, exclude_id) in rows:
            for candidate in by_signature.get((probe.amount, probe.category), []):
                moment = from_storage(candidate.occurred_at)
                near = candidate.card_id == card_id and near_from <= moment <= near_to
                if candidate.id != exclude_id and (near or day_from <= moment < day_to):
                    found[probe.key].append(candidate)
        return found

    def _series(self, probes: list[Probe], lookback: timedelta, factors: dict[str, float]) -> dict[str, Series]:
        bounds: dict[str, tuple[datetime, datetime]] = {}
        for probe in probes:
            start, end = bounds.get(probe.category, (probe.occurred_at - lookback, probe.occurred_at))
            bounds[probe.category] = (min(start, probe.occurred_at - lookback), max(end, probe.occurred_at))
        within = or_(
            *(and_(Transaction.category == category, Transaction.occurred_at >= start, Transaction.occurred_at < end) for category, (start, end) in bounds.items())
        )
        factor = case(factors, value=Card.currency, else_=1.0)
        query = (
            select(Transaction.category, Transaction.occurred_at, Transaction.id, Transaction.amount * factor)
            .join(Card, and_(Card.id == Transaction.card_id, Card.user_id == self.user_id))
            .where(Transaction.user_id == self.user_id, Transaction.deleted_at.is_(None), Transaction.type == TransactionType.EXPENSE.value, within)
            .order_by(Transaction.occurred_at)
        )
        series: dict[str, Series] = {}
        for category, occurred_at, sample_id, value in self.session.execute(query):
            entry = series.setdefault(category, Series([], [], []))
            entry.moments.append(from_storage(occurred_at))
            entry.ids.append(sample_id)
            entry.values.append(float(value))
        return series

    @staticmethod
    def _duplicate_row(probe: Probe, window: timedelta) -> tuple:
        day = to_vienna(probe.occurred_at).date()
        day_from, day_to = vienna_bounds(day, day)
        return (probe.key, probe.amount, probe.card_id, probe.category, probe.occurred_at - window, probe.occurred_at + window, day_from, day_to, probe.exclude_id)
