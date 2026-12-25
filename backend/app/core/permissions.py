import logging
import os
import subprocess
from pathlib import Path

from app.config import ENV_FILE, FERNET_KEYS_FILE, SECRET_KEY_FILE, Settings, restrict_permissions

logger = logging.getLogger("app.permissions")

OPEN_PRINCIPALS = ("Everyone", r"BUILTIN\Users", r"NT AUTHORITY\Authenticated Users")
GROUP_OTHER_MASK = 0o077


def sensitive_paths(settings: Settings) -> list[Path]:
    candidates = [ENV_FILE, settings.db_path, settings.instance_dir / SECRET_KEY_FILE, settings.instance_dir / FERNET_KEYS_FILE, settings.backup_dir]
    return [path for path in candidates if path.exists()]


def is_too_open(path: Path) -> bool:
    if os.name == "nt":
        listing = subprocess.run(["icacls", str(path)], check=True, capture_output=True, text=True).stdout
        return any(principal in listing for principal in OPEN_PRINCIPALS)
    return bool(path.stat().st_mode & GROUP_OTHER_MASK)


def find_open_paths(settings: Settings) -> list[Path]:
    return [path for path in sensitive_paths(settings) if is_too_open(path)]


def warn_open_permissions(settings: Settings) -> None:
    for path in find_open_paths(settings):
        logger.warning("Permissions too open on %s; run: python -m app.cli.secure_files", path)


def secure_files(settings: Settings) -> list[Path]:
    paths = sensitive_paths(settings)
    for path in paths:
        restrict_permissions(path)
    return paths
