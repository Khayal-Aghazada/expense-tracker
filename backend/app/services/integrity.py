from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.repositories.maintenance import MaintenanceRepository
from app.services.balance import BalanceService, Drift


@dataclass(frozen=True)
class UserDrift:
    user_id: int
    drift: Drift


class IntegrityService:
    def __init__(self, session: Session):
        self.session = session
        self.user_ids = MaintenanceRepository(session).user_ids

    def scan(self) -> list[UserDrift]:
        return [UserDrift(user_id, entry) for user_id in self.user_ids() for entry in BalanceService(self.session, user_id).drift()]

    def repair(self) -> list[UserDrift]:
        repaired = [UserDrift(user_id, entry) for user_id in self.user_ids() for entry in BalanceService(self.session, user_id).repair()]
        self.session.commit()
        return repaired
