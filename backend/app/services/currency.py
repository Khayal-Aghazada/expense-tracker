import json
import logging
import time
from collections.abc import Callable
from datetime import timedelta
from decimal import Decimal

import httpx
from sqlalchemy.orm import Session

from app.core.errors import BadRequestError
from app.core.money import MAX_RATE, MIN_RATE, convert_between
from app.core.timeutil import from_storage, to_vienna, utc_now
from app.models.rate import Rate
from app.repositories.rate import RateRepository
from app.schemas.card import CardCurrency
from app.schemas.currency import RateOut, RatesOut

logger = logging.getLogger("app.currency")

BASE_CODE = CardCurrency.EUR.value
FALLBACK_RATES = {BASE_CODE: Decimal(1), CardCurrency.AZN.value: Decimal("0.5462963"), CardCurrency.USD.value: Decimal("0.92592593")}
FETCHED_CODES = tuple(code for code in FALLBACK_RATES if code != BASE_CODE)
CACHE_TTL = timedelta(minutes=10)
STALE_AFTER = timedelta(hours=6)
RATE_PRECISION = Decimal("0.00000001")


class RateSourceError(Exception):
    pass


class RateSource:
    url = "https://open.er-api.com/v6/latest/EUR"
    timeout = 5.0
    attempts = 3
    backoff = 0.5

    def __init__(self, transport: httpx.BaseTransport | None = None, sleep: Callable[[float], None] = time.sleep):
        self.transport = transport
        self.sleep = sleep

    def fetch(self) -> dict[str, Decimal]:
        for attempt in range(self.attempts):
            try:
                return self._request()
            except (httpx.HTTPError, ValueError, KeyError, TypeError, ArithmeticError):
                if attempt < self.attempts - 1:
                    self.sleep(self.backoff * 2**attempt)
        raise RateSourceError()

    def _request(self) -> dict[str, Decimal]:
        with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
            response = client.get(self.url)
        response.raise_for_status()
        payload = json.loads(response.text, parse_float=Decimal)
        if payload["result"] != "success":
            raise ValueError("Rate source failure")
        return {code: self._base_value(payload["rates"][code]) for code in FETCHED_CODES}

    @staticmethod
    def _base_value(quote: Decimal | int) -> Decimal:
        value = (1 / Decimal(quote)).quantize(RATE_PRECISION)
        if not MIN_RATE <= value <= MAX_RATE:
            raise ValueError("Rate out of bounds")
        return value


class CurrencyService:
    def __init__(self, session: Session, user_id: int, source: RateSource):
        self.session = session
        self.source = source
        self.rates = RateRepository(session, user_id)

    def list_rates(self) -> RatesOut:
        return self._present(self._ensure())

    def refresh(self, force: bool = False) -> RatesOut:
        rows = self._ensure()
        targets = [row for row in rows if row.code in FETCHED_CODES and (force or not row.is_manual)]
        if not force and all(self._is_fresh(row, CACHE_TTL) for row in targets):
            return self._present(rows)
        try:
            quotes = self.source.fetch()
        except RateSourceError:
            logger.warning("Rate refresh failed")
            return self._present(rows)
        now = utc_now()
        for row in targets:
            row.rate = str(quotes[row.code])
            row.is_manual = False
            row.fetched_at = now
        self.session.commit()
        return self._present(rows)

    def set_manual(self, code: str, rate: Decimal) -> RatesOut:
        row = self._editable(code)
        row.rate = str(rate)
        row.is_manual = True
        self.session.commit()
        return self._present(self._ensure())

    def reset(self, code: str) -> RatesOut:
        row = self._editable(code)
        row.rate = str(FALLBACK_RATES[code])
        row.is_manual = False
        row.fetched_at = None
        self.session.commit()
        return self.refresh()

    def convert(self, minor: int, source_code: str, target_code: str) -> int:
        values = self._values()
        return convert_between(minor, values[source_code], values[target_code])

    def converter(self, target_code: str) -> Callable[[int, str], int]:
        values = self._values()
        return lambda minor, source_code: convert_between(minor, values[source_code], values[target_code])

    def factors(self, target_code: str) -> dict[str, float]:
        values = self._values()
        return {code: float(rate / values[target_code]) for code, rate in values.items()}

    def _values(self) -> dict[str, Decimal]:
        return {row.code: Decimal(row.rate) for row in self._ensure()}

    def _ensure(self) -> list[Rate]:
        existing = {row.code for row in self.rates.list_all()}
        missing = [code for code in FALLBACK_RATES if code not in existing]
        for code in missing:
            self.rates.add(Rate(code=code, rate=str(FALLBACK_RATES[code]), is_manual=False))
        if missing:
            self.session.commit()
        return self.rates.list_all()

    def _editable(self, code: str) -> Rate:
        if code == BASE_CODE:
            raise BadRequestError()
        self._ensure()
        return self.rates.find_by_code(code)

    @staticmethod
    def _is_fresh(row: Rate, window: timedelta) -> bool:
        return row.fetched_at is not None and utc_now() - from_storage(row.fetched_at) <= window

    def _present(self, rows: list[Rate]) -> RatesOut:
        automatic = [row for row in rows if row.code in FETCHED_CODES and not row.is_manual]
        fetched = [from_storage(row.fetched_at) for row in automatic if row.fetched_at is not None]
        return RatesOut(
            rates=[
                RateOut(
                    code=row.code,
                    rate=Decimal(row.rate),
                    is_manual=row.is_manual,
                    fetched_at=None if row.fetched_at is None else to_vienna(row.fetched_at),
                )
                for row in rows
            ],
            stale=not all(self._is_fresh(row, STALE_AFTER) for row in automatic),
            stale_since=to_vienna(min(fetched)) if fetched else None,
        )
