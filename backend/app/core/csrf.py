import hmac
import secrets
from urllib.parse import urlsplit

from starlette.requests import Request

from app.core.errors import ForbiddenError

CSRF_COOKIE = "csrf_token"
CSRF_HEADER = "X-CSRF-Token"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
TOKEN_BYTES = 32


def new_csrf_token() -> str:
    return secrets.token_urlsafe(TOKEN_BYTES)


def _origin_matches(request: Request) -> bool:
    origin = request.headers.get("origin")
    return origin is None or urlsplit(origin).netloc == request.headers.get("host")


def _tokens_match(request: Request) -> bool:
    cookie = request.cookies.get(CSRF_COOKIE)
    header = request.headers.get(CSRF_HEADER)
    return bool(cookie and header) and hmac.compare_digest(cookie, header)


def validate_csrf(request: Request) -> None:
    if request.method in SAFE_METHODS:
        return
    if not (_origin_matches(request) and _tokens_match(request)):
        raise ForbiddenError()
