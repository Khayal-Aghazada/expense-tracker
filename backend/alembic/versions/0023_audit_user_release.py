from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None

TRIGGER = "trg_users_release_audit_logs"


def upgrade() -> None:
    op.execute(f"CREATE TRIGGER {TRIGGER} AFTER DELETE ON users BEGIN UPDATE audit_logs SET user_id = NULL WHERE user_id = OLD.id; END")


def downgrade() -> None:
    op.execute(f"DROP TRIGGER {TRIGGER}")
