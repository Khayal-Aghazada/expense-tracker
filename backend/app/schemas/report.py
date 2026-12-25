from datetime import datetime
from decimal import Decimal

from app.schemas.base import ORMModel
from app.schemas.card import CardCurrency
from app.schemas.dashboard import CategoryPoint
from app.schemas.transaction import TransactionOut


class TopItem(ORMModel):
    id: int
    occurred_at: datetime
    category: str
    card_label: str
    amount: Decimal
    currency: CardCurrency
    converted_amount: Decimal


class TopOut(ORMModel):
    currency: CardCurrency
    expenses: list[TopItem]
    earnings: list[TopItem]


class TagReportOut(ORMModel):
    tag: str
    currency: CardCurrency
    income: Decimal
    expense: Decimal
    net: Decimal
    categories: list[CategoryPoint]
    transactions: list[TransactionOut]
