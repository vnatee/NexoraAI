from datetime import datetime, timedelta, timezone

import pytest
from pymongo.errors import DuplicateKeyError

from mongo_table_connecters import license_seats


class Result:
    def __init__(self, *, deleted=0, matched=0):
        self.deleted_count = deleted
        self.matched_count = matched


class Cursor(list):
    def sort(self, fields):
        values = list(self)
        for field, direction in reversed(fields):
            values.sort(key=lambda item: item.get(field) or datetime.min.replace(tzinfo=timezone.utc), reverse=direction < 0)
        return Cursor(values)


class Collection:
    def __init__(self, documents=(), *, unique_user=False):
        self.documents = {str(item["_id"]): dict(item) for item in documents}
        self.unique_user = unique_user

    def create_index(self, *_args, **_kwargs):
        return None

    def find_one(self, query, *args, sort=None, **_kwargs):
        values = list(self.find(query))
        if sort:
            values = list(Cursor(values).sort(sort))
        return dict(values[0]) if values else None

    def find(self, query):
        return Cursor([dict(item) for item in self.documents.values() if matches(item, query)])

    def count_documents(self, query):
        return len(self.find(query))

    def insert_one(self, document):
        key = str(document.get("_id") or f"auto-{len(self.documents) + 1}")
        document = {"_id": key, **document}
        if key in self.documents or (self.unique_user and any(item.get("user_id") == document.get("user_id") for item in self.documents.values() if document.get("user_id"))):
            raise DuplicateKeyError("duplicate")
        self.documents[key] = dict(document)

    def update_one(self, query, update, upsert=False):
        item = next((value for value in self.documents.values() if matches(value, query)), None)
        if item is None and upsert:
            item = {"_id": query["_id"]}
            item.update(update.get("$setOnInsert", {}))
            self.documents[str(item["_id"])] = item
        if item is not None:
            item.update(update.get("$set", {}))
        return Result(matched=1 if item is not None else 0)

    def update_many(self, query, update):
        for item in self.documents.values():
            if matches(item, query):
                item.update(update.get("$set", {}))

    def delete_one(self, query):
        key = next((key for key, value in self.documents.items() if matches(value, query)), None)
        if key is None:
            return Result()
        del self.documents[key]
        return Result(deleted=1)


def matches(item, query):
    for key, expected in query.items():
        actual = item.get(key)
        if isinstance(expected, dict):
            if "$ne" in expected and actual == expected["$ne"]:
                return False
            if "$gt" in expected and not (actual is not None and actual > expected["$gt"]):
                return False
        elif actual != expected:
            return False
    return True


@pytest.fixture
def stores(monkeypatch):
    now = datetime.now(timezone.utc)
    users = Collection([
        {"_id": "bootstrap", "active": True, "delete_at": None, "is_sys_admin": True, "create_at": now - timedelta(days=2)},
        {"_id": "admin-2", "active": True, "delete_at": None, "is_sys_admin": True, "create_at": now - timedelta(days=1)},
        {"_id": "user-1", "active": False, "delete_at": None, "is_sys_admin": False, "create_at": now},
        {"_id": "user-2", "active": False, "delete_at": None, "is_sys_admin": False, "create_at": now},
    ])
    settings, slots, audit = Collection(), Collection(unique_user=True), Collection()
    sessions = Collection([{"_id": "session-1", "user_id": "user-1", "revoked_at": None}])
    monkeypatch.setattr(license_seats, "users_collection", users)
    monkeypatch.setattr(license_seats, "settings_collection", settings)
    monkeypatch.setattr(license_seats, "slots_collection", slots)
    monkeypatch.setattr(license_seats, "audit_collection", audit)
    monkeypatch.setattr(license_seats, "sessions_collection", sessions)
    return users, settings, slots, sessions


def test_named_seats_are_bounded_and_bootstrap_admin_is_exempt(stores):
    _users, _settings, _slots, _sessions = stores
    assert license_seats.get_or_create_bootstrap_exempt_user_id() == "bootstrap"
    assert license_seats.assign_named_seat("user-1", 1, actor_id="bootstrap")["slot"] == 1
    assert license_seats.assign_named_seat("user-1", 1, actor_id="bootstrap")["slot"] == 1
    with pytest.raises(license_seats.NamedSeatError, match="No Named User seats"):
        license_seats.assign_named_seat("user-2", 1, actor_id="bootstrap")


def test_revocation_disables_user_and_revokes_sessions(stores):
    users, _settings, _slots, sessions = stores
    license_seats.assign_named_seat("user-1", 2, actor_id="bootstrap")
    assert license_seats.revoke_named_seat("user-1", actor_id="bootstrap") is True
    assert users.find_one({"_id": "user-1"})["active"] is False
    assert sessions.find_one({"_id": "session-1"})["revoked_at"] is not None


def test_bootstrap_exemption_transfer_swaps_the_existing_seat(stores):
    _users, _settings, slots, _sessions = stores
    license_seats.assign_named_seat("admin-2", 1, actor_id="bootstrap")
    result = license_seats.transfer_bootstrap_exemption("admin-2", actor_id="bootstrap")
    assert result == {"user_id": "admin-2", "previous_user_id": "bootstrap"}
    assert license_seats.is_bootstrap_exempt("admin-2") is True
    assert slots.find_one({"user_id": "bootstrap"})["slot"] == 1


def test_bootstrap_exemption_transfer_rejects_stale_concurrent_state(stores, monkeypatch):
    _users, settings, _slots, _sessions = stores
    license_seats.get_or_create_bootstrap_exempt_user_id()
    license_seats.assign_named_seat("admin-2", 1, actor_id="bootstrap")
    settings.update_one(
        {"_id": license_seats.BOOTSTRAP_SETTING_ID},
        {"$set": {"user_id": "another-admin"}},
    )
    monkeypatch.setattr(
        license_seats, "get_or_create_bootstrap_exempt_user_id", lambda: "bootstrap"
    )

    with pytest.raises(license_seats.NamedSeatError, match="changed concurrently"):
        license_seats.transfer_bootstrap_exemption("admin-2", actor_id="bootstrap")


def test_reconciliation_rejects_slots_outside_reduced_capacity(stores):
    users, _settings, slots, _sessions = stores
    users.update_one({"_id": "admin-2"}, {"$set": {"active": False}})
    users.update_one({"_id": "user-1"}, {"$set": {"active": True}})
    slots.insert_one({"_id": "named-user:2", "slot": 2, "user_id": "user-1"})

    with pytest.raises(license_seats.NamedSeatError, match="seat numbers exceed"):
        license_seats.reconcile_active_users(1, actor_id="bootstrap")
