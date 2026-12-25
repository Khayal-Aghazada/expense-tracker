import csv
import io

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.models.tag import Tag, TransactionTag
from app.repositories.audit import AuditRepository
from app.services.balance import BalanceService
from tests.test_auth import OTHER_PASSWORD, arm_csrf, csrf_client, db, login, mailbox, register, verified
from tests.test_balance import TRANSACTIONS, add_transaction, balance, make_card, signed_in
from tests.test_import import EXPORT, IMPORT, PREVIEW, block, upload

TAGS = "/api/tags"
DASHBOARD = "/api/dashboard"
TOP = "/api/reports/top"
TAG_REPORT = "/api/reports/tag"
PDF = "/api/reports/pdf"
OTHER_EMAIL = "other@example.com"


@pytest.fixture
def card(signed_in):
    return make_card(signed_in, label="Revolut")


def tag_names(client):
    return {tag["name"]: tag["usage_count"] for tag in client.get(TAGS).json()}


def listed(client, **params):
    return sorted(item["amount"] for item in client.get(TRANSACTIONS, params=params).json())


@pytest.fixture
def tagged(signed_in, card):
    add_transaction(signed_in, card["id"], amount="10.00", tags=["trip", "food"])
    add_transaction(signed_in, card["id"], amount="20.00", tags=["trip"])
    add_transaction(signed_in, card["id"], amount="30.00", tags=["Food"], category="Shopping")
    add_transaction(signed_in, card["id"], amount="40.00")
    add_transaction(signed_in, card["id"], amount="5.00", type="INCOME", category="Bank", tags=["trip"])
    return signed_in


def test_tags_require_authentication(client):
    assert client.get(TAGS).status_code == 401
    assert client.get(TAG_REPORT, params={"tag": "x"}).status_code == 401


def test_tags_are_created_trimmed_and_case_insensitive(signed_in, card):
    created = add_transaction(signed_in, card["id"], tags=["  Trip 2026 ", "trip 2026", "food_1", "a-b"])
    assert created["tags"] == ["a-b", "food_1", "Trip 2026"]
    again = add_transaction(signed_in, card["id"], tags=["TRIP 2026"])
    assert again["tags"] == ["Trip 2026"]
    assert tag_names(signed_in) == {"a-b": 1, "food_1": 1, "Trip 2026": 2}


@pytest.mark.parametrize("name", ["", "   ", "a" * 31, "bad,comma", "semi;colon", "emo🏷ji", "dot.name"])
def test_invalid_tag_names_are_rejected(signed_in, card, name):
    response = signed_in.post(TRANSACTIONS, json={"occurred_at": "2026-03-01T12:00:00", "amount": "1.00", "type": "EXPENSE", "card_id": card["id"], "tags": [name]})
    assert response.status_code == 422
    assert signed_in.get(TAGS).json() == []


def test_unicode_letters_are_allowed(signed_in, card):
    assert add_transaction(signed_in, card["id"], tags=["Еда", "café"])["tags"] == ["café", "Еда"]


def test_limit_of_ten_tags_per_transaction(signed_in, card):
    assert len(add_transaction(signed_in, card["id"], tags=[f"t{index}" for index in range(10)])["tags"]) == 10
    payload = {"occurred_at": "2026-03-01T12:00:00", "amount": "1.00", "type": "EXPENSE", "card_id": card["id"], "tags": [f"u{index}" for index in range(11)]}
    assert signed_in.post(TRANSACTIONS, json=payload).status_code == 422


def test_limit_of_two_hundred_tags_per_user_rolls_back(signed_in, card):
    for start in range(0, 200, 10):
        add_transaction(signed_in, card["id"], amount="1.00", tags=[f"tag{index}" for index in range(start, start + 10)])
    before = balance(signed_in, card["id"])
    count = len(signed_in.get(TRANSACTIONS, params={"limit": 100}).json())
    payload = {"occurred_at": "2026-03-01T12:00:00", "amount": "1.00", "type": "EXPENSE", "card_id": card["id"], "tags": ["tag0", "overflow"]}
    assert signed_in.post(TRANSACTIONS, json=payload).status_code == 422
    assert "overflow" not in tag_names(signed_in)
    assert len(tag_names(signed_in)) == 200
    assert balance(signed_in, card["id"]) == before
    assert len(signed_in.get(TRANSACTIONS, params={"limit": 100}).json()) == count


