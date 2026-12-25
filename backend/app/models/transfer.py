from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.timeutil import utc_now
from app.database import Base


class Transfer(Base):
    __tablename__ = "transfers"
    __table_args__ = (
        Index("ix_transfers_user_occurred", "user_id", "occurred_at"),
        Index("ix_transfers_from_card", "from_card_id"),
        Index("ix_transfers_to_card", "to_card_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    from_card_id: Mapped[int] = mapped_column(Integer, ForeignKey("cards.id"), nullable=False)
    to_card_id: Mapped[int] = mapped_column(Integer, ForeignKey("cards.id"), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    amount_out: Mapped[int] = mapped_column(Integer, nullable=False)
    amount_in: Mapped[int] = mapped_column(Integer, nullable=False)
    comments: Mapped[str | None] = mapped_column(Text, nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    __mapper_args__ = {"version_id_col": version}
