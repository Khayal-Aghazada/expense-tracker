from sqlalchemy.orm import Session

from app.core.errors import BadRequestError, ConflictError, UnprocessableError
from app.models.category import Category
from app.models.transaction import TransactionType
from app.repositories.budget import BudgetRepository
from app.repositories.category import CategoryRepository
from app.schemas.category import CategoryCreate, CategoryOrder

FALLBACK_CATEGORY = "Other"
DEFAULT_CATEGORY = {TransactionType.INCOME: "Salary", TransactionType.EXPENSE: "Groceries"}
DEFAULT_CATEGORIES = {
    TransactionType.INCOME: ("Salary", "Bank", "Family", FALLBACK_CATEGORY),
    TransactionType.EXPENSE: ("Groceries", "Entertainment", "Cafe/Restaurants", "Shopping", "Internet", "Rent Insurance", "Transport", "Debt", FALLBACK_CATEGORY),
}


def default_for(transaction_type: TransactionType, allowed: list[str]) -> str:
    preferred = DEFAULT_CATEGORY[transaction_type]
    return preferred if preferred in allowed else FALLBACK_CATEGORY


class CategoryService:
    def __init__(self, session: Session, user_id: int):
        self.session = session
        self.categories = CategoryRepository(session, user_id)
        self.budgets = BudgetRepository(session, user_id)

    def list_all(self) -> list[Category]:
        return self._ensure()

    def names(self) -> dict[TransactionType, list[str]]:
        rows = self._ensure()
        return {kind: [row.name for row in rows if row.type == kind.value] for kind in TransactionType}

    def resolve(self, transaction_type: TransactionType, name: str | None) -> str:
        allowed = self.names()[transaction_type]
        if name is None:
            return default_for(transaction_type, allowed)
        if name not in allowed:
            raise UnprocessableError()
        return name

    def add(self, payload: CategoryCreate) -> Category:
        rows = self._ensure()
        if any(row.type == payload.type.value and row.name.casefold() == payload.name.casefold() for row in rows):
            raise ConflictError()
        category = self.categories.add(Category(type=payload.type.value, name=payload.name, position=max(row.position for row in rows) + 1))
        self.session.commit()
        return category

    def reorder(self, payload: CategoryOrder) -> list[Category]:
        rows = self._ensure()
        current = {row.id: row for row in rows if row.type == payload.type.value}
        if len(payload.ids) != len(set(payload.ids)) or set(payload.ids) != set(current):
            raise UnprocessableError()
        for position, category_id in enumerate(payload.ids):
            current[category_id].position = position
        self.session.commit()
        return self.categories.list_all()

    def delete(self, category_id: int) -> None:
        category = self.categories.get(category_id)
        if category.name == FALLBACK_CATEGORY:
            raise BadRequestError()
        self.categories.reassign_transactions(category.type, category.name, FALLBACK_CATEGORY)
        self.budgets.delete_for_category(category.name)
        self.categories.delete(category)
        self.session.commit()

    def _ensure(self) -> list[Category]:
        rows = self.categories.list_all()
        if rows:
            return rows
        for kind, names in DEFAULT_CATEGORIES.items():
            for name in names:
                self.categories.add(Category(type=kind.value, name=name))
        self.session.commit()
        return self.categories.list_all()
