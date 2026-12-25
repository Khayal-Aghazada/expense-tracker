import pytest
from sqlalchemy import func, select

from app.core.timeutil import utc_now
from app.core.totp import code_for_step, current_step
from app.models.email_queue import EmailQueueItem
from tests.test_auth import EMAIL, OTHER_PASSWORD, PASSWORD, csrf_client, db, login, mailbox, register, verified

SECOND_EMAIL = "second@example.com"
NEW_EMAIL = "renamed@example.com"
ACCOUNT = "/api/account"


def verify_user(client, mailbox, email, password=PASSWORD):
    register(client, email=email, password=password)
    client.post("/api/auth/verify-email", json={"token": mailbox(email)[-1]})


@pytest.fixture
def signed_in(verified):
    login(verified)
    return verified


def enable_totp(client):
    secret = client.post(f"{ACCOUNT}/totp/setup").json()["secret"]
    step = current_step(utc_now().timestamp())
    response = client.post(f"{ACCOUNT}/totp/enable", json={"code": code_for_step(secret, step)})
    return secret, step, response


def test_account_requires_authentication(client):
    assert client.get(f"{ACCOUNT}/profile").status_code == 401


def test_profile_update(signed_in):
    response = signed_in.patch(f"{ACCOUNT}/profile", json={"full_name": "Ada", "preferred_currency": "USD", "reminder_days": 5})
    assert response.status_code == 200
    assert response.json()["full_name"] == "Ada"
    assert signed_in.get(f"{ACCOUNT}/profile").json()["reminder_days"] == 5


def test_language_defaults_to_english(signed_in):
    assert signed_in.get(f"{ACCOUNT}/profile").json()["language"] == "en"


def test_language_update_keeps_other_fields(signed_in):
    signed_in.patch(f"{ACCOUNT}/profile", json={"full_name": "Ada", "preferred_currency": "USD", "reminder_days": 5})
    response = signed_in.patch(f"{ACCOUNT}/profile", json={"language": "ru"})
    assert response.status_code == 200
    profile = signed_in.get(f"{ACCOUNT}/profile").json()
    assert (profile["language"], profile["full_name"], profile["preferred_currency"], profile["reminder_days"]) == ("ru", "Ada", "USD", 5)


@pytest.mark.parametrize("payload", [{"preferred_currency": "usd"}, {"language": "de"}, {"language": None}, {"language": "RU"}, {"reminder_days": -1}, {"reminder_days": 99}, {"preferred_currency": None}, {"user_id": 2}])
def test_profile_rejects_invalid(signed_in, payload):
    assert signed_in.patch(f"{ACCOUNT}/profile", json=payload).status_code == 422


def test_password_change_requires_current_password(signed_in):
    response = signed_in.post(f"{ACCOUNT}/password", json={"current_password": "wrong-password-x", "new_password": OTHER_PASSWORD})
    assert response.status_code == 403
    assert signed_in.get(f"{ACCOUNT}/profile").status_code == 200


def test_password_change_revokes_sessions(signed_in):
    response = signed_in.post(f"{ACCOUNT}/password", json={"current_password": PASSWORD, "new_password": OTHER_PASSWORD})
    assert response.status_code == 200
    assert signed_in.get(f"{ACCOUNT}/profile").status_code == 401
    assert login(signed_in, password=PASSWORD).status_code == 401
    assert login(signed_in, password=OTHER_PASSWORD).status_code == 200


def test_email_change_flow(signed_in, mailbox, db):
    response = signed_in.post(f"{ACCOUNT}/email", json={"new_email": NEW_EMAIL, "password": PASSWORD})
    assert response.status_code == 202
    assert signed_in.get(f"{ACCOUNT}/profile").status_code == 401
    assert login(signed_in, email=NEW_EMAIL).status_code == 403
    signed_in.post("/api/auth/verify-email", json={"token": mailbox(NEW_EMAIL)[-1]})
    assert login(signed_in, email=NEW_EMAIL).status_code == 200
    assert db.scalar(select(func.count()).select_from(EmailQueueItem).where(EmailQueueItem.to_address == EMAIL)) == 2


def test_email_change_to_taken_address_is_indistinguishable(signed_in, mailbox, db):
    verify_user(signed_in, mailbox, SECOND_EMAIL)
    login(signed_in)
    response = signed_in.post(f"{ACCOUNT}/email", json={"new_email": SECOND_EMAIL, "password": PASSWORD})
    assert response.status_code == 202
    assert login(signed_in).status_code == 200


def test_email_change_requires_password(signed_in):
    response = signed_in.post(f"{ACCOUNT}/email", json={"new_email": NEW_EMAIL, "password": "wrong-password-x"})
    assert response.status_code == 403