def test_update_replaces_tags_and_creates_new_ones(signed_in, card):
    created = add_transaction(signed_in, card["id"], tags=["old"])
    payload = {"occurred_at": created["occurred_at"], "amount": "25.50", "type": "EXPENSE", "card_id": card["id"], "version": created["version"], "tags": ["new"]}
    updated = signed_in.put(f"{TRANSACTIONS}/{created['id']}", json=payload)
    assert updated.json()["tags"] == ["new"]
    assert tag_names(signed_in) == {"new": 1, "old": 0}
    assert signed_in.get(f"{TRANSACTIONS}/{created['id']}").json()["tags"] == ["new"]


def test_failure_rolls_back_transaction_balance_and_new_tags(signed_in, card, monkeypatch):
    def explode(*_args, **_kwargs):
        raise RuntimeError

    monkeypatch.setattr(BalanceService, "apply", explode)
    payload = {"occurred_at": "2026-03-01T12:00:00", "amount": "1.00", "type": "EXPENSE", "card_id": card["id"], "tags": ["ghost"]}
    assert signed_in.post(TRANSACTIONS, json=payload).status_code == 500
    monkeypatch.undo()
    assert signed_in.get(TAGS).json() == []
    assert signed_in.get(TRANSACTIONS).json() == []
    assert balance(signed_in, card["id"]) == "100.00"


def test_filter_any_and_all(tagged):
    assert listed(tagged, tags="trip") == ["10.00", "20.00", "5.00"]
    assert listed(tagged, tags="trip,food") == ["10.00", "20.00", "30.00", "5.00"]
    assert listed(tagged, tags="trip,food", tag_mode="all") == ["10.00"]
    assert listed(tagged, tags="TRIP", tag_mode="all", type="EXPENSE") == ["10.00", "20.00"]
    assert listed(tagged, tags="missing") == []
    assert listed(tagged, tags="trip,missing", tag_mode="all") == []
    assert len(listed(tagged)) == 5


def test_filter_rejects_invalid_names(tagged):
    assert tagged.get(TRANSACTIONS, params={"tags": "bad;name"}).status_code == 422
    assert tagged.get(TRANSACTIONS, params={"tag_mode": "some"}).status_code == 422


def test_dashboard_and_top_accept_tag_filter(tagged):
    summary = tagged.get(DASHBOARD, params={"tags": "trip"}).json()["summary"]
    assert (summary["income"], summary["expenses"]) == ("5.00", "30.00")
    both = tagged.get(DASHBOARD, params={"tags": "trip,food", "tag_mode": "all"}).json()
    assert both["summary"]["expenses"] == "10.00"
    assert [item["category"] for item in both["categories"]] == ["Groceries"]
    top = tagged.get(TOP, params={"tags": "food"}).json()
    assert [item["amount"] for item in top["expenses"]] == ["30.00", "10.00"]
    assert top["earnings"] == []


def test_export_has_tags_column_and_filters(tagged):
    rows = list(csv.reader(io.StringIO(tagged.get(EXPORT, params={"format": "csv"}).content.decode("utf-8-sig"))))
    assert rows[0][-1] == "Tags"
    by_amount = {row[3]: row[-1] for row in rows[1:]}
    assert by_amount["10.00"] == "food, trip"
    assert by_amount["40.00"] == ""
    filtered = list(csv.reader(io.StringIO(tagged.get(EXPORT, params={"format": "csv", "tags": "food", "tag_mode": "any"}).content.decode("utf-8-sig"))))
    assert sorted(row[3] for row in filtered[1:]) == ["10.00", "30.00"]
    assert tagged.get(EXPORT, params={"format": "xlsx", "tags": "trip"}).status_code == 200


