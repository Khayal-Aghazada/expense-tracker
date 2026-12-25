import base64
import hashlib
import hmac
import secrets
import struct
from urllib.parse import quote

TOTP_PERIOD_SECONDS = 30
TOTP_DIGITS = 6
TOTP_WINDOW = 1
SECRET_BYTES = 20
RECOVERY_CODE_COUNT = 10
RECOVERY_CODE_BYTES = 5


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(SECRET_BYTES)).decode("ascii")


def current_step(timestamp: float) -> int:
    return int(timestamp // TOTP_PERIOD_SECONDS)


def code_for_step(secret: str, step: int) -> str:
    digest = hmac.new(base64.b32decode(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(value % 10**TOTP_DIGITS).zfill(TOTP_DIGITS)


def matching_step(secret: str, code: str, timestamp: float) -> int | None:
    center = current_step(timestamp)
    for step in range(center - TOTP_WINDOW, center + TOTP_WINDOW + 1):
        if hmac.compare_digest(code_for_step(secret, step), code):
            return step
    return None


def provisioning_uri(secret: str, account: str, issuer: str) -> str:
    label = quote(f"{issuer}:{account}")
    return f"otpauth://totp/{label}?secret={secret}&issuer={quote(issuer)}&digits={TOTP_DIGITS}&period={TOTP_PERIOD_SECONDS}"


def new_recovery_code() -> str:
    raw = secrets.token_hex(RECOVERY_CODE_BYTES)
    half = len(raw) // 2
    return f"{raw[:half]}-{raw[half:]}"


def normalize_recovery_code(code: str) -> str:
    return code.strip().lower().replace("-", "")
