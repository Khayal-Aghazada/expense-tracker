import os
import subprocess
from datetime import timedelta

from sqlalchemy import select

from app.core import permissions
from app.core.crypto import Cipher
from app.database import build_session_factory
from app.models.audit import AuditLog
from app.models.user import User
from app.services import scheduler as scheduler_module
from app.services.backup import BACKUP_KEEP, last_backup_at, list_backups, prune_backups
from app.services.reminder import ReminderService
from app.services.scheduler import Scheduler
from tests.test_auth import csrf_client, db, mailbox, verified
from tests.test_balance import signed_in
from tests.test_reminders import vienna

LOGIN = "/api/auth/login"
OVERSIZE = b'{"email":"' + b"a" * (1024 * 1024) + b'"}'


def test_oversized_json_body_rejected_with_413(csrf_client):
    response = csrf_client.post(LOGIN, content=OVERSIZE, headers={"content-type": "application/json"})
    assert response.status_code == 413
    assert response.json()["code"] == "payload_too_large"


def test_oversized_chunked_json_body_rejected_with_413(csrf_client):
    def chunks():
        for _ in range(3):
            yield b"x" * (512 * 1024)

    response = csrf_client.post(LOGIN, content=chunks(), headers={"content-type": "application/json"})
    assert response.status_code == 413


def test_normal_json_body_still_parsed(csrf_client):
    assert csrf_client.post(LOGIN, json={"email": "a@b.co", "password": "x"}).status_code in (401, 422)


def open_up(path):
    if os.name == "nt":
        subprocess.run(["icacls", str(path), "/grant", r"BUILTIN\Users:R"], check=True, capture_output=True)
    else:
        path.chmod(0o644)


def test_secure_files_closes_open_sensitive_files(settings, tmp_path, monkeypatch):
    monkeypatch.setattr(permissions, "ENV_FILE", tmp_path / "email.env")
    settings.db_path.write_bytes(b"x")
    (tmp_path / "secret_key").write_text("k")
    settings.backup_dir.mkdir()
    open_up(settings.db_path)
    open_up(settings.backup_dir)
    assert {settings.db_path, settings.backup_dir} <= set(permissions.find_open_paths(settings))
    permissions.secure_files(settings)
    assert permissions.find_open_paths(settings) == []


def test_warn_open_permissions_logs_path(settings, caplog, tmp_path, monkeypatch):
    monkeypatch.setattr(permissions, "ENV_FILE", tmp_path / "email.env")
    settings.db_path.write_bytes(b"x")
    open_up(settings.db_path)
    permissions.warn_open_permissions(settings)
    assert str(settings.db_path) in caplog.text


def scheduler_with_users(migrated_engine, settings, monkeypatch, failing_calls):


    factory = build_session_factory(migrated_engine)
    with factory() as session:
        session.add_all([User(email=f"sched{index}@example.com", password_hash="x", is_verified=True) for index in range(2)])
        session.commit()
        failing_id = session.query(User).order_by(User.id).first().id
    calls = []
    original = ReminderService.send

    def send(self, force=False):
        calls.append(self.user.id)
        if self.user.id == failing_id and calls.count(failing_id) <= failing_calls:
            raise RuntimeError("boom")
        return original(self, force)

    monkeypatch.setattr(ReminderService, "send", send)
    return Scheduler(factory, settings, Cipher(settings.fernet_key_list)), calls, failing_id


def test_scheduler_retries_failed_user_only(migrated_engine, settings, monkeypatch):

    scheduler, calls, failing_id = scheduler_with_users(migrated_engine, settings, monkeypatch, 1)
    moment = vienna(2026, 11, 3, 9)
    scheduler.tick(moment)
    assert sorted(calls) == [failing_id, failing_id + 1]
    scheduler.tick(moment + timedelta(minutes=1))
    assert calls.count(failing_id) == 2 and calls.count(failing_id + 1) == 1
    scheduler.tick(moment + timedelta(minutes=2))
    assert calls.count(failing_id) == 2


def test_scheduler_gives_up_after_three_attempts(migrated_engine, settings, monkeypatch, caplog):

    scheduler, calls, failing_id = scheduler_with_users(migrated_engine, settings, monkeypatch, 99)
    moment = vienna(2026, 11, 3, 9)
    for minute in range(5):
        scheduler.tick(moment + timedelta(minutes=minute))
    assert calls.count(failing_id) == 3
    assert f"failed for user {failing_id} after 3 attempts" in caplog.text


def test_deleting_user_releases_audit_rows_so_reused_id_inherits_nothing(db):


    user = User(email="gone@example.com", password_hash="x")
    db.add(user)
    db.commit()
    db.add(AuditLog(user_id=user.id, event="login"))
    db.commit()
    db.delete(user)
    db.commit()
    assert db.scalar(select(AuditLog.user_id)) is None
    assert db.scalar(select(AuditLog.event)) == "login"


def test_prune_keeps_newest_fourteen_backups(settings):

    settings.backup_dir.mkdir()
    for day in range(1, 21):
        (settings.backup_dir / f"backup-202601{day:02d}-030000.zip").write_bytes(b"x")
    (settings.backup_dir / "pre-restore-20250101-000000.zip").write_bytes(b"x")
    assert prune_backups(settings) == 20 - BACKUP_KEEP
    assert len(list_backups(settings)) == BACKUP_KEEP
    assert last_backup_at(settings).isoformat() == "2026-01-20T03:00:00+00:00"
    assert (settings.backup_dir / "pre-restore-20250101-000000.zip").exists()


def test_scheduler_creates_daily_backup_once_and_status_endpoint(signed_in, migrated_engine, settings):

    assert signed_in.get("/api/data/backup-status").json() == {"last_backup_at": None}
    scheduler = Scheduler(build_session_factory(migrated_engine), settings, Cipher(settings.fernet_key_list))
    scheduler.tick(vienna(2026, 11, 3, 9))
    scheduler.tick(vienna(2026, 11, 3, 9, 5))
    assert len(list(settings.backup_dir.glob("backup-*.zip"))) == 1
    assert signed_in.get("/api/data/backup-status").json()["last_backup_at"] is not None


def test_backup_status_requires_login(client):
    assert client.get("/api/data/backup-status").status_code == 401


def test_failed_backup_is_logged_and_does_not_stop_other_jobs(migrated_engine, settings, caplog, monkeypatch):

    def broken(_settings):
        raise OSError("disk full")

    monkeypatch.setattr(scheduler_module, "create_archive", broken)
    Scheduler(build_session_factory(migrated_engine), settings, Cipher(settings.fernet_key_list)).tick(vienna(2026, 11, 3, 9))
    assert "Backup failed: OSError" in caplog.text
