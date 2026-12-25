from enum import StrEnum

from sqlalchemy.orm import Session

from app.models.audit import AuditLog
from app.repositories.audit import AnonymousAuditRepository, AuditRepository


class AuditEvent(StrEnum):
    LOGIN_SUCCESS = "login_success"
    LOGIN_FAILED = "login_failed"
    PASSWORD_CHANGED = "password_changed"
    EMAIL_CHANGED = "email_changed"
    SESSION_REVOKED = "session_revoked"
    TOTP_ENABLED = "totp_enabled"
    TOTP_DISABLED = "totp_disabled"
    EXPORT = "export"
    IMPORT = "import"
    BULK_DELETE = "bulk_delete"
    TRANSFER_CREATE = "transfer_create"
    TRANSFER_UPDATE = "transfer_update"
    TRANSFER_DELETE = "transfer_delete"
    BUDGET_CREATE = "budget_create"
    BUDGET_UPDATE = "budget_update"
    BUDGET_DELETE = "budget_delete"
    DEBT_CREATE = "debt_create"
    DEBT_UPDATE = "debt_update"
    DEBT_DELETE = "debt_delete"
    DEBT_REPAYMENT_ADD = "debt_repayment_add"
    DEBT_REPAYMENT_DELETE = "debt_repayment_delete"
    TAG_RENAME = "tag_rename"
    TAG_DELETE = "tag_delete"
    TAG_MERGE = "tag_merge"
    REPORT_EMAIL ="report_email"
    RECURRING_PAY_WITH_TRANSACTION = "recurring_pay_with_transaction"
    ONBOARDING_STEP = "onboarding_step"
    ONBOARDING_COMPLETE = "onboarding_complete"
    ONBOARDING_SKIP = "onboarding_skip"
    ONBOARDING_RESTART = "onboarding_restart"


class AuditService:
    def __init__(self, session: Session):
        self.session = session

    def record(self, event: AuditEvent, ip: str | None, user_id: int | None = None) -> AuditLog:
        repository = AuditRepository(self.session, user_id) if user_id is not None else AnonymousAuditRepository(self.session)
        return repository.record(event.value, ip)

    def list_for_user(self, user_id: int, offset: int = 0, limit: int = 50) -> list[AuditLog]:
        return AuditRepository(self.session, user_id).recent(offset, limit)
