import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

ACCESS_TOKEN_TTL = timedelta(minutes=15)
REFRESH_TOKEN_TTL = timedelta(days=7)
JWT_ALGORITHM = "HS256"
TOKEN_BYTES = 32
MIN_PASSWORD_LENGTH = 10
MAX_PASSWORD_LENGTH = 128
ACCESS_COOKIE = "access_token"
REFRESH_COOKIE = "refresh_token"
REFRESH_COOKIE_PATH = "/api/auth/refresh"
COMMON_PASSWORDS = frozenset(
    {
        "password12",
        "password123",
        "password1234",
        "passw0rd123",
        "1234567890",
        "12345678910",
        "123456789012",
        "qwertyuiop",
        "qwerty12345",
        "qwerty123456",
        "1q2w3e4r5t",
        "abcdefghij",
        "iloveyou12",
        "letmein123",
        "welcome123",
        "administrator",
        "changeme123",
        "0123456789",
        "1111111111",
        "0000000000",
    }
)

_hasher = PasswordHasher()


@dataclass(frozen=True)
class AccessClaims:
    user_id: int
    session_id: str


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


@lru_cache
def dummy_password_hash() -> str:
    return hash_password(secrets.token_urlsafe(TOKEN_BYTES))


def is_common_password(password: str) -> bool:
    return password.lower() in COMMON_PASSWORDS


def new_token() -> str:
    return secrets.token_urlsafe(TOKEN_BYTES)


def hash_token(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def encode_access_token(user_id: int, session_id: str, secret: str, now: datetime) -> str:
    claims = {"sub": str(user_id), "sid": session_id, "iat": now, "exp": now + ACCESS_TOKEN_TTL}
    return jwt.encode(claims, secret, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str, secret: str) -> AccessClaims | None:
    try:
        claims = jwt.decode(token, secret, algorithms=[JWT_ALGORITHM], options={"require": ["exp", "sub", "sid"]})
        return AccessClaims(user_id=int(claims["sub"]), session_id=str(claims["sid"]))
    except (jwt.PyJWTError, ValueError):
        return None
