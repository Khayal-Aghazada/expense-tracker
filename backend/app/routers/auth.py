from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response, status

from app.config import Settings
from app.core.crypto import Cipher
from app.core.csrf import CSRF_COOKIE, new_csrf_token
from app.core.errors import UnauthorizedError
from app.core.security import ACCESS_COOKIE, ACCESS_TOKEN_TTL, REFRESH_COOKIE, REFRESH_COOKIE_PATH, REFRESH_TOKEN_TTL
from app.deps import get_app_settings, get_auth_service, get_cipher, get_client_ip, get_principal
from app.schemas.auth import (
    CsrfOut,
    EmailRequest,
    LoginRequest,
    MessageOut,
    PasswordResetConfirmRequest,
    RegisterRequest,
    UserOut,
    VerifyEmailRequest,
)
from app.services.auth import AuthService, IssuedSession, Principal
from app.services.email import deliver_pending

router = APIRouter(prefix="/api/auth", tags=["auth"])

LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
GENERIC_ACCEPTED = MessageOut(detail="If the request is valid, an email has been sent")


def _set_cookie(response: Response, request: Request, settings: Settings, key: str, value: str, max_age: int, path: str = "/", http_only: bool = True) -> None:
    secure = settings.cookie_secure or request.url.hostname not in LOCAL_HOSTS
    response.set_cookie(key, value, max_age=max_age, path=path, secure=secure, httponly=http_only, samesite="strict")


def _set_csrf_cookie(response: Response, request: Request, settings: Settings) -> str:
    token = new_csrf_token()
    _set_cookie(response, request, settings, CSRF_COOKIE, token, int(REFRESH_TOKEN_TTL.total_seconds()), http_only=False)
    return token


def _set_session_cookies(response: Response, request: Request, settings: Settings, issued: IssuedSession) -> None:
    _set_cookie(response, request, settings, ACCESS_COOKIE, issued.access_token, int(ACCESS_TOKEN_TTL.total_seconds()))
    _set_cookie(response, request, settings, REFRESH_COOKIE, issued.refresh_token, int(REFRESH_TOKEN_TTL.total_seconds()), REFRESH_COOKIE_PATH)


def clear_session_cookies(response: Response) -> None:
    response.delete_cookie(ACCESS_COOKIE, path="/")
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH)


def queue_delivery(background: BackgroundTasks, request: Request, settings: Settings, cipher: Cipher) -> None:
    background.add_task(deliver_pending, request.app.state.session_factory, settings, cipher)


@router.get("/csrf", response_model=CsrfOut)
def csrf(request: Request, response: Response, settings: Settings = Depends(get_app_settings)) -> CsrfOut:
    return CsrfOut(csrf_token=_set_csrf_cookie(response, request, settings))


@router.post("/register", response_model=MessageOut, status_code=status.HTTP_202_ACCEPTED)
def register(
    payload: RegisterRequest,
    request: Request,
    background: BackgroundTasks,
    service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_app_settings),
    cipher: Cipher = Depends(get_cipher),
    ip: str | None = Depends(get_client_ip),
) -> MessageOut:
    service.register(payload.email, payload.password, payload.full_name, ip)
    queue_delivery(background, request, settings, cipher)
    return GENERIC_ACCEPTED


@router.post("/verify-email", response_model=MessageOut)
def verify_email(payload: VerifyEmailRequest, service: AuthService = Depends(get_auth_service)) -> MessageOut:
    service.verify_email(payload.token)
    return MessageOut(detail="Email verified")


@router.post("/resend-verification", response_model=MessageOut, status_code=status.HTTP_202_ACCEPTED)
def resend_verification(
    payload: EmailRequest,
    request: Request,
    background: BackgroundTasks,
    service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_app_settings),
    cipher: Cipher = Depends(get_cipher),
    ip: str | None = Depends(get_client_ip),
) -> MessageOut:
    service.resend_verification(payload.email, ip)
    queue_delivery(background, request, settings, cipher)
    return GENERIC_ACCEPTED


@router.post("/login", response_model=UserOut)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_app_settings),
    ip: str | None = Depends(get_client_ip),
) -> UserOut:
    issued = service.login(payload.email, payload.password, payload.totp_code, ip, request.headers.get("user-agent"))
    _set_session_cookies(response, request, settings, issued)
    _set_csrf_cookie(response, request, settings)
    return UserOut.model_validate(issued.user)


@router.post("/refresh", response_model=UserOut)
def refresh(
    request: Request,
    response: Response,
    service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_app_settings),
    ip: str | None = Depends(get_client_ip),
) -> UserOut:
    raw_token = request.cookies.get(REFRESH_COOKIE)
    if not raw_token:
        raise UnauthorizedError()
    issued = service.refresh(raw_token, ip, request.headers.get("user-agent"))
    _set_session_cookies(response, request, settings, issued)
    return UserOut.model_validate(issued.user)


@router.post("/logout", response_model=MessageOut)
def logout(
    response: Response,
    principal: Principal = Depends(get_principal),
    service: AuthService = Depends(get_auth_service),
    ip: str | None = Depends(get_client_ip),
) -> MessageOut:
    service.logout(principal, ip)
    clear_session_cookies(response)
    return MessageOut(detail="Signed out")


@router.post("/password-reset/request", response_model=MessageOut, status_code=status.HTTP_202_ACCEPTED)
def request_password_reset(
    payload: EmailRequest,
    request: Request,
    background: BackgroundTasks,
    service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_app_settings),
    cipher: Cipher = Depends(get_cipher),
    ip: str | None = Depends(get_client_ip),
) -> MessageOut:
    service.request_password_reset(payload.email, ip)
    queue_delivery(background, request, settings, cipher)
    return GENERIC_ACCEPTED


@router.post("/password-reset/confirm", response_model=MessageOut)
def confirm_password_reset(
    payload: PasswordResetConfirmRequest,
    response: Response,
    service: AuthService = Depends(get_auth_service),
    ip: str | None = Depends(get_client_ip),
) -> MessageOut:
    service.reset_password(payload.token, payload.password, ip)
    clear_session_cookies(response)
    return MessageOut(detail="Password updated")


@router.get("/me", response_model=UserOut)
def me(principal: Principal = Depends(get_principal)) -> UserOut:
    return UserOut.model_validate(principal.user)
