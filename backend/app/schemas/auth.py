from typing import Annotated

from pydantic import AfterValidator, StringConstraints

from app.core.security import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH, is_common_password
from app.schemas.base import ORMModel, StrictModel

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


def _reject_common_password(value: str) -> str:
    if is_common_password(value):
        raise ValueError("Password too common")
    return value


Email = Annotated[str, StringConstraints(strip_whitespace=True, max_length=254, pattern=EMAIL_PATTERN), AfterValidator(str.lower)]
LoginPassword = Annotated[str, StringConstraints(strip_whitespace=False, min_length=1, max_length=MAX_PASSWORD_LENGTH)]
NewPassword = Annotated[
    str,
    StringConstraints(strip_whitespace=False, min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH),
    AfterValidator(_reject_common_password),
]
FullName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
SecondFactorCode = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9A-Za-z-]{6,16}$")]
EmailTokenValue =Annotated[str, StringConstraints(strip_whitespace=True, min_length=20, max_length=128)]


class RegisterRequest(StrictModel):
    email: Email
    password: NewPassword
    full_name: FullName | None = None


class LoginRequest(StrictModel):
    email: Email
    password: LoginPassword
    totp_code: SecondFactorCode | None = None


class EmailRequest(StrictModel):
    email: Email


class VerifyEmailRequest(StrictModel):
    token: EmailTokenValue


class PasswordResetConfirmRequest(StrictModel):
    token: EmailTokenValue
    password: NewPassword


class UserOut(ORMModel):
    id: int
    email: str
    full_name: str | None
    preferred_currency: str
    reminder_days: int
    language: str
    totp_enabled: bool
    onboarding_completed: bool
    onboarding_step: int


class MessageOut(ORMModel):
    detail: str


class CsrfOut(ORMModel):
    csrf_token: str
