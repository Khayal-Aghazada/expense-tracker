from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.session import AuthSession
from app.repositories.bulk import bulk_delete


class SessionRepository:
    def __init__(self, session: Session):
        self.session = session

    def add(self, entity: AuthSession) -> AuthSession:
        self.session.add(entity)
        self.session.flush()
        return entity

    def find_by_token_hash(self, token_hash: str) -> AuthSession | None:
        return self.session.scalar(select(AuthSession).where(AuthSession.token_hash == token_hash))

    def is_active(self, user_id: int, family_id: str, now: datetime) -> bool:
        query = select(AuthSession.id).where(
            AuthSession.user_id == user_id,
            AuthSession.family_id == family_id,
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > now,
        )
        return self.session.scalar(query) is not None

    def list_active(self, user_id: int, now: datetime) -> list[AuthSession]:
        query = (
            select(AuthSession)
            .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None), AuthSession.expires_at > now)
            .order_by(AuthSession.last_used_at.desc())
        )
        return list(self.session.scalars(query))

    def delete_family(self, user_id: int, family_id: str) -> None:
        bulk_delete(self.session, delete(AuthSession).where(AuthSession.user_id == user_id, AuthSession.family_id == family_id))

    def delete_for_user(self, user_id: int) -> None:
        bulk_delete(self.session, delete(AuthSession).where(AuthSession.user_id == user_id))

    def delete_expired(self, user_id: int, now: datetime) -> None:
        bulk_delete(self.session, delete(AuthSession).where(AuthSession.user_id == user_id, AuthSession.expires_at <= now))
