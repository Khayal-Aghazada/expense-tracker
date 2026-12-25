import pytest
from alembic import command
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.config import Settings
from app.database import alembic_config, build_engine
from app.main import create_app


@pytest.fixture
def settings(tmp_path):
    return Settings(
        _env_file=None,
        debug=True,
        instance_dir=tmp_path,
        database_url=f"sqlite:///{(tmp_path / 'test.db').as_posix()}",
        secret_key="s" * 48,
        fernet_keys=Fernet.generate_key().decode(),
        scheduler_enabled=False,
    )


@pytest.fixture
def engine(settings):
    engine = build_engine(settings.db_url)
    yield engine
    engine.dispose()


@pytest.fixture
def migrated_engine(engine):
    config = alembic_config()
    config.attributes["engine"] = engine
    command.upgrade(config, "head")
    return engine


@pytest.fixture
def client(settings, migrated_engine):
    with TestClient(create_app(settings, migrated_engine), base_url="http://localhost") as test_client:
        yield test_client
