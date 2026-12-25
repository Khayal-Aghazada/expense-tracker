import asyncio
import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.core.crypto import Cipher
from app.core.timeutil import VIENNA, utc_now
from app.models.user import User
from app.repositories.job_lock import JobLockRepository
from app.repositories.user import UserRepository
from app.schemas.period import RequiredRange
from app.services.backup import create_archive, prune_backups
from app.services.currency import CurrencyService, RateSource
from app.services.email import EmailService, deliver_pending
from app.services.notification import NotificationService
from app.services.reminder import ReminderService
from app.services.report import ReportService
from app.services.transaction import TransactionService

logger = logging.getLogger("app.scheduler")

TICK_SECONDS = 60
LOCK_TTL = timedelta(minutes=10)
REMINDER_TIME = time(8, 0)
DAYS_PER_WEEK = 7
MAX_ATTEMPTS = 3

Action = Callable[[Session, User], None]
Targets = set[int] | None


@dataclass(frozen=True)
class Job:
    name: str
    key: Callable[[datetime], str | None]
    run: Callable[[str | None, Targets], list[int]]


def reminder_key(moment: datetime) -> str:
    day = moment.date() if moment.time() >= REMINDER_TIME else moment.date() - timedelta(days=1)
    return day.isoformat()


def weekly_key(moment: datetime) -> str:
    return (moment.date() - timedelta(days=moment.weekday())).isoformat()


def monthly_key(moment: datetime) -> str:
    return moment.date().replace(day=1).isoformat()


def week_before(key: str) -> RequiredRange:
    monday = date.fromisoformat(key)
    return RequiredRange(date_from=monday - timedelta(days=DAYS_PER_WEEK), date_to=monday - timedelta(days=1))


def month_before(key: str) -> RequiredRange:
    first = date.fromisoformat(key)
    last = first - timedelta(days=1)
    return RequiredRange(date_from=last.replace(day=1), date_to=last)


def daily_key(moment: datetime) -> str:
    return moment.date().isoformat()


def always(_moment: datetime) -> None:
    return None


class Scheduler:
    def __init__(self, session_factory: sessionmaker, settings: Settings, cipher: Cipher):
        self.session_factory = session_factory
        self.settings = settings
        self.cipher = cipher
        self.owner = uuid.uuid4().hex
        self.stopping = asyncio.Event()
        self.task: asyncio.Task | None = None
        self.retries: dict[tuple[str, str | None], dict[int, int]] = {}
        self.jobs = (
            Job("email_delivery", always, self._deliver),
            Job("reminders", reminder_key, self._remind),
            Job("weekly_report", weekly_key, lambda key, only: self._report(week_before(key), only)),
            Job("daily_backup", daily_key, self._backup),
            Job("monthly_report", monthly_key, lambda key, only: self._report(month_before(key), only, monthly=True)),
        )

    def start(self) -> None:
        self.task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self.stopping.set()
        if self.task is not None:
            await self.task

    def tick(self, now: datetime | None = None) -> None:
        moment = (now or utc_now()).astimezone(VIENNA)
        for job in self.jobs:
            self._run(job, moment)

    async def _loop(self) -> None:
        while not self.stopping.is_set():
            await asyncio.to_thread(self.tick)
            try:
                await asyncio.wait_for(self.stopping.wait(), TICK_SECONDS)
            except asyncio.TimeoutError:
                pass

    def _run(self, job: Job, moment: datetime) -> None:
        key = job.key(moment)
        if not self._acquire(job.name):
            return
        completed = None
        try:
            if key is None or self._last_period(job.name) != key:
                completed = key if self._attempt(job, key) else None
        except Exception as exc:
            logger.error("Job %s failed: %s", job.name, type(exc).__name__)
        finally:
            self._release(job.name, completed)

    def _attempt(self, job: Job, key: str | None) -> bool:
        slot = (job.name, key)
        for stale in [other for other in self.retries if other[0] == job.name and other != slot]:
            logger.error("Job %s abandoned retries for period %s", job.name, stale[1])
            del self.retries[stale]
        attempts = self.retries.pop(slot, {})
        failed = job.run(key, set(attempts) if attempts else None)
        pending = {}
        for user_id in failed:
            count = attempts.get(user_id, 0) + 1
            if count >= MAX_ATTEMPTS:
                logger.error("Job %s failed for user %s after %s attempts", job.name, user_id, count)
            else:
                pending[user_id] = count
        if pending:
            self.retries[slot] = pending
        return not pending

    def _acquire(self, name: str) -> bool:
        now = utc_now()
        with self.session_factory() as session:
            return JobLockRepository(session).acquire(name, self.owner, now, now + LOCK_TTL)

    def _last_period(self, name: str) -> str | None:
        with self.session_factory() as session:
            return JobLockRepository(session).last_period(name)

    def _release(self, name: str, period: str | None) -> None:
        with self.session_factory() as session:
            JobLockRepository(session).release(name, self.owner, period)

    def _deliver(self, _key: str | None, _only: Targets) -> list[int]:
        deliver_pending(self.session_factory, self.settings, self.cipher)
        return []

    def _backup(self, _key: str | None, _only: Targets) -> list[int]:
        try:
            archive = create_archive(self.settings)
            removed = prune_backups(self.settings)
            logger.info("Backup created: %s (removed %s old)", archive.name, removed)
        except Exception as exc:
            logger.error("Backup failed: %s", type(exc).__name__)
        return []

    def _remind(self, _key: str | None, only: Targets) -> list[int]:
        def remind(session: Session, user: User) -> None:
            ReminderService(session, self.cipher, user).send()
            NotificationService.for_user(session, user).sync()

        return self._for_each_user(remind, only)

    def _report(self, period: RequiredRange, only: Targets, monthly: bool = False) -> list[int]:
        def send(session: Session, user: User) -> None:
            transactions = TransactionService(session, self.cipher, user.id)
            currency = CurrencyService(session, user.id, RateSource())
            reports = ReportService(session, user, transactions, currency, EmailService(session, self.cipher))
            if monthly:
                reports.email_monthly(period)
            else:
                reports.email(period, None)

        return self._for_each_user(send, only)

    def _for_each_user(self, action: Action, only: Targets) -> list[int]:
        with self.session_factory() as session:
            user_ids = [user.id for user in UserRepository(session).list_deliverable() if only is None or user.id in only]
        failed = []
        for user_id in user_ids:
            with self.session_factory() as session:
                try:
                    action(session, UserRepository(session).get_by_id(user_id))
                except Exception as exc:
                    session.rollback()
                    logger.error("Scheduled job failed for user %s: %s", user_id, type(exc).__name__)
                    failed.append(user_id)
        return failed
