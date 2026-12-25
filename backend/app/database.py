from alembic.config import Config
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import ROOT_DIR, get_settings

BUSY_TIMEOUT_MS = 5000


class Base(DeclarativeBase):
    pass


def apply_sqlite_pragmas(engine: Engine) -> None:
    @event.listens_for(engine, "connect")
    def set_pragmas(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.close()


def build_engine(url: str) -> Engine:
    engine = create_engine(url, connect_args={"check_same_thread": False})
    apply_sqlite_pragmas(engine)
    return engine


def build_session_factory(engine: Engine) -> sessionmaker:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def default_engine() -> Engine:
    settings = get_settings()
    settings.instance_dir.mkdir(parents=True, exist_ok=True)
    return build_engine(settings.db_url)


def alembic_config() -> Config:
    return Config(str(ROOT_DIR / "alembic.ini"))
