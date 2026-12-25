from cryptography.fernet import Fernet
from sqlalchemy.orm import Session

from app.config import FERNET_KEYS_FILE, Settings, write_secret_file
from app.core.crypto import Cipher
from app.repositories.maintenance import MaintenanceRepository


class KeyRotationError(RuntimeError):
    pass


def rotate_keys(settings: Settings, session: Session, environment_keys: str, drop_old: bool = False) -> int:
    if environment_keys:
        raise KeyRotationError("FERNET_KEYS is set in the environment; rotate it there")
    keys_path = settings.instance_dir / FERNET_KEYS_FILE
    if not keys_path.is_file():
        raise KeyRotationError("Fernet key file not found")
    new_key = Fernet.generate_key().decode()
    keys = [new_key, *settings.fernet_key_list]
    cipher = Cipher(keys)
    write_secret_file(keys_path, ",".join(keys))
    rotated = 0
    for row, column in MaintenanceRepository(session).encrypted_values():
        setattr(row, column, cipher.rotate(getattr(row, column)))
        rotated += 1
    session.commit()
    if drop_old:
        write_secret_file(keys_path, new_key)
    return rotated
