from decimal import Decimal

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

PRECISION = Decimal("0.00000001")


def _rebase(factor_of) -> None:
    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT id, user_id, code, rate FROM rates")).all()
    anchors = {row.user_id: Decimal(row.rate) for row in rows if row.code == factor_of}
    for row in rows:
        if row.user_id not in anchors:
            bind.execute(sa.text("DELETE FROM rates WHERE id = :id"), {"id": row.id})
            continue
        value = (Decimal(row.rate) / anchors[row.user_id]).quantize(PRECISION)
        bind.execute(sa.text("UPDATE rates SET rate = :rate WHERE id = :id"), {"rate": str(value), "id": row.id})


def upgrade() -> None:
    _rebase("EUR")


def downgrade() -> None:
    _rebase("USD")
