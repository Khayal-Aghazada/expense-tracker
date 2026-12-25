from sqlalchemy.orm import Session

from app.core.errors import ConflictError
from app.models.user import User
from app.schemas.onboarding import OnboardingOut
from app.services.audit import AuditEvent, AuditService

FIRST_STEP = 1


class OnboardingService:
    def __init__(self, session: Session):
        self.session = session
        self.audit = AuditService(session)

    def state(self, user: User) -> OnboardingOut:
        return OnboardingOut(completed=user.onboarding_completed, step=user.onboarding_step)

    def save_step(self, user: User, step: int, ip: str | None) -> OnboardingOut:
        if user.onboarding_completed:
            raise ConflictError()
        user.onboarding_step = step
        return self._finish(user, AuditEvent.ONBOARDING_STEP, ip)

    def complete(self, user: User, ip: str | None) -> OnboardingOut:
        user.onboarding_completed = True
        return self._finish(user, AuditEvent.ONBOARDING_COMPLETE, ip)

    def skip(self, user: User, ip: str | None) -> OnboardingOut:
        user.onboarding_completed = True
        return self._finish(user, AuditEvent.ONBOARDING_SKIP, ip)

    def restart(self, user: User, ip: str | None) -> OnboardingOut:
        user.onboarding_completed = False
        user.onboarding_step = FIRST_STEP
        return self._finish(user, AuditEvent.ONBOARDING_RESTART, ip)

    def _finish(self, user: User, event: AuditEvent, ip: str | None) -> OnboardingOut:
        self.audit.record(event, ip, user.id)
        self.session.commit()
        return self.state(user)
