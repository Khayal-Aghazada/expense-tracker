from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None

INDEXES = {
    "ix_transactions_user_category_occurred": ["user_id", "category", "occurred_at"],
    "ix_transactions_user_category_amount": ["user_id", "category", "amount", "occurred_at"],
}


def upgrade() -> None:
    for name, columns in INDEXES.items():
        op.create_index(name, "transactions", columns)


def downgrade() -> None:
    for name in INDEXES:
        op.drop_index(name, table_name="transactions")
