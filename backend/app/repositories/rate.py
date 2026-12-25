from app.models.rate import Rate
from app.repositories.base import BaseRepository


class RateRepository(BaseRepository[Rate]):
    model = Rate

    def list_all(self) -> list[Rate]:
        return list(self.session.scalars(self._scoped().order_by(Rate.code)))

    def find_by_code(self, code: str) -> Rate | None:
        return self.session.scalar(self._scoped().where(Rate.code == code))
