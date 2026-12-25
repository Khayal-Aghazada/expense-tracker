import sqlalchemy as sa
from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("onboarding_completed", sa.Boolean, nullable=False, server_default=sa.true()))
    op.add_column("users", sa.Column("onboarding_step", sa.Integer, nullable=False, server_default="1"))


def downgrade() -> None:
    op.drop_column("users", "onboarding_step")
    op.drop_column("users", "onboarding_completed")
