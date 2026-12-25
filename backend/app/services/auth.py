from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings
from app.core.crypto import Cipher
from app.core.errors import BadRequestError, ForbiddenError, TooManyRequestsError, TotpRequiredError, UnauthorizedError
from app.core.ratelimit import RateLimiter
from app.core.security import (
    REFRESH_TOKEN_TTL,
    decode_access_token,
    dummy_password_hash,
    encode_access_token,
    hash_password,
    hash_token,
    new_token,
    verify_password,
)
from app.core.timeutil import from_storage, utc_now
from app.models.session import AuthSession
from app.models.token import TokenPurpose
from app.models.user import User
from app.repositories.rate_limit import RateLimitRepository
from app.repositories.session import SessionRepository
from app.repositories.token import TokenRepository
from app.repositories.user import UserRepository
from app.services.audit import AuditEvent, AuditService
from app.services.token_mail import TokenMailer
from app.services.totp import TotpService

MAX_FAILED_LOGINS = 5
LOCKOUT_BASE = timedelta(minutes=15)
MAX_LOCKOUT_LEVEL = 6
USER_AGENT_MAX_LENGTH = 255


@dataclass(frozen=True)
class IssuedSession:
    access_token: str
    refresh_token: str
    user: User


@dataclass(frozen=True)
class Principal:
    user: User
    session_id: str


def _is_usable(user: User) -> bool:
    return user.is_verified and user.is_active


def _is_locked(user: User) -> bool:
    return user.locked_until is not None and from_storage(user.locked_until) > utc_now()


