import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "goals",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("needed", sa.Integer, nullable=False),
        sa.Column("have", sa.Integer, nullable=False),
        sa.Column("target_date", sa.Date, nullable=False),
        sa.Column("comments", sa.Text, nullable=True),
        sa.Column("end_date", sa.Date, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_goals_user_target", "goals", ["user_id", "target_date"])
    op.add_column("email_queue", sa.Column("attachment_name", sa.String(120), nullable=True))
    op.add_column("email_queue", sa.Column("attachment", sa.Text, nullable=True))


def downgrade() -> None:
    op.drop_column("email_queue", "attachment")
    op.drop_column("email_queue", "attachment_name")
    op.drop_index("ix_goals_user_target", table_name="goals")
    op.drop_table("goals")
