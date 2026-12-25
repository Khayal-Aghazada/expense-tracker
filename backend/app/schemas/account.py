from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from app.schemas.auth import Email, FullName, LoginPassword, NewPassword
from app.schemas.base import ORMModel, StrictModel

NOTEPAD_MAX_LENGTH = 100_000
MAX_REMINDER_DAYS = 30

Language = Literal["en", "ru"]
Currency = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
TotpCode = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\d{6}$")]


class ProfileUpdate(StrictModel):
    full_name: FullName | None = None
    preferred_currency: Currency = "EUR"
    reminder_days: int = Field(3, ge=0, le=MAX_REMINDER_DAYS)
    language: Language = "en"


class PasswordChangeRequest(StrictModel):
    current_password: LoginPassword
    new_password: NewPassword


class EmailChangeRequest(StrictModel):
    new_email: Email
    password: LoginPassword


class PasswordConfirmRequest(StrictModel):
    password: LoginPassword


class TotpCodeRequest(StrictModel):
    code: TotpCode


class TotpSetupOut(ORMModel):
    secret: str
    uri: str


class RecoveryCodesOut(ORMModel):
    codes: list[str]


class SessionOut(ORMModel):
    family_id: str
    user_agent: str | None
    created_at: datetime
    last_used_at: datetime
    is_current: bool


class AuditEntryOut(ORMModel):
    event: str
    ip: str | None
    created_at: datetime


class NotepadIn(StrictModel):
    content: Annotated[str, StringConstraints(strip_whitespace=False, max_length=NOTEPAD_MAX_LENGTH)]


class NotepadOut(ORMModel):
    content: str
    updated_at: datetime | None
