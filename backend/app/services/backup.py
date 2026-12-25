import sqlite3
import tempfile
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from app.config import FERNET_KEYS_FILE, SECRET_KEY_FILE, Settings, restrict_permissions, write_secret_file
from app.core.timeutil import utc_now

DB_MEMBER = "app.db"
KEY_MEMBERS = (SECRET_KEY_FILE, FERNET_KEYS_FILE)
BACKUP_PREFIX = "backup"
SAFETY_PREFIX = "pre-restore"
TIMESTAMP_FORMAT = "%Y%m%d-%H%M%S"
WAL_SUFFIXES = ("-wal", "-shm")
BACKUP_KEEP = 14


class BackupError(RuntimeError):
    pass


def copy_database(source: Path, target: Path) -> None:
    with closing(sqlite3.connect(source)) as origin, closing(sqlite3.connect(target)) as destination:
        origin.backup(destination)


def integrity_ok(path: Path) -> bool:
    try:
        with closing(sqlite3.connect(path)) as connection:
            return connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    except sqlite3.DatabaseError:
        return False


def create_archive(settings: Settings, prefix: str = BACKUP_PREFIX, now: datetime | None = None) -> Path:
    if not settings.db_path.is_file():
        raise BackupError("Database not found")
    settings.backup_dir.mkdir(parents=True, exist_ok=True)
    archive = settings.backup_dir / f"{prefix}-{(now or utc_now()).strftime(TIMESTAMP_FORMAT)}.zip"
    try:
        with tempfile.TemporaryDirectory() as workdir:
            snapshot = Path(workdir) / DB_MEMBER
            copy_database(settings.db_path, snapshot)
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
                bundle.write(snapshot, DB_MEMBER)
                bundle.writestr(SECRET_KEY_FILE, settings.secret_key)
                bundle.writestr(FERNET_KEYS_FILE, settings.fernet_keys)
        restrict_permissions(archive)
    except Exception:
        archive.unlink(missing_ok=True)
        raise
    return archive


def list_backups(settings: Settings) -> list[Path]:
    return sorted(settings.backup_dir.glob(f"{BACKUP_PREFIX}-*.zip"), reverse=True) if settings.backup_dir.is_dir() else []


def prune_backups(settings: Settings, keep: int = BACKUP_KEEP) -> int:
    stale = list_backups(settings)[keep:]
    for path in stale:
        path.unlink(missing_ok=True)
    return len(stale)


def last_backup_at(settings: Settings) -> datetime | None:
    backups = list_backups(settings)
    if not backups:
        return None
    stamp = backups[0].stem.removeprefix(f"{BACKUP_PREFIX}-")
    return datetime.strptime(stamp, TIMESTAMP_FORMAT).replace(tzinfo=timezone.utc)


def _unpack(archive: Path, workdir: Path) -> tuple[Path, dict[str, str]]:
    if not zipfile.is_zipfile(archive):
        raise BackupError("Not a valid backup archive")
    with zipfile.ZipFile(archive) as bundle:
        names = set(bundle.namelist())
        if DB_MEMBER not in names:
            raise BackupError("Backup archive has no database")
        snapshot = workdir / DB_MEMBER
        snapshot.write_bytes(bundle.read(DB_MEMBER))
        return snapshot, {name: bundle.read(name).decode("utf-8") for name in KEY_MEMBERS if name in names}


def _replace_database(snapshot: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    for path in (target, *(target.with_name(target.name + suffix) for suffix in WAL_SUFFIXES)):
        path.unlink(missing_ok=True)
    copy_database(snapshot, target)


def restore_archive(settings: Settings, archive: Path, force: bool) -> Path | None:
    with tempfile.TemporaryDirectory() as workdir:
        snapshot, keys = _unpack(archive, Path(workdir))
        if not integrity_ok(snapshot):
            raise BackupError("Integrity check failed")
        occupied = settings.db_path.exists()
        if occupied and not force:
            raise BackupError("Refusing to overwrite the existing database; use --force")
        safety = create_archive(settings, SAFETY_PREFIX) if occupied else None
        _replace_database(snapshot, settings.db_path)
        settings.instance_dir.mkdir(parents=True, exist_ok=True)
        for name, value in keys.items():
            if value:
                write_secret_file(settings.instance_dir / name, value)
    return safety
