import os
import secrets
import subprocess
from functools import lru_cache
from pathlib import Path

from cryptography.fernet import Fernet
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

ROOT_DIR = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT_DIR / "backend" / "email.env"
DEFAULT_INSTANCE_DIR = ROOT_DIR / "instance"
FRONTEND_DIR = ROOT_DIR / "frontend"
SECRET_KEY_FILE = "secret_key"
FERNET_KEYS_FILE = "fernet_keys"
PLACEHOLDER_SECRETS = {"", "changeme", "change-me", "secret", "default"}


class SecretError(RuntimeError):
    pass


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    debug: bool = False
    host: str = "127.0.0.1"
    port: int = Field(8086, ge=1, le=65535)
    cookie_secure: bool = False
    instance_dir: Path = DEFAULT_INSTANCE_DIR
    database_url: str | None = None
    secret_key: str = ""
    fernet_keys: str = ""
    log_level: str = "INFO"
    smtp_host: str = ""
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_port: int = Field(587, ge=1, le=65535)
    smtp_from: str = ""
    public_url: str = ""
    auto_verify_in_debug: bool = False
    scheduler_enabled: bool = True

    @model_validator(mode="after")
    def _derive_public_url(self) -> "Settings":
        if not self.public_url:
            self.public_url = f"http://{self.host}:{self.port}"
        return self

    @property
    def db_url(self) -> str:
        return self.database_url or f"sqlite:///{(self.instance_dir / 'app.db').as_posix()}"

    @property
    def db_path(self) -> Path:
        return Path(make_url(self.db_url).database)

    @property
    def backup_dir(self) -> Path:
        return self.instance_dir / "backups"

    @property
    def log_dir(self) -> Path:
        return self.instance_dir / "logs"

    @property
    def fernet_key_list(self) -> list[str]:
        return [key.strip() for key in self.fernet_keys.split(",") if key.strip()]


def read_secret_file(path: Path) -> str:
    return path.read_text(encoding="utf-8").strip() if path.is_file() else ""


def restrict_permissions(path: Path) -> None:
    if os.name == "nt":
        grant = f"{os.environ['USERNAME']}:(OI)(CI)F" if path.is_dir() else f"{os.environ['USERNAME']}:F"
        for arguments in (["/reset"], ["/inheritance:r", "/grant:r", grant]):
            subprocess.run(["icacls", str(path), *arguments], check=True, capture_output=True)
    else:
        path.chmod(0o600)


def write_secret_file(path: Path, value: str) -> None:
    path.write_text(value, encoding="utf-8")
    restrict_permissions(path)


def provision_secrets() -> None:
    settings = Settings()
    settings.instance_dir.mkdir(parents=True, exist_ok=True)
    for name, factory in ((SECRET_KEY_FILE, lambda: secrets.token_urlsafe(48)), (FERNET_KEYS_FILE, lambda: Fernet.generate_key().decode())):
        path = settings.instance_dir / name
        if not path.exists():
            write_secret_file(path, factory())


def _validate_fernet_keys(keys: list[str]) -> None:
    for key in keys:
        try:
            Fernet(key)
        except ValueError as exc:
            raise SecretError("Invalid Fernet key") from exc


def _load_secrets(settings: Settings) -> Settings:
    secret_key = settings.secret_key or read_secret_file(settings.instance_dir / SECRET_KEY_FILE)
    fernet_keys = settings.fernet_keys or read_secret_file(settings.instance_dir / FERNET_KEYS_FILE)
    return settings.model_copy(update={"secret_key": secret_key, "fernet_keys": fernet_keys})


def _enforce_secrets(settings: Settings) -> None:
    if settings.debug:
        return
    if settings.secret_key.lower() in PLACEHOLDER_SECRETS or len(settings.secret_key) < 32:
        raise SecretError("SECRET_KEY missing or weak")
    if not settings.fernet_key_list:
        raise SecretError("Fernet keys missing")
    _validate_fernet_keys(settings.fernet_key_list)


def load_settings() -> Settings:
    return _load_secrets(Settings())


@lru_cache
def get_settings() -> Settings:
    settings = load_settings()
    _enforce_secrets(settings)
    return settings
