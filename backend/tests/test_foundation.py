import re

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import FRONTEND_DIR, Settings, SecretError, _enforce_secrets
from app.main import StartupError, create_app


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_security_headers(client):
    headers = client.get("/health").headers
    assert headers["x-frame-options"] == "DENY"
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "no-referrer"
    assert "script-src 'self'" in headers["content-security-policy"]
    assert "strict-transport-security" not in headers
    assert headers["x-request-id"]


def test_unknown_route_generic_error(client):
    response = client.get("/api/missing")
    assert response.status_code == 404
    assert response.json() == {"detail": "Not found", "code": "not_found"}
    assert response.headers["cache-control"] == "no-store"


def test_docs_hidden_when_not_debug(settings, migrated_engine):
    app = create_app(settings.model_copy(update={"debug": False, "secret_key": "a" * 40, "fernet_keys": Fernet.generate_key().decode()}), migrated_engine)
    with TestClient(app) as client:
        assert client.get("/openapi.json").status_code == 404
        assert client.get("/docs").status_code == 404


def test_sqlite_pragmas(migrated_engine):
    with migrated_engine.connect() as connection:
        assert connection.execute(text("PRAGMA journal_mode")).scalar() == "wal"
        assert connection.execute(text("PRAGMA foreign_keys")).scalar() == 1


def test_schema_mismatch_refuses_start(settings, engine):
    with pytest.raises(StartupError):
        with TestClient(create_app(settings, engine)):
            pass


@pytest.mark.parametrize("secret_key,fernet_keys", [("", ""), ("changeme", "x"), ("a" * 40, ""), ("a" * 40, "not-a-key")])
def test_non_debug_refuses_bad_secrets(tmp_path, secret_key, fernet_keys):
    settings = Settings(debug=False, instance_dir=tmp_path, secret_key=secret_key, fernet_keys=fernet_keys)
    with pytest.raises(SecretError):
        _enforce_secrets(settings)


def test_favicon_returns_no_content(client):
    response = client.get("/favicon.ico")
    assert response.status_code == 204 and response.content == b""
    assert response.headers["content-security-policy"]


def test_frontend_references_no_missing_assets(client):
    stylesheet = (FRONTEND_DIR / "css" / "theme.css").read_text(encoding="utf-8") + (FRONTEND_DIR / "css" / "layout.css").read_text(encoding="utf-8")
    assert "bg.jpg" not in stylesheet
    for reference in re.findall(r'url\("(\.\./[^"]+)"\)', stylesheet):
        assert client.get("/css/" + reference).status_code == 200
