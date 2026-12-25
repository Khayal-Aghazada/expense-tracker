from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.token import EmailToken, TokenPurpose
from app.repositories.bulk import bulk_delete


class TokenRepository:
    def __init__(self, session: Session):
        self.session = session

    def add(self, token: EmailToken) -> EmailToken:
        self.session.add(token)
        self.session.flush()
        return token

    def find_valid(self, token_hash: str, purpose: TokenPurpose, now: datetime) -> EmailToken | None:
        query = select(EmailToken).where(
            EmailToken.token_hash == token_hash,
            EmailToken.purpose == purpose.value,
            EmailToken.used_at.is_(None),
            EmailToken.expires_at > now,
        )
        return self.session.scalar(query)

    def delete_for_user(self, user_id: int, purpose: TokenPurpose) -> None:
        bulk_delete(self.session, delete(EmailToken).where(EmailToken.user_id == user_id, EmailToken.purpose == purpose.value))
