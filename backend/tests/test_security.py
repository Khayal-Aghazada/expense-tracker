import logging
import re

import pytest
from fastapi.testclient import TestClient

from app.config import FRONTEND_DIR
from app.core.headers import CSP
from app.main import create_app
from tests.test_auth import PASSWORD, arm_csrf, login, register

OWNER = "owner@example.com"
INTRUDER = "intruder@example.com"
SAFE_METHODS = {"get", "head", "options"}
PATH_PARAMETER = re.compile(r"\{[^}]+\}")


@pytest.fixture
def app(settings, migrated_engine):
    return create_app(settings.model_copy(update={"auto_verify_in_debug": True}), migrated_engine)


@pytest.fixture
def clients(app):
    with TestClient(app, base_url="http://localhost") as owner, TestClient(app, base_url="http://localhost") as intruder:
        for client, email in ((owner, OWNER), (intruder, INTRUDER)):
            arm_csrf(client)
            assert register(client, email).status_code == 202
            assert login(client, email).status_code == 200
        yield owner, intruder


def unsafe_operations(app):
    paths = app.openapi()["paths"]
    return [(method.upper(), PATH_PARAMETER.sub("1", path)) for path, methods in paths.items() for method in methods if method not in SAFE_METHODS]


def test_session_cookie_flags(app):
    with TestClient(app, base_url="http://localhost") as client:
        arm_csrf(client)
        register(client)
        cookies = {header.split("=", 1)[0]: header.lower() for header in login(client).headers.get_list("set-cookie")}
    for name in ("access_token", "refresh_token"):
        assert "httponly" in cookies[name] and "samesite=strict" in cookies[name]
    assert "path=/;" in cookies["access_token"] and "max-age=900" in cookies["access_token"]
    assert "path=/api/auth/refresh" in cookies["refresh_token"] and "max-age=604800" in cookies["refresh_token"]
    assert "httponly" not in cookies["csrf_token"] and "samesite=strict" in cookies["csrf_token"]
    assert not any("secure" in value for value in cookies.values())


def test_session_cookies_secure_on_non_local_host(app):
    with TestClient(app, base_url="https://example.test") as remote:
        arm_csrf(remote)
        register(remote)
        headers = login(remote).headers.get_list("set-cookie")
        assert len(headers) == 3 and all("secure" in header.lower() for header in headers)


def test_every_state_changing_route_requires_csrf(app, client):
    operations = unsafe_operations(app)
    assert len(operations) > 40
    for method, path in operations:
        assert client.request(method, path, json={}).status_code == 403, (method, path)


def test_every_state_changing_route_rejects_foreign_origin(app, clients):
    owner, _ = clients
    for method, path in unsafe_operations(app):
        response = owner.request(method, path, json={}, headers={"Origin": "http://evil.example"})
        assert response.status_code == 403, (method, path)


def test_no_get_route_changes_state(app):
    paths = app.openapi()["paths"]
    assert {method for methods in paths.values() for method in methods} <= {"get", "post", "put", "patch", "delete"}


def test_security_headers_on_every_response_type(clients):
    owner, _ = clients
    for response in (owner.get("/api/cards"), owner.get("/api/missing"), owner.get("/"), owner.get("/js/app.js"), TestClient(owner.app).get("/api/cards")):
        assert response.headers["content-security-policy"] == CSP
        assert response.headers["x-frame-options"] == "DENY"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["referrer-policy"] == "no-referrer"


def test_api_responses_are_not_cacheable(clients):
    owner, _ = clients
    assert owner.get("/api/cards").headers["cache-control"] == "no-store"
    assert owner.get("/api/account/profile").headers["cache-control"] == "no-store"
    assert owner.get("/api/cards/999").headers["cache-control"] == "no-store"
    assert owner.post("/api/auth/login", json={"email": "x@example.com", "password": "y"}).headers["cache-control"] == "no-store"


def test_csp_forbids_inline_and_remote_code():
    directives = dict(part.strip().split(" ", 1) for part in CSP.split(";") if part.strip())
    assert "'unsafe-inline'" not in CSP and "'unsafe-eval'" not in CSP
    assert directives["default-src"] == "'self'" and directives["object-src"] == "'none'"
    assert directives["frame-ancestors"] == "'none'" and directives["connect-src"] == "'self'"
    assert directives["script-src"].split() == ["'self'"] and directives["style-src"].split() == ["'self'"]
    assert "http" not in CSP