class AuthService:
    def __init__(self, session: Session, settings: Settings, cipher: Cipher):
        self.session = session
        self.settings = settings
        self.users = UserRepository(session)
        self.sessions = SessionRepository(session)
        self.tokens = TokenRepository(session)
        self.limiter = RateLimiter(RateLimitRepository(session))
        self.mailer = TokenMailer(session, settings, cipher)
        self.totp = TotpService(session, cipher)
        self.audit = AuditService(session)

    def register(self, email: str, password: str, full_name: str | None, ip: str | None) -> None:
        self._enforce_rate_limit("register", ip, email)
        password_hash = hash_password(password)
        if self.users.get_by_email(email) is None:
            self._create_user(email, password_hash, full_name)

    def verify_email(self, raw_token: str) -> None:
        user = self._consume_token(raw_token, TokenPurpose.VERIFY_EMAIL)
        user.is_verified = True
        self.session.commit()

    def resend_verification(self, email: str, ip: str | None) -> None:
        self._enforce_rate_limit("resend", ip, email)
        user = self.users.get_by_email(email)
        if user is not None and user.is_active and not user.is_verified:
            self.mailer.send(user, TokenPurpose.VERIFY_EMAIL)
        self.session.commit()

    def request_password_reset(self, email: str, ip: str | None) -> None:
        self._enforce_rate_limit("reset", ip, email)
        user = self.users.get_by_email(email)
        if user is not None and user.is_active:
            self.mailer.send(user, TokenPurpose.RESET_PASSWORD)
        self.session.commit()

    def reset_password(self, raw_token: str, password: str, ip: str | None) -> None:
        self._enforce_rate_limit("reset", ip)
        user = self._consume_token(raw_token, TokenPurpose.RESET_PASSWORD)
        user.password_hash = hash_password(password)
        self._clear_lockout(user)
        self.sessions.delete_for_user(user.id)
        self.audit.record(AuditEvent.PASSWORD_CHANGED, ip, user.id)
        self.session.commit()

    def login(self, email: str, password: str, totp_code: str | None, ip: str | None, user_agent: str | None) -> IssuedSession:
        self._enforce_rate_limit("login", ip, email)
        user = self.users.get_by_email(email)
        password_matches = self._password_matches(user, password)
        locked = user is not None and _is_locked(user)
        if user is None or locked or not password_matches:
            self._fail_login(user, ip, count=user is not None and not locked)
        if not _is_usable(user):
            raise ForbiddenError()
        self._verify_second_factor(user, totp_code, ip)
        self._clear_lockout(user)
        issued = self._issue_session(user, user_agent)
        self.audit.record(AuditEvent.LOGIN_SUCCESS, ip, user.id)
        self.session.commit()
        return issued

    def refresh(self, raw_token: str, ip: str | None, user_agent: str | None) -> IssuedSession:
        record = self.sessions.find_by_token_hash(hash_token(raw_token))
        if record is None:
            raise UnauthorizedError()
        now = utc_now()
        user = self.users.get_by_id(record.user_id)
        if record.revoked_at is not None or from_storage(record.expires_at) <= now or user is None or not _is_usable(user):
            self._reject_session(record, ip)
        record.revoked_at = now
        self.sessions.delete_expired(user.id, now)
        issued = self._issue_session(user, user_agent, record.family_id)
        self.session.commit()
        return issued

    def logout(self, principal: Principal, ip: str | None) -> None:
        self.sessions.delete_family(principal.user.id, principal.session_id)
        self.audit.record(AuditEvent.SESSION_REVOKED, ip, principal.user.id)
        self.session.commit()

    def authenticate(self, access_token: str) -> Principal:
        claims = decode_access_token(access_token, self.settings.secret_key)
        if claims is None:
            raise UnauthorizedError()
        user = self.users.get_by_id(claims.user_id)
        if user is None or not _is_usable(user) or not self.sessions.is_active(user.id, claims.session_id, utc_now()):
            raise UnauthorizedError()
        return Principal(user=user, session_id=claims.session_id)

    def _enforce_rate_limit(self, scope: str, ip: str | None, account: str | None = None) -> None:
        exceeded = self.limiter.hit(scope, ip, account)
        self.session.commit()
        if exceeded:
            raise TooManyRequestsError()

    def _create_user(self, email: str, password_hash: str, full_name: str | None) -> None:
        auto_verify = self.settings.debug and self.settings.auto_verify_in_debug
        try:
            user = self.users.add(User(email=email, password_hash=password_hash, full_name=full_name, is_verified=auto_verify))
            if not auto_verify:
                self.mailer.send(user, TokenPurpose.VERIFY_EMAIL)
            self.session.commit()
        except IntegrityError:
            self.session.rollback()

    def _consume_token(self, raw_token: str, purpose: TokenPurpose) -> User:
        token = self.tokens.find_valid(hash_token(raw_token), purpose, utc_now())
        user = self.users.get_by_id(token.user_id) if token is not None else None
        if token is None or user is None:
            raise BadRequestError()
        token.used_at = utc_now()
        return user

    def _verify_second_factor(self, user: User, totp_code: str | None, ip: str | None) -> None:
        if not user.totp_enabled:
            return
        if totp_code is None:
            raise TotpRequiredError()
        if not self.totp.check_login(user, totp_code):
            self._fail_login(user, ip, count=True)

    @staticmethod
    def _password_matches(user: User | None, password: str) -> bool:
        stored_hash = user.password_hash if user is not None else dummy_password_hash()
        return verify_password(stored_hash, password) and user is not None

    def _fail_login(self, user: User | None, ip: str | None, count: bool) -> None:
        if count:
            self._register_failure(user)
        self.audit.record(AuditEvent.LOGIN_FAILED, ip, user.id if user is not None else None)
        self.session.commit()
        raise UnauthorizedError()

    @staticmethod
    def _register_failure(user: User) -> None:
        user.failed_logins += 1
        if user.failed_logins >= MAX_FAILED_LOGINS:
            user.locked_until = utc_now() + LOCKOUT_BASE * 2**user.lockout_level
            user.lockout_level = min(user.lockout_level + 1, MAX_LOCKOUT_LEVEL)
            user.failed_logins = 0

    @staticmethod
    def _clear_lockout(user: User) -> None:
        user.failed_logins = 0
        user.lockout_level = 0
        user.locked_until = None

    def _issue_session(self, user: User, user_agent: str | None, family_id: str | None = None) -> IssuedSession:
        family_id = family_id or uuid4().hex
        raw_token = new_token()
        now = utc_now()
        self._store_session(user, family_id, raw_token, user_agent, now)
        access_token = encode_access_token(user.id, family_id, self.settings.secret_key, now)
        return IssuedSession(access_token=access_token, refresh_token=raw_token, user=user)

    def _store_session(self, user: User, family_id: str, raw_token: str, user_agent: str | None, now: datetime) -> None:
        self.sessions.add(
            AuthSession(
                user_id=user.id,
                family_id=family_id,
                token_hash=hash_token(raw_token),
                user_agent=(user_agent or "")[:USER_AGENT_MAX_LENGTH] or None,
                created_at=now,
                last_used_at=now,
                expires_at=now + REFRESH_TOKEN_TTL,
            )
        )

    def _reject_session(self, record: AuthSession, ip: str | None) -> None:
        self.sessions.delete_family(record.user_id, record.family_id)
        self.audit.record(AuditEvent.SESSION_REVOKED, ip, record.user_id)
        self.session.commit()
        raise UnauthorizedError()
