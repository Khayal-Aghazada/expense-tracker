import re

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.crypto import Cipher
from app.main import create_app
from app.models.email_queue import EmailQueueItem
from app.models.user import User
from fastapi.testclient import TestClient

PASSWORD = "correct-horse-battery"
OTHER_PASSWORD = "another-long-passphrase"
EMAIL = "user@example.com"
TOKEN_PATTERN = re.compile(r"token=(\S+)")


@pytest.fixture
def db(migrated_engine):
    with Session(migrated_engine) as session:
        yield session


@pytest.fixture
def mailbox(db, settings):
    cipher = Cipher(settings.fernet_key_list)

    def tokens(to_address: str) -> list[str]:
        items = db.scalars(select(EmailQueueItem).where(EmailQueueItem.to_address == to_address).order_by(EmailQueueItem.id)).all()
        return [TOKEN_PATTERN.search(cipher.decrypt(item.body)).group(1) for item in items]

    return tokens


def arm_csrf(client):
    token = client.get("/api/auth/csrf").json()["csrf_token"]
    client.headers["X-CSRF-Token"] = token


def register(client, email=EMAIL, password=PASSWORD):
    return client.post("/api/auth/register", json={"email": email, "password": password})


def login(client, email=EMAIL, password=PASSWORD):
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    if "csrf_token" in client.cookies:
        client.headers["X-CSRF-Token"] = client.cookies["csrf_token"]
    return response


@pytest.fixture
def csrf_client(client):
    arm_csrf(client)
    return client


@pytest.fixture
def verified(csrf_client, mailbox):
    register(csrf_client)
    csrf_client.post("/api/auth/verify-email", json={"token": mailbox(EMAIL)[-1]})
    return csrf_client


def test_csrf_required_on_post(client):
    assert register(client).status_code == 403


def test_csrf_origin_mismatch(csrf_client):
    response = csrf_client.post("/api/auth/register", json={"email": EMAIL, "password": PASSWORD}, headers={"Origin": "http://evil.example"})
    assert response.status_code == 403


def test_csrf_header_mismatch(csrf_client):
    response = csrf_client.post("/api/auth/register", json={"email": EMAIL, "password": PASSWORD}, headers={"X-CSRF-Token": "wrong"})
    assert response.status_code == 403


def test_register_is_generic_and_hashes_password(csrf_client, db):
    first = register(csrf_client)
    second = register(csrf_client)
    assert first.status_code == second.status_code == 202
    assert first.json() == second.json()
    users = db.scalars(select(User)).all()
    assert len(users) == 1
    assert users[0].password_hash.startswith("$argon2id$")
    assert users[0].email == EMAIL


def test_register_lowercases_email(csrf_client, db):
    register(csrf_client, email="Mixed.Case@Example.COM")
    assert db.scalar(select(User.email)) == "mixed.case@example.com"


@pytest.mark.parametrize("password", ["short", "x" * 129, "password123", "Password123"])
def test_register_rejects_bad_passwords(csrf_client, password):
    assert register(csrf_client, password=password).status_code == 422


def test_register_rejects_unknown_fields(csrf_client):
    response = csrf_client.post("/api/auth/register", json={"email": EMAIL, "password": PASSWORD, "is_verified": True})
    assert response.status_code == 422


def test_password_whitespace_preserved(csrf_client, mailbox):
    padded = "  spaced passphrase  "
    register(csrf_client, password=padded)
    csrf_client.post("/api/auth/verify-email", json={"token": mailbox(EMAIL)[-1]})
    assert login(csrf_client, password=padded).status_code == 200
    assert login(csrf_client, password=padded.strip()).status_code == 401


def test_unverified_cannot_login(csrf_client):
    register(csrf_client)
    assert login(csrf_client).status_code == 403


def test_verification_token_single_use(csrf_client, mailbox):
    register(csrf_client)
    token = mailbox(EMAIL)[-1]
    assert csrf_client.post("/api/auth/verify-email", json={"token": token}).status_code == 200
    assert csrf_client.post("/api/auth/verify-email", json={"token": token}).status_code == 400


def test_resend_verification_replaces_token(csrf_client, mailbox):
    register(csrf_client)
    csrf_client.post("/api/auth/resend-verification", json={"email": EMAIL})
    first, second = mailbox(EMAIL)
    assert csrf_client.post("/api/auth/verify-email", json={"token": first}).status_code == 400
    assert csrf_client.post("/api/auth/verify-email", json={"token": second}).status_code == 200


def test_resend_is_generic_for_unknown_email(csrf_client):
    known = csrf_client.post("/api/auth/resend-verification", json={"email": "nobody@example.com"})
    assert known.status_code == 202
    assert known.json() == register(csrf_client).json()


def test_auto_verify_only_in_debug(settings, migrated_engine, db):
    enabled = settings.model_copy(update={"auto_verify_in_debug": True})
    with TestClient(create_app(enabled, migrated_engine), base_url="http://localhost") as client:
        arm_csrf(client)
        register(client)
        assert login(client).status_code == 200


