from typing import Annotated

from pydantic import Field, StringConstraints

from app.models.transaction import TransactionType
from app.schemas.base import ORMModel, StrictModel

CATEGORY_MAX_LENGTH = 32

CategoryName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=CATEGORY_MAX_LENGTH)]


class CategoryCreate(StrictModel):
    type: TransactionType
    name: CategoryName


class CategoryOrder(StrictModel):
    type: TransactionType
    ids: list[int] = Field(min_length=1, max_length=200)


class CategoryOut(ORMModel):
    id: int
    type: TransactionType
    name: str
