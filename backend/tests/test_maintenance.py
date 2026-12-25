import zipfile
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from alembic import command
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.cli import backup as backup_cli
from app.cli import recalc_balances, restore as restore_cli, rotate_keys as rotate_cli
from app.config import FERNET_KEYS_FILE, SECRET_KEY_FILE, Settings, write_secret_file
from app.core.crypto import Cipher
from app.core.security import hash_password
from app.database import alembic_config, build_engine
from app.models.card import Card
from app.models.debt import Debt, DebtRepayment
from app.models.notepad import Notepad
from app.models.user import User
from app.repositories.user import UserRepository
from app.schemas.card import CardCreate, CardCurrency
from app.services.card import CardService
from app.services.backup import BackupError, create_archive, integrity_ok, restore_archive
from app.services.integrity import IntegrityService
from app.services.key_rotation import KeyRotationError, rotate_keys

STAMP = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
SAMPLE_CARDS = (
    CardCreate(label="Sample EUR", number="4111111111111111", amount=Decimal("1500.00"), currency=CardCurrency.EUR),
    CardCreate(label="Sample AZN", number="5500000000000004", amount=Decimal("800.00"), currency=CardCurrency.AZN),
)


@pytest.fixture
def session(migrated_engine):
    with Session(migrated_engine) as db:
        yield db


@pytest.fixture
def seeded(session, settings):
    user = UserRepository(session).add(User(email="seed@example.com", password_hash=hash_password("Seed-Pass-123!"), is_verified=True, onboarding_completed=True))
    cards = CardService(session, Cipher(settings.fernet_key_list), user.id)
    for card in SAMPLE_CARDS:
        cards.create(card)
    session.commit()
    write_secret_file(settings.instance_dir / SECRET_KEY_FILE, settings.secret_key)
    write_secret_file(settings.instance_dir / FERNET_KEYS_FILE, settings.fernet_keys)
    return session


def user_count(settings):
    engine = build_engine(settings.db_url)
    try:
        with Session(engine) as db:
            return len(db.scalars(select(User)).all())
    finally:
        engine.dispose()


def test_backup_archive_holds_consistent_database_and_keys(seeded, settings, tmp_path):
    archive = create_archive(settings, now=STAMP)
    assert archive == settings.backup_dir / "backup-20260102-030405.zip"
    with zipfile.ZipFile(archive) as bundle:
        assert set(bundle.namelist()) == {"app.db", SECRET_KEY_FILE, FERNET_KEYS_FILE}
        assert bundle.read(SECRET_KEY_FILE).decode() == settings.secret_key
        assert bundle.read(FERNET_KEYS_FILE).decode() == settings.fernet_keys
        snapshot = tmp_path / "snapshot.db"
        snapshot.write_bytes(bundle.read("app.db"))
    assert integrity_ok(snapshot)


def test_backup_without_database_fails(settings):
    with pytest.raises(BackupError, match="Database not found"):
        create_archive(settings)


def test_restore_refuses_to_overwrite_without_force(seeded, settings, migrated_engine):
    archive = create_archive(settings)
    migrated_engine.dispose()
    with pytest.raises(BackupError, match="--force"):
        restore_archive(settings, archive, force=False)
    assert not list(settings.backup_dir.glob("pre-restore-*"))


def test_restore_with_force_saves_safety_copy_first(seeded, settings, migrated_engine):
    archive = create_archive(settings, now=STAMP)
    seeded.add(User(email="later@example.com", password_hash="x"))
    seeded.commit()
    seeded.close()
    migrated_engine.dispose()
    assert user_count(settings) == 2
    safety = restore_archive(settings, archive, force=True)
    assert user_count(settings) == 1
    assert safety.parent == settings.backup_dir and safety.name.startswith("pre-restore-")
    with zipfile.ZipFile(safety) as bundle:
        assert "app.db" in bundle.namelist()


def test_restore_onto_fresh_instance_writes_database_and_keys(seeded, settings, tmp_path, migrated_engine):
    archive = create_archive(settings)
    fresh = Settings(instance_dir=tmp_path / "fresh", database_url=f"sqlite:///{(tmp_path / 'fresh' / 'app.db').as_posix()}", debug=True)
    assert restore_archive(fresh, archive, force=False) is None
    assert integrity_ok(fresh.db_path)
    assert (fresh.instance_dir / FERNET_KEYS_FILE).read_text() == settings.fernet_keys
    assert (fresh.instance_dir / SECRET_KEY_FILE).read_text() == settings.secret_key


def test_restore_rejects_invalid_archives(settings, tmp_path):
    plain = tmp_path / "plain.zip"
    plain.write_text("not a zip")
    empty = tmp_path / "empty.zip"
    with zipfile.ZipFile(empty, "w") as bundle:
        bundle.writestr("other", "x")
    corrupt = tmp_path / "corrupt.zip"
    with zipfile.ZipFile(corrupt, "w") as bundle:
        bundle.writestr("app.db", b"this is not a sqlite database" * 100)
    for archive in (plain, empty, corrupt):
        with pytest.raises(BackupError):
            restore_archive(settings, archive, force=True)
    assert not settings.db_path.exists()


