from sqlalchemy.orm import Session

from app.core.crypto import Cipher
from app.core.errors import ConflictError
from app.core.money import from_minor, to_minor
from app.core.timeutil import to_vienna, vienna_today
from app.models.goal import Goal
from app.models.user import User
from app.repositories.goal import GoalRepository
from app.schemas.goal import GoalOut, GoalStatus, GoalWrite


class GoalService:
    def __init__(self, session: Session, cipher: Cipher, user: User):
        self.session = session
        self.cipher = cipher
        self.preferred = user.preferred_currency
        self.goals = GoalRepository(session, user.id)

    def list_all(self, status: GoalStatus | None) -> list[GoalOut]:
        return [self._present(goal) for goal in self.goals.list_by_status(status)]

    def get(self, goal_id: int) -> GoalOut:
        return self._present(self.goals.get(goal_id))

    def create(self, payload: GoalWrite) -> GoalOut:
        goal = Goal(currency=self.preferred)
        self._fill(goal, payload)
        self.goals.add(goal)
        self.session.commit()
        return self._present(goal)

    def update(self, goal_id: int, payload: GoalWrite) -> GoalOut:
        goal = self._open(goal_id)
        self._fill(goal, payload)
        self.session.commit()
        return self._present(goal)

    def achieve(self, goal_id: int) -> GoalOut:
        goal = self._open(goal_id)
        goal.end_date = vienna_today()
        self.session.commit()
        return self._present(goal)

    def delete(self, goal_id: int) -> None:
        self.goals.delete(self.goals.get(goal_id))
        self.session.commit()

    def _open(self, goal_id: int) -> Goal:
        goal = self.goals.get(goal_id)
        if goal.end_date is not None:
            raise ConflictError()
        return goal

    def _fill(self, goal: Goal, payload: GoalWrite) -> None:
        goal.title = payload.title
        goal.needed = to_minor(payload.needed)
        goal.have = to_minor(payload.have)
        goal.currency = payload.currency.value if payload.currency else goal.currency
        goal.target_date = payload.target_date
        goal.comments = None if payload.comments is None else self.cipher.encrypt(payload.comments)

    def _present(self, goal: Goal) -> GoalOut:
        return GoalOut(
            id=goal.id,
            title=goal.title,
            needed=from_minor(goal.needed),
            have=from_minor(goal.have),
            currency=goal.currency,
            added_date=to_vienna(goal.created_at).date(),
            target_date=goal.target_date,
            comments=None if goal.comments is None else self.cipher.decrypt(goal.comments),
            end_date=goal.end_date,
            achieved=goal.end_date is not None,
        )
