from datetime import datetime, timezone
from decimal import Decimal

import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.config import SecretError
from app.core.crypto import Cipher, DecryptionError
from app.core.errors import NotFoundError
from app.core.money import convert_minor, format_minor, from_minor, to_minor
from app.core.timeutil import to_utc, to_vienna
from app.models.audit import AuditLog
from app.repositories.audit import AuditRepository
from app.schemas.base import MAX_PAGE_SIZE, PageParams, StrictModel
from app.services.audit import AuditEvent, AuditService


def test_cipher_round_trip():
    cipher = Cipher([Fernet.generate_key().decode()])
    token = cipher.encrypt("4111 1111")
    assert token != "4111 1111"
    assert cipher.decrypt(token) == "4111 1111"


def test_cipher_rotation_keeps_data():
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    token = Cipher([old]).encrypt("note")
    rotated = Cipher([new, old]).rotate(token)
    assert Cipher([new]).decrypt(rotated) == "note"


def test_cipher_rejects_wrong_key_and_empty_keys():
    token = Cipher([Fernet.generate_key().decode()]).encrypt("x")
    with pytest.raises(DecryptionError):
        Cipher([Fernet.generate_key().decode()]).decrypt(token)
    with pytest.raises(SecretError):
        Cipher([])


@pytest.mark.parametrize("raw,minor", [("12.34", 1234), ("0.005", 1), ("-5", -500), (7, 700), (Decimal("1.999"), 200)])
def test_to_minor(raw, minor):
    assert to_minor(raw) == minor


@pytest.mark.parametrize("raw", ["abc", "NaN", "Infinity"])
def test_to_minor_invalid(raw):
    with pytest.raises(ValueError):
        to_minor(raw)


def test_from_and_format_minor():
    assert from_minor(1234) == Decimal("12.34")
    assert format_minor(-5) == "-0.05"


def test_convert_minor():
    assert convert_minor(1000, Decimal("1.0855")) == 1086


def test_vienna_dst():
    assert to_vienna(datetime(2026, 7, 1, 10, tzinfo=timezone.utc)).hour == 12
    assert to_vienna(datetime(2026, 1, 1, 10, tzinfo=timezone.utc)).hour == 11


def test_naive_storage_datetime_is_utc():
    assert to_vienna(datetime(2026, 1, 1, 10)).hour == 11


def test_to_utc_from_vienna_naive():
    assert to_utc(datetime(2026, 7, 1, 12)).hour == 10


def test_strict_model_forbids_extras():
    class Payload(StrictModel):
        name: str

    with pytest.raises(ValidationError):
        Payload(name="a", user_id=1)


def test_page_params_cap():
    with pytest.raises(ValidationError):
        PageParams(limit=MAX_PAGE_SIZE + 1)


@pytest.fixture
def session(migrated_engine):
    with Session(migrated_engine) as db:
        yield db


def test_repository_scopes_by_user(session):
    own = AuditRepository(session, 1)
    other = AuditRepository(session, 2)
    entry = own.record("login_success", "127.0.0.1")
    other.record("login_success", "127.0.0.2")
    assert [row.id for row in own.list()] == [entry.id]
    assert own.count() == 1
    assert own.get(entry.id) is entry
    with pytest.raises(NotFoundError):
        other.get(entry.id)
    assert other.find(entry.id) is None


def test_repository_ignores_foreign_delete(session):
    entry = AuditRepository(session, 1).record("login_success", None)
    with pytest.raises(NotFoundError):
        AuditRepository(session, 2).delete(entry)
    AuditRepository(session, 1).delete(entry)
    assert session.get(AuditLog, entry.id) is None


def test_repository_caps_page_size(session):
    repository = AuditRepository(session, 1)
    for _ in range(MAX_PAGE_SIZE + 5):
        repository.record("login_success", None)
    assert len(repository.list(limit=10_000)) == MAX_PAGE_SIZE


def test_audit_service(session):
    service = AuditService(session)
    service.record(AuditEvent.LOGIN_SUCCESS, "1.1.1.1", user_id=5)
    service.record(AuditEvent.LOGIN_FAILED, "2.2.2.2")
    rows = service.list_for_user(5)
    assert [row.event for row in rows] == ["login_success"]
    assert session.query(AuditLog).filter(AuditLog.user_id.is_(None)).count() == 1
