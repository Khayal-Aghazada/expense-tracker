from sqlalchemy import update

from app.models.category import Category
from app.models.transaction import Transaction
from app.repositories.base import BaseRepository


class CategoryRepository(BaseRepository[Category]):
    model = Category

    def list_all(self) -> list[Category]:
        return list(self.session.scalars(self._scoped().order_by(Category.position, Category.id)))

    def reassign_transactions(self, transaction_type: str, old: str, new: str) -> None:
        self.session.execute(
            update(Transaction)
            .where(Transaction.user_id == self.user_id, Transaction.type == transaction_type, Transaction.category == old)
            .values(category=new)
        )
