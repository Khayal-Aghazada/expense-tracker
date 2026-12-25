from sqlalchemy import delete

from app.core.timeutil import utc_now
from app.models.recovery_code import RecoveryCode
from app.repositories.base import BaseRepository
from app.repositories.bulk import bulk_delete


class RecoveryCodeRepository(BaseRepository[RecoveryCode]):
    model = RecoveryCode

    def replace_all(self, code_hashes: list[str]) -> None:
        self.delete_all()
        for code_hash in code_hashes:
            self.add(RecoveryCode(code_hash=code_hash))

    def delete_all(self) -> None:
        bulk_delete(self.session, delete(RecoveryCode).where(RecoveryCode.user_id == self.user_id))

    def consume(self, code_hash: str) -> bool:
        entity = self.session.scalar(self._scoped().where(RecoveryCode.code_hash == code_hash, RecoveryCode.used_at.is_(None)))
        if entity is None:
            return False
        entity.used_at = utc_now()
        return True
