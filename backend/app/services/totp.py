from sqlalchemy.orm import Session

from app.core.crypto import Cipher
from app.core.errors import BadRequestError, ConflictError
from app.core.security import hash_token
from app.core.timeutil import utc_now
from app.core.totp import (
    RECOVERY_CODE_COUNT,
    matching_step,
    new_recovery_code,
    new_secret,
    normalize_recovery_code,
    provisioning_uri,
)
from app.models.user import User
from app.repositories.recovery_code import RecoveryCodeRepository

ISSUER = "Expense Tracker"


def _hash_recovery_code(code: str) -> str:
    return hash_token(normalize_recovery_code(code))


class TotpService:
    def __init__(self, session: Session, cipher: Cipher):
        self.session = session
        self.cipher = cipher

    def begin_setup(self, user: User) -> tuple[str, str]:
        if user.totp_enabled:
            raise ConflictError()
        secret = new_secret()
        user.totp_secret = self.cipher.encrypt(secret)
        user.totp_last_step = None
        return secret, provisioning_uri(secret, user.email, ISSUER)

    def enable(self, user: User, code: str) -> list[str]:
        if user.totp_enabled or user.totp_secret is None or not self._accept_totp(user, code):
            raise BadRequestError()
        user.totp_enabled = True
        codes = [new_recovery_code() for _ in range(RECOVERY_CODE_COUNT)]
        RecoveryCodeRepository(self.session, user.id).replace_all([_hash_recovery_code(item) for item in codes])
        return codes

    def disable(self, user: User) -> None:
        user.totp_enabled = False
        user.totp_secret = None
        user.totp_last_step = None
        RecoveryCodeRepository(self.session, user.id).delete_all()

    def check_login(self, user: User, code: str) -> bool:
        return self._accept_totp(user, code) or RecoveryCodeRepository(self.session, user.id).consume(_hash_recovery_code(code))

    def _accept_totp(self, user: User, code: str) -> bool:
        if user.totp_secret is None:
            return False
        step = matching_step(self.cipher.decrypt(user.totp_secret), code.strip(), utc_now().timestamp())
        if step is None or (user.totp_last_step is not None and step <= user.totp_last_step):
            return False
        user.totp_last_step = step
        return True
