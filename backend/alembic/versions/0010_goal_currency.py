import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("goals", sa.Column("currency", sa.String(3), nullable=False, server_default="EUR"))
    op.execute("UPDATE goals SET currency = (SELECT preferred_currency FROM users WHERE users.id = goals.user_id)")


def downgrade() -> None:
    op.drop_column("goals", "currency")
