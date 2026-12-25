from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.crypto import Cipher
from app.core.timeutil import VIENNA, vienna_today
from app.database import build_session_factory
from app.main import create_app
from app.models.email_queue import EmailQueueItem
from app.models.job_lock import JobLock
from app.models.recurring import RecurringBill
from app.models.reminder_log import ReminderLog
from app.models.user import User
from app.services.reminder import ReminderKind, ReminderService, classify
from app.services.scheduler import Scheduler, month_before, monthly_key, reminder_key, week_before, weekly_key
from tests.test_auth import csrf_client, db, login, mailbox, verified
from tests.test_balance import signed_in
from tests.test_recurring import RECURRING, create_bill

REPORT_SUBJECT = "Your expense report"


def vienna(year, month, day, hour=0, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=VIENNA)


def days(offset):
    return (vienna_today() + timedelta(days=offset)).isoformat()


def queued(db, subject=None):
    db.expire_all()
    query = select(func.count()).select_from(EmailQueueItem)
    if subject:
        query = query.where(EmailQueueItem.subject == subject)
    return db.scalar(query)


def user_of(db):
    return db.scalar(select(User))


def reminders_for(db, settings):
    return ReminderService(db, Cipher(settings.fernet_key_list), user_of(db))


def make_scheduler(migrated_engine, settings):
    return Scheduler(build_session_factory(migrated_engine), settings, Cipher(settings.fernet_key_list))


def bill_at(offset, paid=False):
    return RecurringBill(next_occurrence=vienna_today() + timedelta(days=offset), paid=paid, active=True)


def test_classify():
    today = vienna_today()
    assert classify(bill_at(-1), today, 3) is ReminderKind.OVERDUE
    assert classify(bill_at(0), today, 0) is ReminderKind.DUE
    assert classify(bill_at(3), today, 3) is ReminderKind.UPCOMING
    assert classify(bill_at(4), today, 3) is None
    assert classify(bill_at(1), today, 0) is None
    assert classify(bill_at(-1, paid=True), today, 3) is None


def test_reminders_batched_per_kind_and_idempotent(signed_in, db, settings):
    for offset in (-2, -1, 0, 2):
        create_bill(signed_in, title=f"Bill {offset}", next_occurrence=days(offset))
    service = reminders_for(db, settings)
    before = queued(db)
    assert service.send() == 3
    assert queued(db) == before + 3
    assert db.scalar(select(func.count()).select_from(ReminderLog)) == 3
    assert service.send() == 0
    assert queued(db) == before + 3


def test_force_resends_without_duplicating_log(signed_in, db, settings):
    create_bill(signed_in, next_occurrence=days(-1))
    service = reminders_for(db, settings)
    service.send()
    assert service.send(force=True) == 1
    assert db.scalar(select(func.count()).select_from(ReminderLog)) == 1


def test_paid_and_inactive_are_skipped(signed_in, db, settings):
    paid = create_bill(signed_in, next_occurrence=days(-1))
    signed_in.post(f"{RECURRING}/{paid['id']}/pay")
    create_bill(signed_in, next_occurrence=days(-1), active=False)
    assert reminders_for(db, settings).send() == 0


def test_manual_send_endpoint_forces(signed_in, db):
    before = queued(db)
    create_bill(signed_in, next_occurrence=days(0))
    assert signed_in.post(f"{RECURRING}/reminders/send").json() == {"sent": 1}
    assert signed_in.post(f"{RECURRING}/reminders/send").json() == {"sent": 1}
    assert queued(db) == before + 2


def test_reminder_days_zero_disables_early_mail(signed_in, db, settings):
    create_bill(signed_in, next_occurrence=days(1))
    user = user_of(db)
    user.reminder_days = 0
    db.commit()
    assert reminders_for(db, settings).send() == 0


def test_period_keys():
    assert reminder_key(vienna(2026, 10, 28, 7, 59)) == "2026-10-27"
    assert reminder_key(vienna(2026, 10, 28, 8, 0)) == "2026-10-28"
    assert weekly_key(vienna(2026, 10, 28, 12)) == "2026-10-26"
    assert monthly_key(vienna(2026, 10, 28, 12)) == "2026-10-01"


def test_report_ranges():
    week = week_before("2026-10-26")
    assert (week.date_from.isoformat(), week.date_to.isoformat()) == ("2026-10-19", "2026-10-25")
    month = month_before("2026-01-01")
    assert (month.date_from.isoformat(), month.date_to.isoformat()) == ("2025-12-01", "2025-12-31")


def test_tick_runs_each_period_once(signed_in, db, migrated_engine, settings):
    scheduler = make_scheduler(migrated_engine, settings)
    moment = vienna(2026, 11, 2, 9)
    scheduler.tick(moment)
    first = queued(db, REPORT_SUBJECT)
    assert first == 2
    scheduler.tick(moment + timedelta(minutes=1))
    assert queued(db, REPORT_SUBJECT) == first


def test_missed_period_catches_up_once(signed_in, db, migrated_engine, settings):
    scheduler = make_scheduler(migrated_engine, settings)
    scheduler.tick(vienna(2026, 11, 2, 9))
    before = queued(db, REPORT_SUBJECT)
    scheduler.tick(vienna(2026, 12, 9, 9))
    assert queued(db, REPORT_SUBJECT) == before + 2


def test_held_lock_blocks_job(signed_in, db, migrated_engine, settings):
    now = datetime.now(timezone.utc)
    for name in ("weekly_report", "monthly_report"):
        db.add(JobLock(name=name, owner="other", locked_until=now + timedelta(minutes=5)))
    db.commit()
    make_scheduler(migrated_engine, settings).tick(now)
    assert queued(db, REPORT_SUBJECT) == 0


def test_expired_lock_is_taken_over(signed_in, db, migrated_engine, settings):
    now = datetime.now(timezone.utc)
    db.add(JobLock(name="weekly_report", owner="dead", locked_until=now - timedelta(minutes=5)))
    db.commit()
    make_scheduler(migrated_engine, settings).tick(now)
    assert queued(db, REPORT_SUBJECT) >= 1
    assert db.get(JobLock, "weekly_report").owner is None


def test_scheduler_runs_in_app_lifecycle(settings, migrated_engine):
    enabled = settings.model_copy(update={"scheduler_enabled": True})
    with TestClient(create_app(enabled, migrated_engine), base_url="http://localhost") as client:
        assert client.get("/health").status_code == 200
    with Session(migrated_engine) as session:
        assert session.get(JobLock, "reminders") is not None
