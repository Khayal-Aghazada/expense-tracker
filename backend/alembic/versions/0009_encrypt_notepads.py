import sqlalchemy as sa
from alembic import op

from app.config import load_settings
from app.core.crypto import Cipher

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

notepads = sa.table("notepads", sa.column("id", sa.Integer), sa.column("content", sa.Text))


def _transform(convert) -> None:
    bind = op.get_bind()
    rows = bind.execute(sa.select(notepads.c.id, notepads.c.content)).all()
    if not rows:
        return
    cipher = Cipher(load_settings().fernet_key_list)
    for row in rows:
        bind.execute(notepads.update().where(notepads.c.id == row.id).values(content=convert(cipher, row.content)))


def upgrade() -> None:
    _transform(lambda cipher, value: cipher.encrypt(value))


def downgrade() -> None:
    _transform(lambda cipher, value: cipher.decrypt(value))
