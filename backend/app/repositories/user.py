from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import User


class UserRepository:
    def __init__(self, session: Session):
        self.session = session

    def get_by_email(self, email: str) -> User | None:
        return self.session.scalar(select(User).where(User.email == email))

    def get_by_id(self, user_id: int) -> User | None:
        return self.session.scalar(select(User).where(User.id == user_id))

    def add(self, user: User) -> User:
        self.session.add(user)
        self.session.flush()
        return user

    def list_deliverable(self) -> list[User]:
        return list(self.session.scalars(select(User).where(User.is_active.is_(True), User.is_verified.is_(True)).order_by(User.id)))
