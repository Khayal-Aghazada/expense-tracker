from collections.abc import Iterator

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.card import Card
from app.models.debt import Debt, DebtRepayment
from app.models.email_queue import EmailQueueItem
from app.models.goal import Goal
from app.models.notepad import Notepad
from app.models.recurring import RecurringBill
from app.models.transaction import Transaction
from app.models.transfer import Transfer
from app.models.user import User

ENCRYPTED_COLUMNS = (
    (Card, "number"),
    (Transaction, "comments"),
    (Transfer, "comments"),
    (Goal, "comments"),
    (Debt, "note"),
    (DebtRepayment, "comment"),
    (RecurringBill, "note"),
    (Notepad, "content"),
    (User, "totp_secret"),
    (EmailQueueItem, "body"),
    (EmailQueueItem, "attachment"),
)


class MaintenanceRepository:
    def __init__(self, session: Session):
        self.session = session

    def user_ids(self) -> list[int]:
        return list(self.session.scalars(select(User.id).order_by(User.id)))

    def encrypted_values(self) -> Iterator[tuple[object, str]]:
        for model, column in ENCRYPTED_COLUMNS:
            for row in self.session.scalars(select(model)):
                if getattr(row, column) is not None:
                    yield row, column
