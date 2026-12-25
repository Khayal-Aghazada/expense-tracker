import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("recurring_bills", sa.Column("category", sa.String(32), nullable=False, server_default="Other"))


def downgrade() -> None:
    op.drop_column("recurring_bills", "category")
