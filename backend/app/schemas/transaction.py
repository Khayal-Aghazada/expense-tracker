from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from app.models.transaction import TransactionType
from app.schemas.anomaly import FlagOut
from app.schemas.base import ORMModel, PageParams, StrictModel
from app.schemas.tag import TagFilter, TagNames

MAX_COMMENT_LENGTH = 1000
MAX_BULK_IDS = 500
MAX_SEARCH_LENGTH = 100

TransactionAmount = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=2)]
Comments = Annotated[str, StringConstraints(max_length=MAX_COMMENT_LENGTH)]
SortField = Literal["occurred_at", "amount", "category", "type", "card"]


class TransactionCreate(StrictModel):
    occurred_at: datetime
    amount: TransactionAmount
    type: TransactionType
    category: str | None = None
    comments: Comments | None = None
    card_id: int
    tags: TagNames = Field(default_factory=list)


class TransactionUpdate(TransactionCreate):
    version: int = Field(ge=1)


class TransactionFilter(TagFilter):
    date_from: date | None = None
    date_to: date | None = None
    type: TransactionType | None = None
    category: str | None = None
    card_id: int | None = None
    search: Annotated[str, StringConstraints(max_length=MAX_SEARCH_LENGTH)] | None = None
    sort_by: SortField = "occurred_at"
    sort_dir: Literal["asc", "desc"] = "desc"


class TransactionQuery(PageParams, TransactionFilter):
    flagged_only: bool = False


class BulkIds(StrictModel):
    ids: list[int] = Field(min_length=1, max_length=MAX_BULK_IDS)

    @model_validator(mode="after")
    def _unique(self):
        if len(set(self.ids)) != len(self.ids):
            raise ValueError("Duplicate ids")
        return self


class TransactionOut(ORMModel):
    id: int
    occurred_at: datetime
    amount: Decimal
    type: TransactionType
    category: str
    comments: str | None
    tags: list[str] = Field(default_factory=list)
    card_id: int
    card_label: str
    card_deleted: bool
    currency: str
    flags: list[FlagOut] = Field(default_factory=list)
    flags_dismissed: bool = False
    version: int


class BulkDeleteOut(ORMModel):
    ids: list[int]
    undo_seconds: int
