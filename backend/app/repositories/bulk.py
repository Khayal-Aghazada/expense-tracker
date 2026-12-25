from sqlalchemy import Delete
from sqlalchemy.orm import Session


def bulk_delete(session: Session, statement: Delete) -> None:
    session.execute(statement.execution_options(synchronize_session=False))
