from datetime import timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy.orm import Session

from app.core.money import convert_between
from app.core.timeutil import utc_now
from app.deps import get_rate_source
from app.models.rate import Rate
from app.models.user import User
from app.repositories.rate import RateRepository
from app.services.currency import CurrencyService, RateSource, RateSourceError
from tests.test_auth import csrf_client, db, login, mailbox, verified

RATES = "/api/currency/rates"
QUOTES = {"result": "success", "rates": {"EUR": 1, "USD": 0.8, "AZN": 1.7}}


class FakeSource:
    def __init__(self, quotes=None):
        self.quotes = quotes
        self.calls = 0

    def fetch(self):
        self.calls += 1
        if self.quotes is None:
            raise RateSourceError()
        return self.quotes


@pytest.fixture
def signed_in(verified):
    login(verified)
    return verified


@pytest.fixture
def source(signed_in):
    fake = FakeSource({"USD": Decimal("1.25"), "AZN": Decimal("0.5882353")})
    signed_in.app.dependency_overrides[get_rate_source] = lambda: fake
    return fake


def by_code(response):
    return {item["code"]: item for item in response.json()["rates"]}


def test_rates_require_authentication(client):
    assert client.get(RATES).status_code == 401


def test_defaults_are_fallbacks_and_stale(signed_in):
    body = signed_in.get(RATES).json()
    assert {item["code"]: Decimal(item["rate"]) for item in body["rates"]} == {"AZN": Decimal("0.5462963"), "EUR": Decimal("1"), "USD": Decimal("0.92592593")}
    assert body["stale"] is True
    assert body["stale_since"] is None


def test_refresh_updates_rates_and_clears_stale(signed_in, source):
    response = signed_in.post(f"{RATES}/refresh")
    body = response.json()
    assert Decimal(by_code(response)["USD"]["rate"]) == Decimal("1.25")
    assert body["stale"] is False
    assert body["stale_since"] is not None
    assert source.calls == 1


def test_refresh_uses_cache_unless_forced(signed_in, source):
    signed_in.post(f"{RATES}/refresh")
    signed_in.post(f"{RATES}/refresh")
    assert source.calls == 1
    signed_in.post(f"{RATES}/refresh", params={"force": "true"})
    assert source.calls == 2


def test_refresh_failure_keeps_rates_and_marks_stale(signed_in):
    signed_in.app.dependency_overrides[get_rate_source] = lambda: FakeSource()
    response = signed_in.post(f"{RATES}/refresh")
    assert response.status_code == 200
    assert response.json()["stale"] is True
    assert Decimal(by_code(response)["USD"]["rate"]) == Decimal("0.92592593")


def test_manual_override_is_sticky_until_forced(signed_in, source):
    response = signed_in.put(f"{RATES}/USD", json={"rate": "1.5"})
    assert by_code(response)["USD"]["is_manual"] is True
    refreshed = signed_in.post(f"{RATES}/refresh")
    assert Decimal(by_code(refreshed)["USD"]["rate"]) == Decimal("1.5")
    assert Decimal(by_code(refreshed)["AZN"]["rate"]) == Decimal("0.5882353")
    forced = signed_in.post(f"{RATES}/refresh", params={"force": "true"})
    assert by_code(forced)["USD"]["is_manual"] is False
    assert Decimal(by_code(forced)["USD"]["rate"]) == Decimal("1.25")


def test_reset_restores_automatic_rate(signed_in, source):
    signed_in.put(f"{RATES}/USD", json={"rate": "1.5"})
    response = signed_in.delete(f"{RATES}/USD")
    assert by_code(response)["USD"]["is_manual"] is False
    assert Decimal(by_code(response)["USD"]["rate"]) == Decimal("1.25")


def test_eur_is_not_editable(signed_in):
    assert signed_in.put(f"{RATES}/EUR", json={"rate": "2"}).status_code == 400
    assert signed_in.delete(f"{RATES}/EUR").status_code == 400


@pytest.mark.parametrize("rate", ["0", "-1", "0.0001", "100000", "abc", "1.123456789"])
def test_manual_rate_rejects_invalid(signed_in, rate):
    assert signed_in.put(f"{RATES}/USD", json={"rate": rate}).status_code == 422


def test_unknown_currency_rejected(signed_in):
    assert signed_in.put(f"{RATES}/GBP", json={"rate": "1"}).status_code == 422


def test_convert_endpoint(signed_in):
    response = signed_in.get("/api/currency/convert", params={"amount": "100", "from": "EUR", "to": "AZN"})
    assert response.json() == {"amount": "183.05", "currency": "AZN"}
    same = signed_in.get("/api/currency/convert", params={"amount": "12.34", "from": "EUR", "to": "EUR"})
    assert same.json()["amount"] == "12.34"


def test_conversion_rounds_half_even():
    assert convert_between(25, Decimal("1"), Decimal("2")) == 12
    assert convert_between(35, Decimal("1"), Decimal("2")) == 18
    assert convert_between(1000, Decimal("1.08"), Decimal("0.59")) == 1831


def test_rates_are_isolated_per_user(migrated_engine):
    with Session(migrated_engine) as session:
        first, second = (User(email=f"rate{index}@example.com", password_hash="x") for index in range(2))
        session.add_all([first, second])
        session.commit()
        service = CurrencyService(session, first.id, FakeSource())
        service.set_manual("USD", Decimal("2"))
        assert service.convert(100, "USD", "EUR") == 200
        other = CurrencyService(session, second.id, FakeSource())
        assert other.convert(100, "USD", "EUR") == 93
        assert RateRepository(session, second.id).find_by_code("USD").rate == "0.92592593"
        assert session.query(Rate).count() == 6


def source_with(handler):
    delays = []
    return RateSource(transport=httpx.MockTransport(handler), sleep=delays.append), delays


def test_source_converts_quotes_to_base_value():
    source, _ = source_with(lambda request: httpx.Response(200, json=QUOTES))
    assert source.fetch() == {"USD": Decimal("1.25000000"), "AZN": Decimal("0.58823529")}


def test_source_retries_with_backoff_then_succeeds():
    attempts = []

    def handler(request):
        attempts.append(request)
        return httpx.Response(500) if len(attempts) < 3 else httpx.Response(200, json=QUOTES)

    source, delays = source_with(handler)
    assert source.fetch()["USD"] == Decimal("1.25000000")
    assert delays == [0.5, 1.0]


def test_source_gives_up_after_attempts():
    source, delays = source_with(lambda request: httpx.Response(500))
    with pytest.raises(RateSourceError):
        source.fetch()
    assert len(delays) == 2


@pytest.mark.parametrize(
    "payload",
    [{"result": "error"}, {"result": "success", "rates": {"USD": 0}}, {"result": "success", "rates": {"USD": 0.8}}, {"result": "success", "rates": {"USD": 0.00001, "AZN": 1}}],
)
def test_source_rejects_bad_payload(payload):
    source, _ = source_with(lambda request: httpx.Response(200, json=payload))
    with pytest.raises(RateSourceError):
        source.fetch()


def test_stale_since_reports_oldest_fetch(signed_in, source, db):
    signed_in.post(f"{RATES}/refresh")
    db.query(Rate).filter(Rate.code == "USD").update({"fetched_at": utc_now() - timedelta(hours=7)})
    db.commit()
    body = signed_in.get(RATES).json()
    assert body["stale"] is True
    assert body["stale_since"] is not None
