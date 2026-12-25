from datetime import date

from pydantic import model_validator

from app.schemas.base import StrictModel
from app.schemas.card import CardCurrency
from app.schemas.tag import TagFilter, TagName

MAX_RANGE_DAYS = 5 * 365 + 2


class OptionalRange(StrictModel):
    date_from: date | None = None
    date_to: date | None = None

    @model_validator(mode="after")
    def _ordered(self):
        if self.date_from and self.date_to and self.date_from > self.date_to:
            self.date_from, self.date_to = self.date_to, self.date_from
        return self


class CurrencyRange(OptionalRange, TagFilter):
    currency: CardCurrency | None = None


class TagReportRange(OptionalRange):
    tag: TagName


class RequiredRange(StrictModel):
    date_from: date
    date_to: date
    tag: TagName | None = None

    @model_validator(mode="after")
    def _ordered_and_bounded(self):
        if self.date_from > self.date_to:
            self.date_from, self.date_to = self.date_to, self.date_from
        if (self.date_to - self.date_from).days > MAX_RANGE_DAYS:
            raise ValueError("Range too long")
        return self
