from datetime import date

from sqlalchemy import case, func, or_, select

from app.models.goal import Goal
from app.repositories.base import BaseRepository
from app.schemas.goal import GoalStatus


class GoalRepository(BaseRepository[Goal]):
    model = Goal

    def list_by_status(self, status: GoalStatus | None) -> list[Goal]:
        query = self._scoped()
        if status is GoalStatus.OPEN:
            query = query.where(Goal.end_date.is_(None))
        elif status is GoalStatus.ACHIEVED:
            query = query.where(Goal.end_date.is_not(None))
        return list(self.session.scalars(query.order_by(Goal.target_date, Goal.id)))

    def list_overdue(self, today: date) -> list[Goal]:
        query = self._scoped().where(Goal.end_date.is_(None), Goal.target_date < today)
        return list(self.session.scalars(query.order_by(Goal.target_date, Goal.id)))

    def dated_between(self, first: date, last: date) -> list[Goal]:
        query = self._scoped().where(or_(Goal.target_date.between(first, last), Goal.end_date.between(first, last)))
        return list(self.session.scalars(query.order_by(Goal.target_date, Goal.id)))

    def open_totals(self) -> list[tuple[str, int, int, int]]:
        remaining = case((Goal.needed > Goal.have, Goal.needed - Goal.have), else_=0)
        query = (
            select(Goal.currency, func.sum(Goal.needed), func.sum(Goal.have), func.sum(remaining))
            .where(Goal.user_id == self.user_id, Goal.end_date.is_(None))
            .group_by(Goal.currency)
        )
        return [tuple(row) for row in self.session.execute(query)]
