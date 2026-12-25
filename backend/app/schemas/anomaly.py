from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from app.schemas.base import ORMModel


class FlagKind(StrEnum):
    UNUSUAL_AMOUNT = "UNUSUAL_AMOUNT"
    DUPLICATE = "DUPLICATE"


class FlagOut(ORMModel):
    kind: FlagKind
    category: str
    currency: str | None = None
    median: Decimal | None = None
    ratio: Decimal | None = None
    duplicate_of_id: int | None = None
    duplicate_of_at: datetime | None = None
