from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import Field, StringConstraints

from app.schemas.base import ORMModel, PageParams, StrictModel
from app.schemas.card import CardCurrency
from app.schemas.transaction import MAX_SEARCH_LENGTH, Comments, TransactionAmount


class TransferCreate(StrictModel):
    occurred_at: datetime
    from_card_id: int
    to_card_id: int
    amount_out: TransactionAmount
    amount_in: TransactionAmount | None = None
    comments: Comments | None = None


class TransferUpdate(TransferCreate):
    version: int = Field(ge=1)


class TransferFilter(StrictModel):
    date_from: date | None = None
    date_to: date | None = None
    card_id: int | None = None
    search: Annotated[str, StringConstraints(max_length=MAX_SEARCH_LENGTH)] | None = None


class TransferQuery(PageParams, TransferFilter):
    pass


class TransferOut(ORMModel):
    id: int
    occurred_at: datetime
    from_card_id: int
    from_card_label: str
    from_card_deleted: bool
    from_currency: CardCurrency
    to_card_id: int
    to_card_label: str
    to_card_deleted: bool
    to_currency: CardCurrency
    amount_out: Decimal
    amount_in: Decimal
    comments: str | None
    version: int