def test_login_sets_secure_cookies(verified):
    response = login(verified)
    assert response.status_code == 200
    assert response.json()["email"] == EMAIL
    cookies = {header.split("=", 1)[0]: header for header in response.headers.get_list("set-cookie")}
    assert "HttpOnly" in cookies["access_token"] and "SameSite=strict" in cookies["access_token"] and "Path=/;" in cookies["access_token"]
    assert "Path=/api/auth/refresh" in cookies["refresh_token"] and "HttpOnly" in cookies["refresh_token"]
    assert "HttpOnly" not in cookies["csrf_token"]
    assert verified.get("/api/auth/me").json()["email"] == EMAIL


def test_cookie_secure_on_non_local_host(settings, migrated_engine):
    with TestClient(create_app(settings, migrated_engine), base_url="http://example.test") as client:
        arm_csrf(client)
        assert "Secure" in client.get("/api/auth/csrf").headers["set-cookie"]


def test_login_failures_are_indistinguishable(verified):
    wrong = login(verified, password=OTHER_PASSWORD)
    unknown = login(verified, email="ghost@example.com")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_lockout_after_five_failures(verified):
    for _ in range(5):
        assert login(verified, password=OTHER_PASSWORD).status_code == 401
    assert login(verified).status_code == 401


def test_me_requires_authentication(client):
    assert client.get("/api/auth/me").status_code == 401


def test_rate_limit_login(csrf_client):
    codes = [login(csrf_client, email="ghost@example.com").status_code for _ in range(11)]
    assert codes[:10] == [401] * 10
    assert codes[10] == 429


def test_rate_limit_is_persistent(settings, migrated_engine):
    with TestClient(create_app(settings, migrated_engine), base_url="http://localhost") as first:
        arm_csrf(first)
        for _ in range(10):
            login(first, email="ghost@example.com")
    with TestClient(create_app(settings, migrated_engine), base_url="http://localhost") as second:
        arm_csrf(second)
        assert login(second, email="ghost@example.com").status_code == 429


def refresh_cookie(client):
    return client.cookies.get("refresh_token", path="/api/auth/refresh")


def test_refresh_rotates_token(verified):
    login(verified)
    old = refresh_cookie(verified)
    response = verified.post("/api/auth/refresh")
    assert response.status_code == 200
    assert refresh_cookie(verified) != old
    assert verified.get("/api/auth/me").status_code == 200


def test_refresh_reuse_revokes_family(verified):
    login(verified)
    old = refresh_cookie(verified)
    verified.post("/api/auth/refresh")
    verified.cookies.set("refresh_token", old, path="/api/auth/refresh")
    assert verified.post("/api/auth/refresh").status_code == 401
    assert verified.get("/api/auth/me").status_code == 401
    assert verified.post("/api/auth/refresh").status_code == 401


def test_refresh_without_cookie(csrf_client):
    assert csrf_client.post("/api/auth/refresh").status_code == 401


def test_logout_revokes_session(verified):
    login(verified)
    assert verified.post("/api/auth/logout").status_code == 200
    assert verified.get("/api/auth/me").status_code == 401


def test_logout_invalidates_copied_access_token(verified):
    login(verified)
    stolen = verified.cookies.get("access_token")
    verified.post("/api/auth/logout")
    verified.cookies.set("access_token", stolen, path="/")
    assert verified.get("/api/auth/me").status_code == 401


def test_password_reset_flow(verified, mailbox):
    login(verified)
    verified.post("/api/auth/password-reset/request", json={"email": EMAIL})
    token = mailbox(EMAIL)[-1]
    payload = {"token": token, "password": OTHER_PASSWORD}
    assert verified.post("/api/auth/password-reset/confirm", json=payload).status_code == 200
    assert verified.post("/api/auth/password-reset/confirm", json=payload).status_code == 400
    assert verified.get("/api/auth/me").status_code == 401
    assert login(verified).status_code == 401
    assert login(verified, password=OTHER_PASSWORD).status_code == 200


def test_password_reset_request_is_generic(csrf_client, mailbox):
    register(csrf_client)
    known = csrf_client.post("/api/auth/password-reset/request", json={"email": EMAIL})
    unknown = csrf_client.post("/api/auth/password-reset/request", json={"email": "ghost@example.com"})
    assert known.status_code == unknown.status_code == 202
    assert known.json() == unknown.json()
    assert mailbox("ghost@example.com") == []


def test_password_reset_token_cannot_verify_email(csrf_client, mailbox):
    register(csrf_client)
    csrf_client.post("/api/auth/password-reset/request", json={"email": EMAIL})
    reset_token = mailbox(EMAIL)[-1]
    assert csrf_client.post("/api/auth/verify-email", json={"token": reset_token}).status_code == 400


def test_email_bodies_are_encrypted_at_rest(csrf_client, db, mailbox):
    register(csrf_client)
    token = mailbox(EMAIL)[-1]
    assert token not in db.scalar(select(EmailQueueItem.body))