def test_rotate_keys_reencrypts_all_values(seeded, settings):
    before = seeded.scalars(select(Card.number).where(Card.number.is_not(None))).all()
    old_key = settings.fernet_keys
    rotated = rotate_keys(settings, seeded, environment_keys="")
    keys = (settings.instance_dir / FERNET_KEYS_FILE).read_text().split(",")
    assert rotated == len(before) and len(keys) == 2 and keys[1] == old_key
    after = seeded.scalars(select(Card.number).where(Card.number.is_not(None))).all()
    assert set(after).isdisjoint(before)
    assert sorted(Cipher([keys[0]]).decrypt(token) for token in after) == sorted(Cipher([old_key]).decrypt(token) for token in before)


def test_rotate_keys_can_drop_old_keys(seeded, settings):
    rotate_keys(settings, seeded, environment_keys="", drop_old=True)
    keys = (settings.instance_dir / FERNET_KEYS_FILE).read_text().split(",")
    assert len(keys) == 1 and keys[0] != settings.fernet_keys
    card = seeded.scalars(select(Card).where(Card.number.is_not(None))).first()
    assert Cipher(keys).decrypt(card.number)


def test_rotate_keys_refuses_environment_keys_and_missing_file(seeded, settings):
    with pytest.raises(KeyRotationError, match="environment"):
        rotate_keys(settings, seeded, environment_keys="abc")
    (settings.instance_dir / FERNET_KEYS_FILE).unlink()
    with pytest.raises(KeyRotationError, match="not found"):
        rotate_keys(settings, seeded, environment_keys="")


def corrupt_balance(session, delta):
    session.execute(text("UPDATE cards SET amount = amount + :delta WHERE label = 'Sample EUR'"), {"delta": delta})
    session.commit()


def test_scan_reports_drift_without_changing_it(seeded):
    assert IntegrityService(seeded).scan() == []
    corrupt_balance(seeded, 500)
    drift = IntegrityService(seeded).scan()
    assert [(entry.drift.label, entry.drift.stored - entry.drift.expected) for entry in drift] == [("Sample EUR", 500)]
    assert len(IntegrityService(seeded).scan()) == 1


def test_repair_fixes_drift(seeded):
    corrupt_balance(seeded, -250)
    assert len(IntegrityService(seeded).repair()) == 1
    assert IntegrityService(seeded).scan() == []


def test_recalc_cli_reports_then_fixes(seeded, migrated_engine, monkeypatch, capsys):
    monkeypatch.setattr(recalc_balances, "default_engine", lambda: migrated_engine)
    assert recalc_balances.main([]) == 0
    assert "No drift" in capsys.readouterr().out
    corrupt_balance(seeded, 100)
    assert recalc_balances.main([]) == 1
    assert "Sample EUR" in capsys.readouterr().out
    assert recalc_balances.main(["--fix"]) == 0
    assert "Fixed 1" in capsys.readouterr().out
    assert recalc_balances.main([]) == 0


def test_backup_cli(seeded, settings, monkeypatch, capsys):
    monkeypatch.setattr(backup_cli, "get_settings", lambda: settings)
    assert backup_cli.main() == 0
    assert "Created" in capsys.readouterr().out
    assert len(list(settings.backup_dir.glob("backup-*.zip"))) == 1


def test_backup_cli_reports_missing_database(settings, monkeypatch, capsys):
    monkeypatch.setattr(backup_cli, "get_settings", lambda: settings)
    assert backup_cli.main() == 1
    assert "Database not found" in capsys.readouterr().err


def test_restore_cli_requires_force(seeded, settings, migrated_engine, monkeypatch, capsys):
    archive = create_archive(settings)
    migrated_engine.dispose()
    monkeypatch.setattr(restore_cli, "load_settings", lambda: settings)
    assert restore_cli.main([str(archive)]) == 1
    assert "--force" in capsys.readouterr().err
    assert restore_cli.main([str(archive), "--force"]) == 0
    assert "previous state saved" in capsys.readouterr().out


def test_rotate_cli_backs_up_then_rotates(seeded, settings, migrated_engine, monkeypatch, capsys):
    monkeypatch.delenv("FERNET_KEYS", raising=False)
    monkeypatch.setattr(rotate_cli, "get_settings", lambda: settings)
    monkeypatch.setattr(rotate_cli, "default_engine", lambda: migrated_engine)
    assert rotate_cli.main([]) == 0
    assert "backup saved" in capsys.readouterr().out
    assert len(list(settings.backup_dir.glob("backup-*.zip"))) == 1


