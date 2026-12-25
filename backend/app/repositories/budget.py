from sqlalchemy import delete

from app.models.budget import Budget
from app.repositories.base import BaseRepository


class BudgetRepository(BaseRepository[Budget]):
    model = Budget

    def list_all(self) -> list[Budget]:
        return list(self.session.scalars(self._scoped().order_by(Budget.id)))

    def find_by_category(self, category: str, period: str) -> Budget | None:
        return self.session.scalar(self._scoped().where(Budget.category == category, Budget.period == period))

    def delete_for_category(self, category: str) -> None:
        self.session.execute(delete(Budget).where(Budget.user_id == self.user_id, Budget.category == category))
