from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.crypto import Cipher
from app.core.money import from_minor, to_minor
from app.core.timeutil import from_storage, to_utc, to_vienna, utc_now
from app.models.card import Card
from app.models.transaction import Transaction, TransactionType
from app.repositories.anomaly import NO_ID, AnomalyRepository, HistoryStat, Probe
from app.repositories.card import CardRepository
from app.repositories.transaction import TransactionRepository
from app.repositories.user import UserRepository
from app.schemas.anomaly import FlagKind, FlagOut
from app.schemas.transaction import TransactionCreate
from app.services.category import CategoryService
from app.services.currency import CurrencyService, RateSource

MIN_SAMPLES = 8
LOOKBACK = timedelta(days=180)
RECENT = timedelta(days=30)
DUPLICATE_WINDOW = timedelta(minutes=10)
MEDIAN_MULTIPLE = 3
SPREAD_MULTIPLE = 3
MAD_SCALE = 1.4826
FLOOR_MINOR = 2000
RATIO_EXPONENT = Decimal("0.01")
CHECK_KEY = 0


@dataclass(frozen=True)
class Subject:
    probe: Probe
    currency: str
    comment: str | None


class AnomalyService:
    def __init__(self, session: Session, cipher: Cipher, user_id: int):
        self.session = session
        self.cipher = cipher
        self.user_id = user_id
        self.anomalies = AnomalyRepository(session, user_id)
        self.transactions = TransactionRepository(session, user_id)
        self.cards = CardRepository(session, user_id)
        self.categories = CategoryService(session, user_id)
        self.currency = CurrencyService(session, user_id, RateSource())

    def check(self, payload: TransactionCreate, exclude_id: int | None) -> list[FlagOut]:
        card = self.cards.get(payload.card_id)
        category = self.categories.resolve(payload.type, payload.category)
        if payload.type != TransactionType.EXPENSE:
            return []
        probe = Probe(CHECK_KEY, to_minor(payload.amount), card.id, category, to_utc(payload.occurred_at), exclude_id or NO_ID)
        return self._evaluate([Subject(probe, card.currency, payload.comments)]).get(CHECK_KEY, [])

    def flags_for(self, rows: list[tuple[Transaction, Card]]) -> dict[int, list[FlagOut]]:
        subjects = [self._subject(transaction, card) for transaction, card in rows if transaction.type == TransactionType.EXPENSE.value and not transaction.flags_dismissed]
        return self._evaluate(subjects)

    def flagged_count(self) -> int:
        return len(self.flags_for(self.transactions.undismissed_expenses_since(utc_now() - RECENT)))

    def _subject(self, transaction: Transaction, card: Card) -> Subject:
        probe = Probe(transaction.id, transaction.amount, card.id, transaction.category, from_storage(transaction.occurred_at), transaction.id)
        comment = None if transaction.comments is None else self.cipher.decrypt(transaction.comments)
        return Subject(probe, card.currency, comment)

    def _evaluate(self, subjects: list[Subject]) -> dict[int, list[FlagOut]]:
        if not subjects:
            return {}
        preferred = UserRepository(self.session).get_by_id(self.user_id).preferred_currency
        convert = self.currency.converter(preferred)
        probes = [subject.probe for subject in subjects]
        amounts = {subject.probe.key: convert(subject.probe.amount, subject.currency) for subject in subjects}
        eligible = [probe for probe in probes if amounts[probe.key] > FLOOR_MINOR]
        stats = self.anomalies.history_stats(eligible, LOOKBACK, self.currency.factors(preferred))
        duplicates = self.anomalies.duplicate_candidates(probes, DUPLICATE_WINDOW)
        flags: dict[int, list[FlagOut]] = {}
        for subject in subjects:
            key = subject.probe.key
            amount = amounts[key]
            found = [flag for flag in (self._unusual(subject.probe, amount, stats.get(key), preferred), self._duplicate(subject, duplicates.get(key, []))) if flag]
            if found:
                flags[key] = found
        return flags

    @staticmethod
    def _unusual(probe: Probe, amount: int, stat: HistoryStat | None, preferred: str) -> FlagOut | None:
        if stat is None or stat.count < MIN_SAMPLES:
            return None
        threshold = max(MEDIAN_MULTIPLE * stat.median, stat.median + SPREAD_MULTIPLE * MAD_SCALE * stat.mad, FLOOR_MINOR)
        if amount <= threshold:
            return None
        ratio = (Decimal(amount) / Decimal(stat.median)).quantize(RATIO_EXPONENT)
        return FlagOut(kind=FlagKind.UNUSUAL_AMOUNT, category=probe.category, currency=preferred, median=from_minor(round(stat.median)), ratio=ratio)

    def _duplicate(self, subject: Subject, candidates: list[Transaction]) -> FlagOut | None:
        matches = [candidate for candidate in candidates if self._is_duplicate(subject, candidate)]
        if not matches:
            return None
        nearest = min(matches, key=lambda candidate: abs(from_storage(candidate.occurred_at) - subject.probe.occurred_at))
        return FlagOut(kind=FlagKind.DUPLICATE, category=subject.probe.category, duplicate_of_id=nearest.id, duplicate_of_at=to_vienna(nearest.occurred_at))

    def _is_duplicate(self, subject: Subject, candidate: Transaction) -> bool:
        gap = abs(from_storage(candidate.occurred_at) - subject.probe.occurred_at)
        if candidate.card_id == subject.probe.card_id and gap <= DUPLICATE_WINDOW:
            return True
        return bool(subject.comment) and candidate.comments is not None and self.cipher.decrypt(candidate.comments) == subject.comment
