from sqlalchemy.orm import Session

from app.core.money import from_minor
from app.models.user import User
from app.repositories.goal import GoalRepository
from app.schemas.goal import GoalTotalsOut
from app.services.currency import CurrencyService


class GoalTotalsService:
    def __init__(self, session: Session, user: User, currency: CurrencyService):
        self.goals = GoalRepository(session, user.id)
        self.preferred = user.preferred_currency
        self.currency = currency

    def build(self) -> GoalTotalsOut:
        convert = self.currency.converter(self.preferred)
        rows = self.goals.open_totals()
        return GoalTotalsOut(
            currency=self.preferred,
            needed=from_minor(sum(convert(needed, code) for code, needed, _, _ in rows)),
            saved=from_minor(sum(convert(saved, code) for code, _, saved, _ in rows)),
            remaining=from_minor(sum(convert(remaining, code) for code, _, _, remaining in rows)),
        )