def test_rename_conflict_and_audit(tagged, db):
    ids = {name: tag_id for tag_id, name in ((tag["id"], tag["name"]) for tag in tagged.get(TAGS).json())}
    assert tagged.patch(f"{TAGS}/{ids['trip']}", json={"name": "FOOD"}).status_code == 409
    assert tagged.patch(f"{TAGS}/{ids['trip']}", json={"name": " bad;name "}).status_code == 422
    renamed = tagged.patch(f"{TAGS}/{ids['trip']}", json={"name": "Trip"})
    assert renamed.json() == {"id": ids["trip"], "name": "Trip", "usage_count": 3}
    assert tagged.patch(f"{TAGS}/{ids['trip']}", json={"name": "holiday"}).json()["name"] == "holiday"
    assert listed(tagged, tags="HOLIDAY") == ["10.00", "20.00", "5.00"]
    events = [entry.event for entry in AuditRepository(db, 1).recent(0, 50)]
    assert events.count("tag_rename") == 2


def test_merge_moves_links_without_duplicates(tagged, db):
    ids = {tag["name"]: tag["id"] for tag in tagged.get(TAGS).json()}
    assert tagged.post(f"{TAGS}/{ids["trip"]}/merge", json={"target_id": ids["trip"]}).status_code == 400
    merged = tagged.post(f"{TAGS}/{ids['trip']}/merge", json={"target_id": ids["food"]})
    assert merged.json() == {"id": ids["food"], "name": "food", "usage_count": 4}
    assert tag_names(tagged) == {"food": 4}
    assert listed(tagged, tags="food") == ["10.00", "20.00", "30.00", "5.00"]
    assert db.query(TransactionTag).count() == 4
    assert "tag_merge" in [entry.event for entry in AuditRepository(db, 1).recent(0, 50)]
    assert tagged.post(f"{TAGS}/{ids['trip']}/merge", json={"target_id": ids["food"]}).status_code == 404


def test_delete_removes_only_links(tagged, db):
    ids = {tag["name"]: tag["id"] for tag in tagged.get(TAGS).json()}
    assert tagged.delete(f"{TAGS}/{ids['trip']}").status_code == 204
    assert tagged.delete(f"{TAGS}/{ids['trip']}").status_code == 404
    assert tag_names(tagged) == {"food": 2}
    assert len(listed(tagged)) == 5
    assert db.query(Tag).count() == 1
    assert "tag_delete" in [entry.event for entry in AuditRepository(db, 1).recent(0, 50)]


def test_usage_counts_ignore_deleted_transactions(signed_in, card):
    created = add_transaction(signed_in, card["id"], tags=["solo"])
    signed_in.delete(f"{TRANSACTIONS}/{created['id']}")
    assert tag_names(signed_in) == {"solo": 0}


def test_cross_user_access_is_not_found(tagged, settings, migrated_engine, mailbox):
    ids = {tag["name"]: tag["id"] for tag in tagged.get(TAGS).json()}
    with TestClient(create_app(settings, migrated_engine), base_url="http://localhost") as other:
        arm_csrf(other)
        register(other, OTHER_EMAIL, OTHER_PASSWORD)
        other.post("/api/auth/verify-email", json={"token": mailbox(OTHER_EMAIL)[-1]})
        login(other, OTHER_EMAIL, OTHER_PASSWORD)
        own = make_card(other, label="Mine")
        mine = add_transaction(other, own["id"], tags=["trip"])
        mine_tag = other.get(TAGS).json()[0]["id"]
        assert other.get(TAGS).json() == [{"id": mine_tag, "name": "trip", "usage_count": 1}]
        assert mine_tag != ids["trip"]
        assert other.patch(f"{TAGS}/{ids['trip']}", json={"name": "x"}).status_code == 404
        assert other.delete(f"{TAGS}/{ids['trip']}").status_code == 404
        assert other.post(f"{TAGS}/{ids['trip']}/merge", json={"target_id": mine_tag}).status_code == 404
        assert other.post(f"{TAGS}/{mine_tag}/merge", json={"target_id": ids["trip"]}).status_code == 404
        assert other.get(TAG_REPORT, params={"tag": "food"}).status_code == 404
        assert listed(other, tags="food") == []
        assert [item["id"] for item in other.get(TRANSACTIONS, params={"tags": "trip"}).json()] == [mine["id"]]
    assert tag_names(tagged) == {"trip": 3, "food": 2}


