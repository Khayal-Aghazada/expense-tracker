from sqlalchemy.orm import Session

from app.core.money import from_minor
from app.models.debt import DebtDirection
from app.models.user import User
from app.repositories.debt import DebtRepository
from app.schemas.debt import DebtSummaryOut, PersonTotalOut
from app.services.currency import CurrencyService


class DebtTotalsService:
    def __init__(self, session: Session, user: User, currency: CurrencyService):
        self.debts = DebtRepository(session, user.id)
        self.preferred = user.preferred_currency
        self.currency = currency

    def build(self, target: str | None = None) -> DebtSummaryOut:
        code = target or self.preferred
        convert = self.currency.converter(code)
        owed_to_me: dict[str, int] = {}
        i_owe: dict[str, int] = {}
        names: dict[str, str] = {}
        for debt in self.debts.list_open():
            key = debt.person.casefold()
            names.setdefault(key, debt.person)
            side = owed_to_me if debt.direction == DebtDirection.OWED_TO_ME.value else i_owe
            side[key] = side.get(key, 0) + convert(debt.remaining, debt.currency)
        return DebtSummaryOut(
            currency=code,
            owed_to_me=from_minor(sum(owed_to_me.values())),
            i_owe=from_minor(sum(i_owe.values())),
            people=[
                PersonTotalOut(person=names[key], owed_to_me=from_minor(owed_to_me.get(key, 0)), i_owe=from_minor(i_owe.get(key, 0)))
                for key in sorted(names)
            ],
        )
