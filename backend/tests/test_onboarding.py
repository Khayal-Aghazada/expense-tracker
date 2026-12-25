import pytest
from alembic import command
from sqlalchemy import select, text

from app.database import alembic_config
from app.models.audit import AuditLog
from tests.test_account import ACCOUNT, SECOND_EMAIL, signed_in, verify_user
from tests.test_auth import csrf_client, db, login, mailbox, verified

ONBOARDING = f"{ACCOUNT}/onboarding"


def audit_events(db):
    return [entry.event for entry in db.scalars(select(AuditLog).order_by(AuditLog.id))]


def test_requires_authentication(client):
    assert client.get(ONBOARDING).status_code == 401


def test_new_user_starts_incomplete(signed_in):
    assert signed_in.get(ONBOARDING).json() == {"completed": False, "step": 1}
    profile = signed_in.get(f"{ACCOUNT}/profile").json()
    assert (profile["onboarding_completed"], profile["onboarding_step"]) == (False, 1)
    me = signed_in.get("/api/auth/me").json()
    assert (me["onboarding_completed"], me["onboarding_step"]) == (False, 1)


def test_step_is_saved_and_resumed_after_new_sign_in(signed_in):
    assert signed_in.post(f"{ONBOARDING}/step", json={"step": 3}).json() == {"completed": False, "step": 3}
    signed_in.post("/api/auth/logout")
    login(signed_in)
    assert signed_in.get("/api/auth/me").json()["onboarding_step"] == 3


@pytest.mark.parametrize("step", [0, 5, -1])
def test_step_out_of_range_rejected(signed_in, step):
    assert signed_in.post(f"{ONBOARDING}/step", json={"step": step}).status_code == 422


def test_step_after_completion_conflicts(signed_in):
    signed_in.post(f"{ONBOARDING}/complete")
    assert signed_in.post(f"{ONBOARDING}/step", json={"step": 2}).status_code == 409


def test_complete_marks_done_and_audits(signed_in, db):
    assert signed_in.post(f"{ONBOARDING}/complete").json()["completed"] is True
    assert signed_in.get(ONBOARDING).json()["completed"] is True
    assert "onboarding_complete" in audit_events(db)


def test_skip_marks_done_without_deleting_data(signed_in, db):
    card = signed_in.post("/api/cards", json={"label": "Main", "amount": "10.00", "currency": "EUR"}).json()
    assert signed_in.post(f"{ONBOARDING}/skip").json()["completed"] is True
    assert [item["id"] for item in signed_in.get("/api/cards").json()] == [card["id"]]
    assert "onboarding_skip" in audit_events(db)


def test_step_is_audited(signed_in, db):
    signed_in.post(f"{ONBOARDING}/step", json={"step": 2})
    assert "onboarding_step" in audit_events(db)


def test_restart_resets_state(signed_in, db):
    signed_in.post(f"{ONBOARDING}/step", json={"step": 3})
    signed_in.post(f"{ONBOARDING}/complete")
    assert signed_in.post(f"{ONBOARDING}/restart").json() == {"completed": False, "step": 1}
    assert "onboarding_restart" in audit_events(db)


def test_users_are_isolated(signed_in, mailbox):
    signed_in.post(f"{ONBOARDING}/step", json={"step": 4})
    signed_in.post(f"{ONBOARDING}/complete")
    signed_in.post("/api/auth/logout")
    verify_user(signed_in, mailbox, SECOND_EMAIL)
    login(signed_in, email=SECOND_EMAIL)
    assert signed_in.get(ONBOARDING).json() == {"completed": False, "step": 1}
    signed_in.post(f"{ONBOARDING}/skip")
    signed_in.post("/api/auth/logout")
    login(signed_in)
    assert signed_in.get(ONBOARDING).json() == {"completed": True, "step": 4}


def test_wizard_actions_use_the_normal_endpoints(signed_in):
    assert signed_in.patch(f"{ACCOUNT}/profile", json={"language": "ru", "preferred_currency": "USD"}).status_code == 200
    card = signed_in.post("/api/cards", json={"label": "Wallet", "number": "1234", "amount": "100.00", "currency": "USD"}).json()
    payload = {"occurred_at": "2026-01-05T10:00:00", "amount": "25.50", "type": "EXPENSE", "category": "Groceries", "comments": "first", "card_id": card["id"]}
    assert signed_in.post("/api/transactions", json=payload).status_code == 201
    cards = signed_in.get("/api/cards").json()
    assert float(cards[0]["amount"]) == 74.5
    assert cards[0]["number_masked"].endswith("1234")
    assert signed_in.get(f"{ACCOUNT}/profile").json()["preferred_currency"] == "USD"


def test_migration_marks_existing_users_completed(engine):
    config = alembic_config()
    config.attributes["engine"] = engine
    command.upgrade(config, "0019")
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO users (email, password_hash, is_verified, is_active, preferred_currency, language, reminder_days, totp_enabled, failed_logins, lockout_level, created_at)"
                " VALUES ('old@example.com', 'x', 1, 1, 'EUR', 'en', 3, 0, 0, 0, '2025-01-01 00:00:00')"
            )
        )
    command.upgrade(config, "head")
    with engine.connect() as connection:
        row = connection.execute(text("SELECT onboarding_completed, onboarding_step FROM users")).one()
    assert (bool(row[0]), row[1]) == (True, 1)