def test_import_creates_tags_and_dedupes_on_tag_set(signed_in, card):
    text = block(extra="🏷 Tags: trip-2026, Food")
    assert upload(signed_in, text, PREVIEW).json()["new"] == 1
    assert signed_in.get(TAGS).json() == []
    assert upload(signed_in, text).json()["new"] == 1
    assert signed_in.get(TRANSACTIONS).json()[0]["tags"] == ["Food", "trip-2026"]
    assert upload(signed_in, block(extra="🏷 Tags: food,TRIP-2026")).json()["duplicate"] == 1
    assert upload(signed_in, block()).json()["new"] == 1
    assert upload(signed_in, block(extra="🏷 Tags: other")).json()["new"] == 1
    assert upload(signed_in, block()).json()["duplicate"] == 1
    assert tag_names(signed_in) == {"Food": 1, "other": 1, "trip-2026": 1}


@pytest.mark.parametrize("line", ["🏷 Tags: bad;name", "🏷 Tags: " + ", ".join(f"t{index}" for index in range(11)), "🏷 Tags: " + "x" * 31])
def test_import_rejects_invalid_tags_atomically(signed_in, card, line):
    text = block(extra="🏷 Tags: fine") + "\n" + block(when="02.03.26, 12:30", extra=line)
    report = upload(signed_in, text, PREVIEW).json()
    assert [issue["code"] for issue in report["issues"]] == ["invalid_tags"]
    assert upload(signed_in, text).status_code == 400
    assert signed_in.get(TRANSACTIONS).json() == []
    assert signed_in.get(TAGS).json() == []


def test_tag_report_totals_categories_and_transactions(tagged):
    body = tagged.get(TAG_REPORT, params={"tag": "TRIP"}).json()
    assert (body["tag"], body["currency"]) == ("trip", "EUR")
    assert (body["income"], body["expense"], body["net"]) == ("5.00", "30.00", "-25.00")
    assert [(item["type"], item["category"], item["amount"]) for item in body["categories"]] == [
        ("EXPENSE", "Groceries", "30.00"),
        ("INCOME", "Bank", "5.00"),
    ]
    assert sorted(item["amount"] for item in body["transactions"]) == ["10.00", "20.00", "5.00"]
    assert all("trip" in item["tags"] for item in body["transactions"])


def test_tag_report_date_range_and_unknown_tag(tagged):
    assert tagged.get(TAG_REPORT, params={"tag": "trip", "date_from": "2026-04-01", "date_to": "2026-04-30"}).json()["transactions"] == []
    empty = tagged.get(TAG_REPORT, params={"tag": "trip", "date_from": "2026-04-01"}).json()
    assert (empty["income"], empty["expense"], empty["net"]) == ("0.00", "0.00", "0.00")
    assert tagged.get(TAG_REPORT, params={"tag": "nope"}).status_code == 404
    assert tagged.get(TAG_REPORT, params={"tag": "bad;"}).status_code == 422
    assert tagged.get(TAG_REPORT).status_code == 422


def test_pdf_includes_tag_section_only_when_chosen(tagged):
    plain = tagged.get(PDF, params={"date_from": "2026-03-01", "date_to": "2026-03-31"})
    with_tag = tagged.get(PDF, params={"date_from": "2026-03-01", "date_to": "2026-03-31", "tag": "trip"})
    assert plain.status_code == with_tag.status_code == 200
    assert with_tag.content.startswith(b"%PDF")
    assert len(with_tag.content) > len(plain.content)
    assert tagged.get(PDF, params={"date_from": "2026-03-01", "date_to": "2026-03-31", "tag": "nope"}).status_code == 404
