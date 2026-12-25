from decimal import Decimal

import pytest
from alembic import command
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.crypto import Cipher
from app.core.errors import NotFoundError
from app.core.timeutil import vienna_today
from app.database import alembic_config
from app.models.goal import Goal
from app.models.user import User
from app.schemas.goal import GoalWrite
from app.services.goal import GoalService
from tests.test_auth import csrf_client, db, login, mailbox, verified
from tests.test_balance import signed_in

GOALS = "/api/goals"


def goal_payload(**overrides):
    return {"title": "Laptop", "needed": "1000.00", "have": "250.00", "target_date": "2027-06-01", "comments": "Work machine", **overrides}


def create_goal(client, **overrides):
    response = client.post(GOALS, json=goal_payload(**overrides))
    assert response.status_code == 201
    return response.json()


def test_goals_require_authentication(client):
    assert client.get(GOALS).status_code == 401


def test_goal_is_created_and_listed(signed_in):
    goal = create_goal(signed_in)
    assert goal["needed"] == "1000.00"
    assert goal["have"] == "250.00"
    assert goal["achieved"] is False
    assert goal["end_date"] is None
    assert signed_in.get(GOALS).json() == [goal]


def test_have_defaults_to_zero_and_comment_is_optional(signed_in):
    response = signed_in.post(GOALS, json={"title": "Trip", "needed": "10.00", "target_date": "2027-01-01"})
    assert response.json()["have"] == "0.00"
    assert response.json()["comments"] is None


@pytest.mark.parametrize(
    "overrides",
    [{"title": ""}, {"needed": "0"}, {"needed": "-5"}, {"have": "-1"}, {"target_date": None}, {"needed": "1.234"}, {"comments": "x" * 1001}, {"extra": 1}],
)
def test_goal_rejects_invalid(signed_in, overrides):
    assert signed_in.post(GOALS, json=goal_payload(**overrides)).status_code == 422


def test_goal_requires_target_date(signed_in):
    payload = goal_payload()
    del payload["target_date"]
    assert signed_in.post(GOALS, json=payload).status_code == 422


def test_goal_update(signed_in):
    goal = create_goal(signed_in)
    response = signed_in.put(f"{GOALS}/{goal['id']}", json=goal_payload(have="400.00", title="Laptop Pro"))
    assert response.status_code == 200
    assert (response.json()["title"], response.json()["have"]) == ("Laptop Pro", "400.00")


def test_comment_is_encrypted_at_rest(signed_in, db):
    create_goal(signed_in, comments="private note")
    stored = db.scalar(select(Goal.comments))
    assert stored is not None and "private note" not in stored


def test_achieve_sets_end_date_once(signed_in):
    goal = create_goal(signed_in)
    first = signed_in.post(f"{GOALS}/{goal['id']}/achieve")
    assert first.status_code == 200
    assert first.json()["achieved"] is True
    assert first.json()["end_date"] == vienna_today().isoformat()
    assert signed_in.post(f"{GOALS}/{goal['id']}/achieve").status_code == 409


def test_achieved_goal_cannot_be_edited(signed_in):
    goal = create_goal(signed_in)
    signed_in.post(f"{GOALS}/{goal['id']}/achieve")
    assert signed_in.put(f"{GOALS}/{goal['id']}", json=goal_payload()).status_code == 409


def test_status_filter(signed_in):
    open_goal = create_goal(signed_in, title="Open")
    done = create_goal(signed_in, title="Done")
    signed_in.post(f"{GOALS}/{done['id']}/achieve")
    assert [goal["id"] for goal in signed_in.get(GOALS, params={"status": "open"}).json()] == [open_goal["id"]]
    assert [goal["id"] for goal in signed_in.get(GOALS, params={"status": "achieved"}).json()] == [done["id"]]
    assert signed_in.get(GOALS, params={"status": "bogus"}).status_code == 422