def test_sessions_listed_and_revoked(signed_in):
    sessions = signed_in.get(f"{ACCOUNT}/sessions").json()
    assert len(sessions) == 1 and sessions[0]["is_current"] is True
    assert signed_in.delete(f"{ACCOUNT}/sessions/{sessions[0]['family_id']}").status_code == 200
    assert signed_in.get(f"{ACCOUNT}/profile").status_code == 401


def test_sign_out_everywhere(signed_in):
    assert signed_in.delete(f"{ACCOUNT}/sessions").status_code == 200
    assert signed_in.get(f"{ACCOUNT}/profile").status_code == 401


def test_revoking_other_users_session_is_not_found(signed_in, mailbox):
    foreign = signed_in.get(f"{ACCOUNT}/sessions").json()[0]["family_id"]
    signed_in.post("/api/auth/logout")
    verify_user(signed_in, mailbox, SECOND_EMAIL)
    login(signed_in, email=SECOND_EMAIL)
    assert signed_in.delete(f"{ACCOUNT}/sessions/{foreign}").status_code == 404


def test_totp_enable_returns_recovery_codes(signed_in):
    _, _, response = enable_totp(signed_in)
    assert response.status_code == 200
    assert len(set(response.json()["codes"])) == 10
    assert signed_in.get(f"{ACCOUNT}/profile").json()["totp_enabled"] is True


def test_totp_enable_rejects_wrong_code(signed_in):
    signed_in.post(f"{ACCOUNT}/totp/setup")
    assert signed_in.post(f"{ACCOUNT}/totp/enable", json={"code": "000000"}).status_code == 400


def test_totp_setup_conflicts_when_enabled(signed_in):
    enable_totp(signed_in)
    assert signed_in.post(f"{ACCOUNT}/totp/setup").status_code == 409


def test_login_requires_totp_code(signed_in):
    secret, step, _ = enable_totp(signed_in)
    signed_in.post("/api/auth/logout")
    assert login(signed_in).status_code == 428
    assert login_with(signed_in, "123456").status_code == 401
    assert login_with(signed_in, code_for_step(secret, step)).status_code == 401
    assert login_with(signed_in, code_for_step(secret, step + 1)).status_code == 200


def test_recovery_code_is_single_use(signed_in):
    _, _, response = enable_totp(signed_in)
    code = response.json()["codes"][0]
    signed_in.post("/api/auth/logout")
    assert login_with(signed_in, code).status_code == 200
    signed_in.post("/api/auth/logout")
    assert login_with(signed_in, code).status_code == 401


def test_totp_disable_requires_password(signed_in):
    enable_totp(signed_in)
    assert signed_in.post(f"{ACCOUNT}/totp/disable", json={"password": "wrong-password-x"}).status_code == 403
    assert signed_in.post(f"{ACCOUNT}/totp/disable", json={"password": PASSWORD}).status_code == 200
    signed_in.post("/api/auth/logout")
    assert login(signed_in).status_code == 200


def test_audit_log_lists_own_events_newest_first(signed_in):
    signed_in.post(f"{ACCOUNT}/password", json={"current_password": PASSWORD, "new_password": OTHER_PASSWORD})
    login(signed_in, password=OTHER_PASSWORD)
    events = [entry["event"] for entry in signed_in.get(f"{ACCOUNT}/audit").json()]
    assert events[0] == "login_success"
    assert "password_changed" in events


def test_audit_log_is_paginated(signed_in):
    assert len(signed_in.get(f"{ACCOUNT}/audit", params={"limit": 1}).json()) == 1
    assert signed_in.get(f"{ACCOUNT}/audit", params={"limit": 101}).status_code == 422


def test_notepad_roundtrip_and_isolation(signed_in, mailbox):
    assert signed_in.get(f"{ACCOUNT}/notepad").json() == {"content": "", "updated_at": None}
    assert signed_in.put(f"{ACCOUNT}/notepad", json={"content": "coffee 3.50"}).status_code == 200
    assert signed_in.put(f"{ACCOUNT}/notepad", json={"content": "coffee 4.00"}).json()["content"] == "coffee 4.00"
    signed_in.post("/api/auth/logout")
    verify_user(signed_in, mailbox, SECOND_EMAIL)
    login(signed_in, email=SECOND_EMAIL)
    assert signed_in.get(f"{ACCOUNT}/notepad").json()["content"] == ""


def test_notepad_rejects_oversized_content(signed_in):
    assert signed_in.put(f"{ACCOUNT}/notepad", json={"content": "x" * 100_001}).status_code == 422


def login_with(client, code):
    response = client.post("/api/auth/login", json={"email": EMAIL, "password": PASSWORD, "totp_code": code})
    if "csrf_token" in client.cookies:
        client.headers["X-CSRF-Token"] = client.cookies["csrf_token"]
    return response
