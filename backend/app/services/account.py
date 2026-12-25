from sqlalchemy.orm import Session

from app.config import Settings
from app.core.crypto import Cipher
from app.core.errors import ForbiddenError, NotFoundError, TooManyRequestsError
from app.core.ratelimit import RateLimiter
from app.core.security import hash_password, verify_password
from app.core.timeutil import utc_now
from app.models.audit import AuditLog
from app.models.notepad import Notepad
from app.models.session import AuthSession
from app.models.token import TokenPurpose
from app.models.user import User
from app.repositories.notepad import NotepadRepository
from app.repositories.rate_limit import RateLimitRepository
from app.repositories.session import SessionRepository
from app.repositories.user import UserRepository
from app.schemas.account import NotepadOut
from app.services.audit import AuditEvent, AuditService
from app.services.email import EmailService
from app.services.token_mail import TokenMailer
from app.services.totp import TotpService

EMAIL_CHANGE_NOTICE_SUBJECT = "Your email address was changed"
EMAIL_CHANGE_NOTICE_BODY = "The email address of your Expense Tracker account was changed. If this was not you, reset your password."


class AccountService:
    def __init__(self, session: Session, settings: Settings, cipher: Cipher):
        self.session = session
        self.cipher = cipher
        self.users = UserRepository(session)
        self.sessions = SessionRepository(session)
        self.mailer = TokenMailer(session, settings, cipher)
        self.emails = EmailService(session, cipher)
        self.totp = TotpService(session, cipher)
        self.limiter = RateLimiter(RateLimitRepository(session))
        self.audit = AuditService(session)

    def update_profile(self, user: User, changes: dict) -> User:
        for field, value in changes.items():
            setattr(user, field, value)
        self.session.commit()
        return user

    def change_password(self, user: User, current_password: str, new_password: str, ip: str | None) -> None:
        self._require_password(user, current_password, ip)
        user.password_hash = hash_password(new_password)
        self.audit.record(AuditEvent.PASSWORD_CHANGED, ip, user.id)
        self._revoke_all_sessions(user.id, ip)

    def change_email(self, user: User, new_email: str, password: str, ip: str | None) -> None:
        self._require_password(user, password, ip)
        if self.users.get_by_email(new_email) is None:
            self._apply_email_change(user, new_email, ip)
        self._revoke_all_sessions(user.id, ip)

    def list_sessions(self, user: User, current_family_id: str) -> list[tuple[AuthSession, bool]]:
        records = self.sessions.list_active(user.id, utc_now())
        return [(record, record.family_id == current_family_id) for record in records]

    def revoke_session(self, user: User, family_id: str, ip: str | None) -> None:
        if not self.sessions.is_active(user.id, family_id, utc_now()):
            raise NotFoundError()
        self.sessions.delete_family(user.id, family_id)
        self.audit.record(AuditEvent.SESSION_REVOKED, ip, user.id)
        self.session.commit()

    def revoke_all_sessions(self, user: User, ip: str | None) -> None:
        self._revoke_all_sessions(user.id, ip)

    def begin_totp_setup(self, user: User) -> tuple[str, str]:
        setup = self.totp.begin_setup(user)
        self.session.commit()
        return setup

    def enable_totp(self, user: User, code: str, ip: str | None) -> list[str]:
        codes = self.totp.enable(user, code)
        self.audit.record(AuditEvent.TOTP_ENABLED, ip, user.id)
        self.session.commit()
        return codes

    def disable_totp(self, user: User, password: str, ip: str | None) -> None:
        self._require_password(user, password, ip)
        self.totp.disable(user)
        self.audit.record(AuditEvent.TOTP_DISABLED, ip, user.id)
        self.session.commit()

    def audit_entries(self, user: User, offset: int, limit: int) -> list[AuditLog]:
        return self.audit.list_for_user(user.id, offset, limit)

    def get_notepad(self, user: User) -> NotepadOut:
        notepad = NotepadRepository(self.session, user.id).find_own()
        if notepad is None:
            return NotepadOut(content="", updated_at=None)
        return NotepadOut(content=self.cipher.decrypt(notepad.content), updated_at=notepad.updated_at)

    def save_notepad(self, user: User, content: str) -> NotepadOut:
        repository = NotepadRepository(self.session, user.id)
        notepad = repository.find_own() or repository.add(Notepad())
        notepad.content = self.cipher.encrypt(content)
        notepad.updated_at = utc_now()
        self.session.commit()
        return NotepadOut(content=content, updated_at=notepad.updated_at)

    def _apply_email_change(self, user: User, new_email: str, ip: str | None) -> None:
        self.emails.enqueue(user.email, EMAIL_CHANGE_NOTICE_SUBJECT, EMAIL_CHANGE_NOTICE_BODY)
        user.email = new_email
        user.is_verified = False
        self.mailer.send(user, TokenPurpose.VERIFY_EMAIL)
        self.audit.record(AuditEvent.EMAIL_CHANGED, ip, user.id)

    def _require_password(self, user: User, password: str, ip: str | None) -> None:
        exceeded = self.limiter.hit("reauth", ip, user.email)
        self.session.commit()
        if exceeded:
            raise TooManyRequestsError()
        if not verify_password(user.password_hash, password):
            raise ForbiddenError()

    def _revoke_all_sessions(self, user_id: int, ip: str | None) -> None:
        self.sessions.delete_for_user(user_id)
        self.audit.record(AuditEvent.SESSION_REVOKED, ip, user_id)
        self.session.commit()
