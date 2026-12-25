import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "categories",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("type", sa.String(7), nullable=False),
        sa.Column("name", sa.String(32), nullable=False),
        sa.UniqueConstraint("user_id", "type", "name", name="uq_categories_user_type_name"),
    )


def downgrade() -> None:
    op.drop_table("categories")
