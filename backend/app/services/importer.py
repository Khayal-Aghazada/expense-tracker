import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.core.crypto import Cipher
from app.core.errors import BadRequestError
from app.core.money import to_minor
from app.core.timeutil import from_storage
from app.models.card import Card
from app.models.transaction import Transaction
from app.repositories.card import CardRepository
from app.repositories.transaction import TransactionRepository
from app.schemas.data import ImportIssue, ImportReport
from app.schemas.tag import tag_key
from app.services.audit import AuditEvent, AuditService
from app.services.balance import signed_amount
from app.services.category import CategoryService
from app.services.import_parser import ParsedEntry, ParseIssue, decode_notepad, parse_notepad
from app.services.tag import TagService

MAX_IMPORT_BYTES = 2 * 1024 * 1024
LAST_DIGITS = 4
LAST_DIGITS_PATTERN = re.compile(rf"(\d{{{LAST_DIGITS}}})\s*$")

Fingerprint = tuple[datetime, int, str, str, str, int, tuple[str, ...]]


@dataclass(frozen=True)
class ImportPlan:
    fresh: list[tuple[ParsedEntry, Card]]
    duplicates: int
    issues: list[ParseIssue]


def _minute(value: datetime) -> datetime:
    return from_storage(value).replace(second=0, microsecond=0)


def _fingerprint(
    occurred_at: datetime, amount: int, transaction_type: str, category: str, comments: str | None, card_id: int, tags: Iterable[str]
) -> Fingerprint:
    return (_minute(occurred_at), amount, transaction_type, category, comments or "", card_id, tuple(sorted({tag_key(tag) for tag in tags})))


class CardMatcher:
    def __init__(self, cards: list[Card], cipher: Cipher):
        self.names = ", ".join(card.label for card in cards)
        self.by_label: dict[str, Card] = {}
        self.by_digits: dict[str, list[Card]] = {}
        for card in cards:
            self.by_label.setdefault(card.label.casefold(), card)
            if card.number is not None:
                self.by_digits.setdefault(cipher.decrypt(card.number)[-LAST_DIGITS:], []).append(card)

    def find(self, reference: str) -> Card | None:
        card = self.by_label.get(reference.casefold())
        if card is not None:
            return card
        digits = LAST_DIGITS_PATTERN.search(reference)
        matches = self.by_digits.get(digits.group(1), []) if digits else []
        return matches[0] if len(matches) == 1 else None

    def unknown_issue(self, line: int) -> ParseIssue:
        return ParseIssue(line, "unknown_card", self.names or None)


class ImportService:
    def __init__(self, session: Session, cipher: Cipher, user_id: int):
        self.session = session
        self.cipher = cipher
        self.user_id = user_id
        self.cards = CardRepository(session, user_id)
        self.transactions = TransactionRepository(session, user_id)
        self.categories = CategoryService(session, user_id)
        self.tags = TagService(session, user_id)
        self.audit = AuditService(session)

    def preview(self, data: bytes) -> ImportReport:
        return self._report(self._plan(data))

    def confirm(self, data: bytes, ip: str | None) -> ImportReport:
        plan = self._plan(data)
        if plan.issues:
            raise BadRequestError()
        self._store_all(plan.fresh)
        self.audit.record(AuditEvent.IMPORT, ip, self.user_id)
        self.session.commit()
        return self._report(plan)

    def _plan(self, data: bytes) -> ImportPlan:
        parsed = parse_notepad(decode_notepad(data), self.categories.names())
        matcher = CardMatcher(self.cards.list_active(), self.cipher)
        issues = list(parsed.issues)
        matched: list[tuple[ParsedEntry, Card]] = []
        for entry in parsed.entries:
            card = matcher.find(entry.card_ref)
            if card is None:
                issues.append(matcher.unknown_issue(entry.line))
            else:
                matched.append((entry, card))
        fresh, duplicates = self._split_duplicates(matched)
        return ImportPlan(fresh, duplicates, sorted(issues, key=lambda issue: issue.line))

    def _split_duplicates(self, matched: list[tuple[ParsedEntry, Card]]) -> tuple[list[tuple[ParsedEntry, Card]], int]:
        if not matched:
            return [], 0
        existing = self._existing_fingerprints(matched)
        fresh = []
        for entry, card in matched:
            key = _fingerprint(entry.occurred_at, to_minor(entry.amount), entry.type.value, entry.category, entry.comments, card.id, entry.tags)
            if existing[key] > 0:
                existing[key] -= 1
            else:
                fresh.append((entry, card))
        return fresh, len(matched) - len(fresh)

    def _existing_fingerprints(self, matched: list[tuple[ParsedEntry, Card]]) -> Counter:
        moments = [entry.occurred_at for entry, _ in matched]
        stored = self.transactions.between(_minute(min(moments)), _minute(max(moments)) + timedelta(minutes=1))
        names = self.tags.names_for([item.id for item in stored])
        return Counter(
            _fingerprint(
                item.occurred_at,
                item.amount,
                item.type,
                item.category,
                None if item.comments is None else self.cipher.decrypt(item.comments),
                item.card_id,
                names.get(item.id, []),
            )
            for item in stored
        )

    def _store_all(self, fresh: list[tuple[ParsedEntry, Card]]) -> None:
        stored = self.transactions.add_many([self._build(entry, card) for entry, card in fresh])
        deltas: Counter[int] = Counter()
        for transaction, (entry, card) in zip(stored, fresh):
            if entry.tags:
                self.tags.assign(transaction.id, list(entry.tags))
            deltas[card.id] += signed_amount(transaction.type, transaction.amount)
        for card in {card.id: card for _, card in fresh}.values():
            self.cards.adjust_amount(card, deltas[card.id])

    def _build(self, entry: ParsedEntry, card: Card) -> Transaction:
        return Transaction(
            card_id=card.id,
            occurred_at=entry.occurred_at,
            amount=to_minor(entry.amount),
            type=entry.type.value,
            category=entry.category,
            comments=None if entry.comments is None else self.cipher.encrypt(entry.comments),
        )

    def _report(self, plan: ImportPlan) -> ImportReport:
        issues = [ImportIssue(line=issue.line, code=issue.code, detail=issue.detail) for issue in plan.issues]
        return ImportReport(new=len(plan.fresh), duplicate=plan.duplicates, invalid=len(issues), issues=issues)
