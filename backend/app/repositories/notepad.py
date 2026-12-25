from app.models.notepad import Notepad
from app.repositories.base import BaseRepository


class NotepadRepository(BaseRepository[Notepad]):
    model = Notepad

    def find_own(self) -> Notepad | None:
        return self.session.scalar(self._scoped())
