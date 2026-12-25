from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from app.config import SecretError


class DecryptionError(RuntimeError):
    pass


class Cipher:
    def __init__(self, keys: list[str]):
        if not keys:
            raise SecretError("Fernet keys missing")
        self._fernet = MultiFernet([Fernet(key) for key in keys])

    def encrypt(self, value: str) -> str:
        return self._fernet.encrypt(value.encode("utf-8")).decode("ascii")

    def decrypt(self, token: str) -> str:
        try:
            return self._fernet.decrypt(token.encode("ascii")).decode("utf-8")
        except InvalidToken as exc:
            raise DecryptionError("Cannot decrypt value") from exc

    def rotate(self, token: str) -> str:
        try:
            return self._fernet.rotate(token.encode("ascii")).decode("ascii")
        except InvalidToken as exc:
            raise DecryptionError("Cannot decrypt value") from exc
