import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "transfers",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("from_card_id", sa.Integer, sa.ForeignKey("cards.id"), nullable=False),
        sa.Column("to_card_id", sa.Integer, sa.ForeignKey("cards.id"), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("amount_out", sa.Integer, nullable=False),
        sa.Column("amount_in", sa.Integer, nullable=False),
        sa.Column("comments", sa.Text, nullable=True),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_transfers_user_occurred", "transfers", ["user_id", "occurred_at"])
    op.create_index("ix_transfers_from_card", "transfers", ["from_card_id"])
    op.create_index("ix_transfers_to_card", "transfers", ["to_card_id"])


def downgrade() -> None:
    op.drop_index("ix_transfers_to_card", table_name="transfers")
    op.drop_index("ix_transfers_from_card", table_name="transfers")
    op.drop_index("ix_transfers_user_occurred", table_name="transfers")
    op.drop_table("transfers")
