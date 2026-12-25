from datetime import date

from sqlalchemy import func, select

from app.models.recurring import RecurringBill
from app.repositories.base import BaseRepository


class RecurringRepository(BaseRepository[RecurringBill]):
    model = RecurringBill

    def list_all(self) -> list[RecurringBill]:
        return list(self.session.scalars(self._scoped().order_by(RecurringBill.next_occurrence, RecurringBill.id)))

    def active_until(self, last: date) -> list[RecurringBill]:
        query = self._scoped().where(RecurringBill.active.is_(True), RecurringBill.next_occurrence <= last)
        return list(self.session.scalars(query.order_by(RecurringBill.next_occurrence, RecurringBill.id)))

    def list_active(self) -> list[RecurringBill]:
        return [bill for bill in self.list_all() if bill.active]

    def active_totals(self) -> list[tuple[str, int]]:
        query = (
            select(RecurringBill.currency, func.sum(RecurringBill.amount))
            .where(RecurringBill.user_id == self.user_id, RecurringBill.active.is_(True))
            .group_by(RecurringBill.currency)
        )
        return [(currency, minor) for currency, minor in self.session.execute(query)]
