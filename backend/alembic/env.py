from alembic import context

import app.models
from app.database import Base, default_engine

target_metadata = Base.metadata


def run_migrations() -> None:
    engine = context.config.attributes.get("engine") or default_engine()
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=True)
        with context.begin_transaction():
            context.run_migrations()


run_migrations()