def test_goal_delete(signed_in):
    goal = create_goal(signed_in)
    assert signed_in.delete(f"{GOALS}/{goal['id']}").status_code == 204
    assert signed_in.get(f"{GOALS}/{goal['id']}").status_code == 404


def test_goals_are_user_scoped(migrated_engine, settings):
    with Session(migrated_engine) as session:
        users = [User(email=f"goal{index}@example.com", password_hash="x") for index in range(2)]
        session.add_all(users)
        session.commit()
        cipher = Cipher(settings.fernet_key_list)
        first, second = (GoalService(session, cipher, user) for user in users)
        created = first.create(GoalWrite(title="Mine", needed=Decimal("10"), target_date="2027-01-01"))
        assert second.list_all(None) == []
        for action in (second.get, second.achieve, second.delete):
            with pytest.raises(NotFoundError):
                action(created.id)
        with pytest.raises(NotFoundError):
            second.update(created.id, GoalWrite(title="Hijack", needed=Decimal("10"), target_date="2027-01-01"))
        assert first.get(created.id).title == "Mine"


def test_goal_currency_defaults_to_preferred_currency(signed_in):
    signed_in.patch("/api/account/profile", json={"full_name": "Ada", "preferred_currency": "AZN", "reminder_days": 5})
    assert create_goal(signed_in)["currency"] == "AZN"
    assert create_goal(signed_in, currency="USD")["currency"] == "USD"


def test_goal_currency_can_change_and_is_validated(signed_in):
    goal = create_goal(signed_in)
    assert goal["currency"] == "EUR"
    updated = signed_in.put(f"{GOALS}/{goal['id']}", json=goal_payload(currency="AZN")).json()
    assert updated["currency"] == "AZN"
    kept = signed_in.put(f"{GOALS}/{goal['id']}", json=goal_payload(title="Renamed")).json()
    assert kept["currency"] == "AZN"
    assert signed_in.post(GOALS, json=goal_payload(currency="GBP")).status_code == 422


def test_goal_totals_convert_open_goals_to_preferred_currency(signed_in):
    create_goal(signed_in, needed="100.00", have="40.00", currency="EUR")
    create_goal(signed_in, needed="200.00", have="100.00", currency="AZN")
    create_goal(signed_in, needed="10.00", have="20.00", currency="USD")
    done = create_goal(signed_in, needed="999.00", have="0.00")
    signed_in.post(f"{GOALS}/{done['id']}/achieve")
    totals = signed_in.get(f"{GOALS}/totals").json()
    assert totals == {"currency": "EUR", "needed": "218.52", "saved": "113.15", "remaining": "114.63"}


def test_goal_totals_are_empty_without_open_goals(signed_in):
    assert signed_in.get(f"{GOALS}/totals").json() == {"currency": "EUR", "needed": "0.00", "saved": "0.00", "remaining": "0.00"}


def test_migration_gives_existing_goals_owner_preferred_currency(engine):
    config = alembic_config()
    config.attributes["engine"] = engine
    command.upgrade(config, "0009")
    with Session(engine) as db:
        db.execute(
            text(
                "INSERT INTO users (email, password_hash, is_verified, is_active, preferred_currency, reminder_days, totp_enabled, failed_logins, lockout_level, created_at) VALUES "
                "('a@example.com', 'x', 0, 1, 'AZN', 3, 0, 0, 0, '2026-01-01 00:00:00'), ('b@example.com', 'x', 0, 1, 'USD', 3, 0, 0, 0, '2026-01-01 00:00:00')"
            )
        )
        db.commit()
        db.execute(
            text(
                "INSERT INTO goals (user_id, title, needed, have, target_date, created_at) VALUES "
                "(1, 'A', 100, 0, '2027-01-01', '2026-01-01 00:00:00'), (2, 'B', 100, 0, '2027-01-01', '2026-01-01 00:00:00')"
            )
        )
        db.commit()
    command.upgrade(config, "head")
    with Session(engine) as db:
        assert [goal.currency for goal in db.scalars(select(Goal).order_by(Goal.id))] == ["AZN", "USD"]
