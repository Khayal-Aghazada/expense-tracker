from datetime import date
from typing import NamedTuple

from sqlalchemy import func, select, update

from app.models.debt import Debt, DebtRepayment, DebtStatus
from app.repositories.base import BaseRepository, like_pattern
from app.schemas.debt import DebtFilter


class OpenDebt(NamedTuple):
    id: int
    person: str
    direction: str
    currency: str
    remaining: int
    due_on: date | None


class DebtRepository(BaseRepository[Debt]):
    model = Debt

    def search(self, query: DebtFilter) -> list[Debt]:
        statement = self._scoped()
        if query.direction:
            statement = statement.where(Debt.direction == query.direction.value)
        if query.status:
            statement = statement.where(Debt.status == query.status.value)
        if query.person:
            statement = statement.where(Debt.person.ilike(like_pattern(query.person), escape="\\"))
        return list(self.session.scalars(statement.order_by(func.lower(Debt.person), Debt.id)))

    def list_open(self, due_from: date | None = None, due_to: date | None = None) -> list[OpenDebt]:
        paid = (
            select(DebtRepayment.debt_id, func.sum(DebtRepayment.amount).label("paid"))
            .where(DebtRepayment.user_id == self.user_id)
            .group_by(DebtRepayment.debt_id)
            .subquery()
        )
        remaining = Debt.amount - func.coalesce(paid.c.paid, 0)
        query = (
            select(Debt.id, Debt.person, Debt.direction, Debt.currency, remaining, Debt.due_on)
            .outerjoin(paid, paid.c.debt_id == Debt.id)
            .where(Debt.user_id == self.user_id, Debt.status == DebtStatus.OPEN.value)
            .order_by(Debt.due_on, Debt.id)
        )
        if due_from is not None and due_to is not None:
            query = query.where(Debt.due_on >= due_from, Debt.due_on <= due_to)
        return [OpenDebt(*row) for row in self.session.execute(query)]


class DebtRepaymentRepository(BaseRepository[DebtRepayment]):
    model = DebtRepayment

    def for_debts(self, debt_ids: list[int]) -> dict[int, list[DebtRepayment]]:
        grouped: dict[int, list[DebtRepayment]] = {debt_id: [] for debt_id in debt_ids}
        query = self._scoped().where(DebtRepayment.debt_id.in_(debt_ids)).order_by(DebtRepayment.repaid_on, DebtRepayment.id)
        for repayment in self.session.scalars(query):
            grouped[repayment.debt_id].append(repayment)
        return grouped

    def paid_total(self, debt_id: int) -> int:
        query = select(func.coalesce(func.sum(DebtRepayment.amount), 0)).where(DebtRepayment.user_id == self.user_id, DebtRepayment.debt_id == debt_id)
        return self.session.scalar(query)

    def unlink_transactions(self, transaction_ids: list[int]) -> None:
        statement = (
            update(DebtRepayment)
            .where(DebtRepayment.user_id == self.user_id, DebtRepayment.transaction_id.in_(transaction_ids))
            .values(transaction_id=None)
        )
        self.session.execute(statement.execution_options(synchronize_session=False))

    def delete_for_debt(self, debt_id: int) -> None:
        for repayment in self.session.scalars(self._scoped().where(DebtRepayment.debt_id == debt_id)):
            self.session.delete(repayment)
        self.session.flush()