def test_rotate_cli_refuses_environment_keys(seeded, settings, migrated_engine, monkeypatch, capsys):
    monkeypatch.setenv("FERNET_KEYS", settings.fernet_keys)
    monkeypatch.setattr(rotate_cli, "get_settings", lambda: settings)
    monkeypatch.setattr(rotate_cli, "default_engine", lambda: migrated_engine)
    assert rotate_cli.main([]) == 1
    assert "environment" in capsys.readouterr().err


def test_notepad_is_encrypted_at_rest(client, settings, migrated_engine):
    client.get("/api/auth/csrf")
    client.headers["X-CSRF-Token"] = client.cookies["csrf_token"]
    client.post("/api/auth/register", json={"email": "pad@example.com", "password": "correct-horse-battery"})
    with Session(migrated_engine) as db:
        db.execute(text("UPDATE users SET is_verified = 1"))
        db.commit()
    client.post("/api/auth/login", json={"email": "pad@example.com", "password": "correct-horse-battery"})
    client.headers["X-CSRF-Token"] = client.cookies["csrf_token"]
    assert client.put("/api/account/notepad", json={"content": "secret plan"}).json()["content"] == "secret plan"
    with Session(migrated_engine) as db:
        stored = db.scalar(select(Notepad.content))
    assert "secret plan" not in stored
    assert Cipher(settings.fernet_key_list).decrypt(stored) == "secret plan"
    assert client.get("/api/account/notepad").json()["content"] == "secret plan"


def test_migration_encrypts_existing_notepads(settings, engine, monkeypatch):
    monkeypatch.setenv("FERNET_KEYS", settings.fernet_keys)
    monkeypatch.setenv("SECRET_KEY", settings.secret_key)
    config = alembic_config()
    config.attributes["engine"] = engine
    command.upgrade(config, "0008")
    with Session(engine) as db:
        db.execute(text("INSERT INTO users (email, password_hash, is_verified, is_active, preferred_currency, reminder_days, totp_enabled, failed_logins, lockout_level, created_at) VALUES ('old@example.com', 'x', 0, 1, 'EUR', 3, 0, 0, 0, '2026-01-01 00:00:00')"))
        db.commit()
        db.execute(text("INSERT INTO notepads (user_id, content, updated_at) VALUES (1, 'legacy note', '2026-01-01 00:00:00')"))
        db.commit()
    command.upgrade(config, "head")
    with Session(engine) as db:
        stored = db.scalar(select(Notepad.content))
    assert Cipher(settings.fernet_key_list).decrypt(stored) == "legacy note"


def add_debt_with_repayment(session, settings):
    user = session.scalar(select(User))
    cipher = Cipher(settings.fernet_key_list)
    debt = Debt(user_id=user.id, person="Anna", direction="OWED_TO_ME", amount=10000, currency="EUR", started_on=STAMP.date(), status="open", note=cipher.encrypt("debt note"))
    session.add(debt)
    session.flush()
    session.add(DebtRepayment(user_id=user.id, debt_id=debt.id, amount=2500, repaid_on=STAMP.date(), comment=cipher.encrypt("repayment comment")))
    session.commit()


def test_backup_and_restore_carry_debts_and_repayments(seeded, settings, tmp_path, migrated_engine):
    add_debt_with_repayment(seeded, settings)
    archive = create_archive(settings)
    fresh = Settings(instance_dir=tmp_path / "fresh", database_url=f"sqlite:///{(tmp_path / 'fresh' / 'app.db').as_posix()}", debug=True)
    restore_archive(fresh, archive, force=False)
    engine = build_engine(fresh.db_url)
    try:
        with Session(engine) as restored:
            debt = restored.scalar(select(Debt))
            repayment = restored.scalar(select(DebtRepayment))
            cipher = Cipher(settings.fernet_key_list)
            assert (debt.person, debt.amount, debt.status, repayment.amount, repayment.debt_id) == ("Anna", 10000, "open", 2500, debt.id)
            assert (cipher.decrypt(debt.note), cipher.decrypt(repayment.comment)) == ("debt note", "repayment comment")
    finally:
        engine.dispose()


def test_rotate_keys_reencrypts_debt_notes_and_repayment_comments(seeded, settings):
    add_debt_with_repayment(seeded, settings)
    old_key = settings.fernet_keys
    before = (seeded.scalar(select(Debt.note)), seeded.scalar(select(DebtRepayment.comment)))
    rotate_keys(settings, seeded, environment_keys="", drop_old=True)
    new_key = (settings.instance_dir / FERNET_KEYS_FILE).read_text()
    after = (seeded.scalar(select(Debt.note)), seeded.scalar(select(DebtRepayment.comment)))
    assert set(after).isdisjoint(before)
    assert (Cipher([new_key]).decrypt(after[0]), Cipher([new_key]).decrypt(after[1])) == ("debt note", "repayment comment")
    assert new_key != old_key
