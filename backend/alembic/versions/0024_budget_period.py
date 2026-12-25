import sqlalchemy as sa
from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("budgets") as batch:
        batch.add_column(sa.Column("period", sa.String(8), nullable=False, server_default="MONTHLY"))
        batch.drop_constraint("uq_budgets_user_category", type_="unique")
        batch.create_unique_constraint("uq_budgets_user_category_period", ["user_id", "category", "period"])


def downgrade() -> None:
    op.execute("DELETE FROM budgets WHERE period = 'WEEKLY'")
    with op.batch_alter_table("budgets") as batch:
        batch.drop_constraint("uq_budgets_user_category_period", type_="unique")
        batch.create_unique_constraint("uq_budgets_user_category", ["user_id", "category"])
        batch.drop_column("period")