def test_frontend_has_no_inline_code():
    html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
    assert not re.search(r"<script(?![^>]*\bsrc=)", html)
    assert not re.search(r"<style|\sstyle=|\son\w+=", html)
    sources = "\n".join(path.read_text(encoding="utf-8") for path in (FRONTEND_DIR / "js").rglob("*.js"))
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(", sources)


def test_hsts_only_when_secure(settings, migrated_engine):
    secure = create_app(settings.model_copy(update={"cookie_secure": True}), migrated_engine)
    with TestClient(secure) as client:
        assert "max-age=" in client.get("/health").headers["strict-transport-security"]


def test_cors_is_not_enabled(clients):
    owner, _ = clients
    response = owner.get("/api/cards", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in response.headers
    assert owner.options("/api/cards", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"}).status_code in (400, 405)


def test_docs_and_openapi_are_debug_only(settings, migrated_engine):
    hidden = create_app(settings.model_copy(update={"debug": False, "secret_key": "k" * 40}), migrated_engine)
    with TestClient(hidden) as client:
        assert client.get("/openapi.json").status_code == 404
        assert client.get("/docs").status_code == 404


def test_health_reveals_nothing_internal(client):
    assert client.get("/health").json() == {"status": "ok"}


@pytest.fixture
def owned(clients):
    owner, intruder = clients
    card = owner.post("/api/cards", json={"label": "Mine", "number": "4111111111111111", "amount": "100.00"}).json()
    transaction = owner.post(
        "/api/transactions", json={"occurred_at": "2026-03-01T12:00:00", "amount": "5.00", "type": "EXPENSE", "card_id": card["id"], "comments": "private"}
    ).json()
    goal = owner.post("/api/goals", json={"title": "Trip", "needed": "500.00", "target_date": "2027-01-01"}).json()
    bill = owner.post("/api/recurring", json={"title": "Rent", "amount": "300.00", "currency": "EUR", "frequency": "monthly", "next_occurrence": "2027-01-01"}).json()
    family = owner.get("/api/account/sessions").json()[0]["family_id"]
    return intruder, {"card": card, "transaction": transaction, "goal": goal, "bill": bill, "family": family}


def foreign_requests(items):
    card, transaction, goal, bill = (items[key]["id"] for key in ("card", "transaction", "goal", "bill"))
    update = {"occurred_at": "2026-03-02T12:00:00", "amount": "9.00", "type": "EXPENSE", "card_id": card, "version": 1}
    goal_body = {"title": "Hijack", "needed": "1.00", "target_date": "2027-01-01"}
    bill_body = {"title": "Hijack", "amount": "1.00", "currency": "EUR", "frequency": "monthly", "next_occurrence": "2027-01-01"}
    return [
        ("PATCH", f"/api/cards/{card}", {"label": "Hijack"}),
        ("DELETE", f"/api/cards/{card}", None),
        ("GET", f"/api/cards/{card}/number", None),
        ("GET", f"/api/transactions/{transaction}", None),
        ("PUT", f"/api/transactions/{transaction}", update),
        ("DELETE", f"/api/transactions/{transaction}", None),
        ("POST", "/api/transactions", {**update, "version": None} | {"occurred_at": "2026-03-03T12:00:00"}),
        ("GET", f"/api/goals/{goal}", None),
        ("PUT", f"/api/goals/{goal}", goal_body),
        ("POST", f"/api/goals/{goal}/achieve", None),
        ("DELETE", f"/api/goals/{goal}", None),
        ("GET", f"/api/recurring/{bill}", None),
        ("PUT", f"/api/recurring/{bill}", bill_body),
        ("POST", f"/api/recurring/{bill}/pay", None),
        ("DELETE", f"/api/recurring/{bill}", None),
        ("DELETE", f"/api/account/sessions/{items['family']}", None),
    ]


def test_cross_user_access_is_not_found_on_every_router(owned):
    intruder, items = owned
    for method, path, body in foreign_requests(items):
        payload = {key: value for key, value in body.items() if value is not None} if body else None
        response = intruder.request(method, path, json=payload)
        assert response.status_code == 404, (method, path, response.status_code, response.text)


def test_cross_user_bulk_operations_touch_nothing(owned):
    intruder, items = owned
    transaction = items["transaction"]["id"]
    intruder.post("/api/transactions/bulk-delete", json={"ids": [transaction]})
    intruder.post("/api/transactions/bulk-undo", json={"ids": [transaction]})
    assert intruder.get("/api/transactions").json() == []
    assert intruder.get("/api/cards").json() == []
    assert intruder.get("/api/goals").json() == []
    assert intruder.get("/api/recurring").json() == []


def test_owner_data_is_untouched_after_intrusion(owned, clients):
    intruder, items = owned
    owner, _ = clients
    for method, path, body in foreign_requests(items):
        payload = {key: value for key, value in body.items() if value is not None} if body else None
        intruder.request(method, path, json=payload)
    intruder.post("/api/transactions/bulk-delete", json={"ids": [items["transaction"]["id"]]})
    assert [card["amount"] for card in owner.get("/api/cards").json()] == ["95.00"]
    assert len(owner.get("/api/transactions").json()) == 1
    assert owner.get(f"/api/goals/{items['goal']['id']}").status_code == 200
    assert owner.get(f"/api/recurring/{items['bill']['id']}").status_code == 200
    assert len(owner.get("/api/account/sessions").json()) == 1


def test_intruder_listings_and_exports_are_empty(owned):
    intruder, _ = owned
    assert [entry["event"] for entry in intruder.get("/api/account/audit").json()] == ["login_success"]
    assert intruder.get("/api/cards/drift").json() == []
    assert intruder.get("/api/data/export?format=csv").text.count("private") == 0


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/api/auth/register", {"email": "new{n}@example.com", "password": PASSWORD}),
        ("/api/auth/login", {"email": "ghost@example.com", "password": PASSWORD}),
        ("/api/auth/resend-verification", {"email": "ghost@example.com"}),
        ("/api/auth/password-reset/request", {"email": "ghost@example.com"}),
        ("/api/auth/password-reset/confirm", {"token": "t" * 40, "password": PASSWORD}),
    ],
)
def test_auth_routes_are_rate_limited(client, path, body):
    arm_csrf(client)
    codes = [client.post(path, json={key: value.format(n=index) if key == "email" else value for key, value in body.items()}).status_code for index in range(11)]
    assert 429 not in codes[:10]
    assert codes[10] == 429


def test_logs_never_contain_secrets(clients, caplog):
    owner, _ = clients
    caplog.set_level(logging.DEBUG)
    owner.put("/api/account/notepad", json={"content": "notepad-secret-text"})
    owner.post("/api/cards", json={"label": "Logged", "number": "5500000000000004", "amount": "1.00"})
    owner.post("/api/auth/login", json={"email": OWNER, "password": "wrong-password-value"})
    owner.get("/api/auth/me")
    csrf_token, access_token = owner.cookies["csrf_token"], owner.cookies["access_token"]
    logged = "\n".join(record.getMessage() for record in caplog.records)
    for secret in (PASSWORD, "wrong-password-value", "notepad-secret-text", "5500000000000004", csrf_token, access_token, "4111111111111111"):
        assert secret not in logged


def test_errors_are_generic(client):
    arm_csrf(client)
    response = client.post("/api/auth/login", json={"email": "not-an-email"})
    assert response.status_code == 422 and response.json() == {"detail": "Invalid input", "code": "invalid_input"}
    assert client.post("/api/auth/login", content="{broken", headers={"Content-Type": "application/json"}).json() == {"detail": "Invalid input", "code": "invalid_input"}


def test_unhandled_errors_keep_security_headers_and_leak_nothing(app, clients, monkeypatch, caplog):
    from app.services.card import CardService

    def explode(self):
        raise RuntimeError("-".join(["leaked", "secret", "value"]))

    monkeypatch.setattr(CardService, "list_all", explode)
    caplog.set_level(logging.DEBUG)
    owner, _ = clients
    with TestClient(app, base_url="http://localhost", raise_server_exceptions=False) as crashing:
        crashing.cookies.update(owner.cookies)
        response = crashing.get("/api/cards")
    assert response.status_code == 500 and response.json() == {"detail": "Internal server error", "code": "internal_error"}
    assert response.headers["content-security-policy"] == CSP
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-request-id"]
    logged = "\n".join(record.getMessage() for record in caplog.records)
    assert "RuntimeError" in logged and "leaked-secret-value" not in logged
