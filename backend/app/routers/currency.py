from fastapi import APIRouter, Depends, Query

from app.core.money import from_minor, to_minor
from app.deps import get_currency_service
from app.schemas.card import Balance, CardCurrency
from app.schemas.currency import ConvertOut, RatesOut, RateUpdate
from app.services.currency import CurrencyService

router = APIRouter(prefix="/api/currency", tags=["currency"])


@router.get("/rates", response_model=RatesOut)
def list_rates(service: CurrencyService = Depends(get_currency_service)) -> RatesOut:
    return service.list_rates()


@router.post("/rates/refresh", response_model=RatesOut)
def refresh_rates(force: bool = False, service: CurrencyService = Depends(get_currency_service)) -> RatesOut:
    return service.refresh(force)


@router.put("/rates/{code}", response_model=RatesOut)
def set_rate(code: CardCurrency, payload: RateUpdate, service: CurrencyService = Depends(get_currency_service)) -> RatesOut:
    return service.set_manual(code.value, payload.rate)


@router.delete("/rates/{code}", response_model=RatesOut)
def reset_rate(code: CardCurrency, service: CurrencyService = Depends(get_currency_service)) -> RatesOut:
    return service.reset(code.value)


@router.get("/convert", response_model=ConvertOut)
def convert(
    amount: Balance,
    source: CardCurrency = Query(alias="from"),
    target: CardCurrency = Query(alias="to"),
    service: CurrencyService = Depends(get_currency_service),
) -> ConvertOut:
    converted = service.convert(to_minor(amount), source.value, target.value)
    return ConvertOut(amount=from_minor(converted), currency=target)
