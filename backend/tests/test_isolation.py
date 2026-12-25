from datetime import datetime
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.core.crypto import Cipher
from app.core.errors import NotFoundError
from app.models.user import User
from app.repositories.audit import AuditRepository
from app.schemas.card import CardCreate
from app.schemas.transaction import TransactionCreate
from app.services.audit import AuditEvent, AuditService
from app.services.card import CardService
from app.services.transaction import TransactionService


@pytest.fixture
def session(migrated_engine):
    with Session(migrated_engine) as db:
        yield db


@pytest.fixture
def users(session):
    created = [User(email=f"user{index}@example.com", password_hash="x") for index in range(2)]
    session.add_all(created)
    session.commit()
    return created


def test_repository_hides_other_users_rows(session, users):
    first, second = users
    entry = AuditService(session).record(AuditEvent.EXPORT, "127.0.0.1", first.id)
    session.commit()
    assert AuditRepository(session, first.id).get(entry.id).id == entry.id
    with pytest.raises(NotFoundError):
        AuditRepository(session, second.id).get(entry.id)


def test_listing_is_scoped_to_user(session, users):
    first, second = users
    service = AuditService(session)
    service.record(AuditEvent.EXPORT, None, first.id)
    service.record(AuditEvent.IMPORT, None, second.id)
    session.commit()
    assert [entry.event for entry in service.list_for_user(first.id)] == ["export"]
    assert [entry.event for entry in service.list_for_user(second.id)] == ["import"]


def test_cross_user_delete_is_not_found(session, users):
    first, second = users
    entry = AuditService(session).record(AuditEvent.EXPORT, None, first.id)
    session.commit()
    with pytest.raises(NotFoundError):
        AuditRepository(session, second.id).delete(entry)


def test_cards_and_transactions_are_user_scoped(session, users, settings):
    first, second = users
    cipher = Cipher(settings.fernet_key_list)
    card = CardService(session, cipher, first.id).create(CardCreate(label="Mine", amount=Decimal("10")))
    payload = TransactionCreate(occurred_at=datetime(2026, 1, 1, 12), amount=Decimal("1"), type="EXPENSE", card_id=card.id)
    transaction = TransactionService(session, cipher, first.id).create(payload)
    intruder_cards, intruder_transactions = CardService(session, cipher, second.id), TransactionService(session, cipher, second.id)
    assert intruder_cards.list_all() == []
    for call in (
        lambda: intruder_cards.delete(card.id),
        lambda: intruder_cards.reveal_number(card.id),
        lambda: intruder_transactions.get(transaction.id),
        lambda: intruder_transactions.create(payload),
        lambda: intruder_transactions.delete_many([transaction.id], None),
    ):
        with pytest.raises(NotFoundError):
            call()


def test_unauthenticated_requests_rejected(client):
    assert client.get("/api/auth/me").status_code == 401
