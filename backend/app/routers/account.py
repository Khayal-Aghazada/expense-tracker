from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response, status

from app.config import Settings
from app.core.crypto import Cipher
from app.deps import get_account_service, get_app_settings, get_cipher, get_client_ip, get_principal
from app.routers.auth import clear_session_cookies, queue_delivery
from app.schemas.account import (
    AuditEntryOut,
    EmailChangeRequest,
    NotepadIn,
    NotepadOut,
    PasswordChangeRequest,
    PasswordConfirmRequest,
    ProfileUpdate,
    RecoveryCodesOut,
    SessionOut,
    TotpCodeRequest,
    TotpSetupOut,
)
from app.schemas.auth import MessageOut, UserOut
from app.schemas.base import PageParams
from app.services.account import AccountService
from app.services.auth import Principal

router = APIRouter(prefix="/api/account", tags=["account"])


@router.get("/profile", response_model=UserOut)
def get_profile(principal: Principal = Depends(get_principal)) -> UserOut:
    return UserOut.model_validate(principal.user)


@router.patch("/profile", response_model=UserOut)
def update_profile(
    payload: ProfileUpdate,
    principal: Principal = Depends(get_principal),
    service: AccountService = Depends(get_account_service),
) -> UserOut:
    return UserOut.model_validate(service.update_profile(principal.user, payload.model_dump(exclude_unset=True)))


@router.post("/password", response_model=MessageOut)
def change_password(
    payload: PasswordChangeRequest,
    response: Response,
    principal: Principal = Depends(get_principal),
    service: AccountService = Depends(get_account_service),
    ip: str | None = Depends(get_client_ip),
) -> MessageOut:
    service.change_password(principal.user, payload.current_password, payload.new_password, ip)
    clear_session_cookies(response)
    return MessageOut(detail="Password updated")


@router.post("/email", response_model=MessageOut, status_code=status.HTTP_202_ACCEPTED)
def change_email(
    payload: EmailChangeRequest,
    request: Request,
    response: Response,
    background: BackgroundTasks,
    principal: Principal = Depends(get_principal),
    service: AccountService = Depends(get_account_service),
    settings: Settings = Depends(get_app_settings),
    cipher: Cipher = Depends(get_cipher),
    ip: str | None = Depends(get_client_ip),
) -> MessageOut:
    service.change_email(principal.user, payload.new_email, payload.password, ip)
    queue_delivery(background, request, settings, cipher)
    clear_session_cookies(response)
    return MessageOut(detail="If the request is valid, a verification email has been sent")


@router.get("/sessions", response_model=list[SessionOut])
def list_sessions(principal: Principal = Depends(get_principal), service: AccountService = Depends(get_account_service)) -> list[SessionOut]:
    return [
        SessionOut(
            family_id=record.family_id,
            user_agent=record.user_agent,
            created_at=record.created_at,
            last_used_at=record.last_used_at,
            is_current=is_current,
        )
        for record, is_current in service.list_sessions(principal.user, principal.session_id)
    ]


@router.delete("/sessions", response_model=MessageOut)
def revoke_all_sessions(
    response: Response,
    principal: Principal = Depends(get_principal),
    service: AccountService = Depends(get_account_service),
    ip: str | None = Depends(get_client_ip),
) -> MessageOut:
    service.revoke_all_sessions(principal.user, ip)
    clear_session_cookies(response)
    return MessageOut(detail="Signed out everywhere")


@router.delete("/sessions/{family_id}", response_model=MessageOut)
def revoke_session(
    family_id: str,
    response: Response,
    principal: Principal = Depends(get_principal),
    service: AccountService = Depends(get_account_service),
    ip: str | None = Depends(get_client_ip),
) -> MessageOut:
    service.revoke_session(principal.user, family_id, ip)
    if family_id == principal.session_id:
        clear_session_cookies(response)
    return MessageOut(detail="Session revoked")


@router.post("/totp/setup", response_model=TotpSetupOut)
def setup_totp(principal: Principal = Depends(get_principal), service: AccountService = Depends(get_account_service)) -> TotpSetupOut:
    secret, uri = service.begin_totp_setup(principal.user)
    return TotpSetupOut(secret=secret, uri=uri)


@router.post("/totp/enable", response_model=RecoveryCodesOut)
def enable_totp(
    payload: TotpCodeRequest,
    principal: Principal = Depends(get_principal),
    service: AccountService = Depends(get_account_service),
    ip: str | None = Depends(get_client_ip),
) -> RecoveryCodesOut:
    return RecoveryCodesOut(codes=service.enable_totp(principal.user, payload.code, ip))


@router.post("/totp/disable", response_model=MessageOut)
def disable_totp(
    payload: PasswordConfirmRequest,
    principal: Principal = Depends(get_principal),
    service: AccountService = Depends(get_account_service),
    ip: str | None = Depends(get_client_ip),
) -> MessageOut:
    service.disable_totp(principal.user, payload.password, ip)
    return MessageOut(detail="Two-factor authentication disabled")


@router.get("/audit", response_model=list[AuditEntryOut])
def list_audit(
    params: PageParams = Depends(),
    principal: Principal = Depends(get_principal),
    service: AccountService = Depends(get_account_service),
) -> list[AuditEntryOut]:
    return [AuditEntryOut.model_validate(entry) for entry in service.audit_entries(principal.user, params.offset, params.limit)]


@router.get("/notepad", response_model=NotepadOut)
def get_notepad(principal: Principal = Depends(get_principal), service: AccountService = Depends(get_account_service)) -> NotepadOut:
    return service.get_notepad(principal.user)


@router.put("/notepad", response_model=NotepadOut)
def save_notepad(
    payload: NotepadIn,
    principal: Principal = Depends(get_principal),
    service: AccountService = Depends(get_account_service),
) -> NotepadOut:
    return service.save_notepad(principal.user, payload.content)
