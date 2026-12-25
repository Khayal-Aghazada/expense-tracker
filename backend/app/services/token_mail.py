from datetime import timedelta
from typing import NamedTuple

from sqlalchemy.orm import Session

from app.config import Settings
from app.core.crypto import Cipher
from app.core.security import hash_token, new_token
from app.core.timeutil import utc_now
from app.models.token import EmailToken, TokenPurpose
from app.models.user import User
from app.repositories.token import TokenRepository
from app.services.email import EmailService


class TokenEmailSpec(NamedTuple):
    ttl: timedelta
    route: str
    subject: str
    intro: str


TOKEN_EMAILS = {
    TokenPurpose.VERIFY_EMAIL: TokenEmailSpec(timedelta(hours=24), "verify-email", "Verify your email", "Confirm your email address:"),
    TokenPurpose.RESET_PASSWORD: TokenEmailSpec(timedelta(minutes=30), "reset-password", "Reset your password", "Reset your password:"),
}


class TokenMailer:
    def __init__(self, session: Session, settings: Settings, cipher: Cipher):
        self.settings = settings
        self.tokens = TokenRepository(session)
        self.emails = EmailService(session, cipher)

    def send(self, user: User, purpose: TokenPurpose) -> None:
        spec = TOKEN_EMAILS[purpose]
        raw_token = new_token()
        self.tokens.delete_for_user(user.id, purpose)
        self.tokens.add(EmailToken(user_id=user.id, purpose=purpose.value, token_hash=hash_token(raw_token), expires_at=utc_now() + spec.ttl))
        link = f"{self.settings.public_url}/#/{spec.route}?token={raw_token}"
        self.emails.enqueue(user.email, spec.subject, f"{spec.intro}\n\n{link}")
