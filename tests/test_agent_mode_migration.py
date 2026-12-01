from __future__ import annotations

import copy
from types import SimpleNamespace

import pytest

import mongo_table_connecters.agent_mode_migration as migration
from core.agent_modes import (
    configured_agent_mode,
    effective_agent_mode,
    validate_agent_mode,
    validate_agent_mode_policy,
)


def _read(document: dict, dotted: str):
    current = document
    for part in dotted.split("."):
        if not isinstance(current, dict) or part not in current:
            return False, None
        current = current[part]
    return True, current


def _write(document: dict, dotted: str, value) -> None:
    current = document
    parts = dotted.split(".")
    for part in parts[:-1]:
        current = current.setdefault(part, {})
    current[parts[-1]] = copy.deepcopy(value)


def _unset(document: dict, dotted: str) -> None:
    current = document
    parts = dotted.split(".")
    for part in parts[:-1]:
        current = current.get(part)
        if not isinstance(current, dict):
            return
    current.pop(parts[-1], None)


def _matches(document: dict, query: dict) -> bool:
    for field, expected in query.items():
        present, value = _read(document, field)
        if not isinstance(expected, dict):
            if not present or value != expected:
                return False
            continue
        if "$exists" in expected and present is not bool(expected["$exists"]):
            return False
        if "$nin" in expected and present and value in expected["$nin"]:
            return False
    return True


class FakeCollection:
    def __init__(self, documents=()):
        self.documents = [copy.deepcopy(document) for document in documents]

    def find_one(self, query, _projection=None):
        return next((copy.deepcopy(item) for item in self.documents if _matches(item, query)), None)

    def update_many(self, query, update):
        modified = 0
        for document in self.documents:
            if not _matches(document, query):
                continue
            before = copy.deepcopy(document)
            for field, value in (update.get("$set") or {}).items():
                _write(document, field, value)
            for field in update.get("$unset") or {}:
                _unset(document, field)
            modified += int(document != before)
        return SimpleNamespace(modified_count=modified)

    def update_one(self, query, update, *, upsert=False):
        document = next((item for item in self.documents if _matches(item, query)), None)
        if document is None:
            if not upsert:
                return SimpleNamespace(modified_count=0)
            document = copy.deepcopy(query)
            self.documents.append(document)
        before = copy.deepcopy(document)
        for field, value in (update.get("$set") or {}).items():
            _write(document, field, value)
        return SimpleNamespace(modified_count=int(document != before))


class FakeDatabase(dict):
    def __getitem__(self, name):
        if name not in self:
            self[name] = FakeCollection()
        return super().__getitem__(name)


def test_agent_mode_values_are_strict_and_default_to_knowledge():
    assert validate_agent_mode(None) == "knowledge"
    assert configured_agent_mode({"agent_mode": "agentic"}) == "agentic"
    assert validate_agent_mode_policy("per_agent") == "per_agent"
    assert effective_agent_mode({"agent_mode": "knowledge"}, "agentic") == "agentic"
    with pytest.raises(ValueError, match="knowledge.*agentic"):
        validate_agent_mode("legacy")
    with pytest.raises(ValueError, match="AGENT_MODE_POLICY"):
        validate_agent_mode_policy("langgraph")


def test_agent_mode_migration_rewrites_all_persisted_product_contracts(monkeypatch):
    database = FakeDatabase(
        agents=FakeCollection(
            [
                {"_id": "knowledge", "config": {"runtime": "legacy"}},
                {"_id": "agentic", "config": {"runtime": "langgraph"}},
                {"_id": "missing", "config": {}},
            ]
        ),
        agent_catalog_versions=FakeCollection(
            [
                {
                    "_id": "catalog",
                    "snapshot": {"config": {"runtime": "langgraph"}},
                    "requirements": {"runtime": "langgraph"},
                }
            ]
        ),
        users_usage=FakeCollection(
            [{"_id": "usage", "metadata": {"runtime": "langgraph"}}]
        ),
    )
    monkeypatch.setattr(migration, "get_database", lambda: database)

    counts = migration.migrate_agent_mode_contract()

    assert counts["agents_legacy"] == 1
    assert counts["agents_langgraph"] == 1
    assert database["agents"].documents == [
        {"_id": "knowledge", "config": {"agent_mode": "knowledge"}},
        {"_id": "agentic", "config": {"agent_mode": "agentic"}},
        {"_id": "missing", "config": {"agent_mode": "knowledge"}},
    ]
    catalog = database["agent_catalog_versions"].documents[0]
    assert catalog["snapshot"]["config"] == {"agent_mode": "agentic"}
    assert catalog["requirements"] == {"agent_mode": "agentic"}
    assert database["users_usage"].documents[0]["metadata"] == {"agent_mode": "agentic"}
    assert database["application_settings"].documents[0]["_id"] == migration.MIGRATION_ID

    assert migration.migrate_agent_mode_contract() == {
        key: 0 for key in counts
    }


def test_agent_mode_migration_rejects_unknown_values_before_writing(monkeypatch):
    database = FakeDatabase(
        agents=FakeCollection([{"_id": "bad", "config": {"runtime": "custom"}}])
    )
    monkeypatch.setattr(migration, "get_database", lambda: database)

    with pytest.raises(RuntimeError, match="unsupported value.*bad"):
        migration.migrate_agent_mode_contract()

    assert database["agents"].documents[0]["config"] == {"runtime": "custom"}
