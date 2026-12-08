from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from core.run_workspace import RunWorkspaceError, canonical_json, validate_transition
from mongo_table_connecters import run_workspace


NOW = datetime(2026, 12, 8, 3, 0, tzinfo=timezone.utc)


class _Result:
    def __init__(self, modified_count: int = 0):
        self.modified_count = modified_count


class _Collection:
    def __init__(self):
        self.documents: dict[str, dict] = {}
        self.indexes: list[tuple] = []

    def create_index(self, *args, **kwargs):
        self.indexes.append((args, kwargs))
        return None

    @classmethod
    def _matches(cls, document, query):
        for key, expected in query.items():
            actual = document.get(key)
            if isinstance(expected, dict):
                for operator, value in expected.items():
                    if operator == "$in" and actual not in value:
                        return False
                    if operator == "$type" and value == "string" and not isinstance(actual, str):
                        return False
            elif actual != expected:
                return False
        return True

    def insert_one(self, document):
        self.documents[document["_id"]] = deepcopy(document)
        return _Result()

    def find_one(self, query):
        for document in self.documents.values():
            if self._matches(document, query):
                return deepcopy(document)
        return None

    def find_one_and_update(self, query, update, *, return_document=None):
        for document in self.documents.values():
            if self._matches(document, query):
                document.update(deepcopy(update.get("$set") or {}))
                return deepcopy(document)
        return None

    def update_one(self, query, update):
        for document in self.documents.values():
            if self._matches(document, query):
                document.update(deepcopy(update.get("$set") or {}))
                return _Result(1)
        return _Result()

    def update_many(self, query, update):
        count = 0
        for document in self.documents.values():
            if self._matches(document, query):
                document.update(deepcopy(update.get("$set") or {}))
                count += 1
        return _Result(count)


@pytest.fixture
def workspace(monkeypatch):
    collections = {
        "runs": _Collection(),
        "data_items": _Collection(),
        "artifacts": _Collection(),
    }
    for name, collection in collections.items():
        monkeypatch.setattr(run_workspace, name, collection)
    return collections


def _create_run(**overrides):
    values = {
        "team_id": "team-1",
        "owner_id": "owner-1",
        "workflow_type_name": "market_morning_snapshot",
        "as_of": NOW,
        "authorized_user_ids": ["reviewer-1"],
        "authorized_agent_ids": ["agent-1"],
        "metadata": {"template": "morning-snapshot-v1"},
        "retention_days_value": 30,
        "idempotency_key": "2026-12-08",
        "at": NOW,
    }
    values.update(overrides)
    return run_workspace.create_workspace_run(**values)


def test_lifecycle_rejects_skipped_and_terminal_transitions():
    assert validate_transition("created", "collecting") == ("created", "collecting")
    assert validate_transition("rejected", "processing") == ("rejected", "processing")

    with pytest.raises(RunWorkspaceError, match="cannot transition") as skipped:
        validate_transition("created", "approved")
    assert skipped.value.status_code == 409

    with pytest.raises(RunWorkspaceError, match="cannot transition"):
        validate_transition("archived", "processing")


def test_structured_data_is_bounded_and_json_only():
    assert canonical_json({"value": "7222.54", "symbol": "SPX"}) == (
        '{"symbol":"SPX","value":"7222.54"}'
    )

    with pytest.raises(RunWorkspaceError, match="NaN"):
        canonical_json({"value": float("nan")})
    with pytest.raises(RunWorkspaceError, match="JSON-compatible"):
        canonical_json({"observed_at": NOW})
    with pytest.raises(RunWorkspaceError, match="must not exceed"):
        canonical_json({"text": "x" * 100}, max_bytes=20)


def test_run_creation_is_idempotent_and_actor_scoped(workspace):
    first, created = _create_run()
    replay, replay_created = _create_run()

    assert created is True
    assert replay_created is False
    assert replay["_id"] == first["_id"]
    assert first["expires_at"] == NOW + timedelta(days=30)
    assert first["authorized_user_ids"] == ["owner-1", "reviewer-1"]

    assert run_workspace.get_workspace_run(
        first["_id"], team_id="team-1", actor_id="reviewer-1"
    )["_id"] == first["_id"]
    assert run_workspace.get_workspace_run(
        first["_id"], team_id="team-1", agent_id="agent-1"
    )["_id"] == first["_id"]

    with pytest.raises(RunWorkspaceError, match="denied") as denied:
        run_workspace.get_workspace_run(
            first["_id"], team_id="team-1", actor_id="other-user"
        )
    assert denied.value.status_code == 403

    with pytest.raises(RunWorkspaceError, match="different") as conflict:
        _create_run(metadata={"template": "changed"})
    assert conflict.value.status_code == 409


def test_transition_is_atomic_and_records_safe_metadata(workspace):
    run, _created = _create_run()

    collecting = run_workspace.transition_workspace_run(
        run["_id"],
        team_id="team-1",
        actor_id="owner-1",
        target_status="collecting",
        reason_code="scheduled_start",
        at=NOW + timedelta(minutes=1),
    )

    assert collecting["status"] == "collecting"
    assert collecting["last_transition"] == {
        "from": "created",
        "to": "collecting",
        "actor_id": "owner-1",
        "reason_code": "scheduled_start",
        "at": NOW + timedelta(minutes=1),
    }
    with pytest.raises(RunWorkspaceError, match="cannot transition"):
        run_workspace.transition_workspace_run(
            run["_id"],
            team_id="team-1",
            actor_id="owner-1",
            target_status="approved",
        )


def test_structured_items_are_immutable_and_lineage_aware(workspace):
    run, _created = _create_run()
    item = run_workspace.add_run_data_item(
        run["_id"],
        team_id="team-1",
        agent_id="agent-1",
        item_type="market_observation",
        schema_id_value="market.observation",
        schema_version_value=1,
        payload={"symbol": "SPX", "close": "7222.54"},
        source={"provider": "licensed-feed", "as_of": NOW.isoformat()},
        lineage_item_ids=["raw-item-1", "raw-item-1"],
        at=NOW,
    )

    summary = run_workspace.serialize_run_data_item(item)
    detail = run_workspace.serialize_run_data_item(item, include_payload=True)
    assert "payload" not in summary
    assert detail["payload"] == {"symbol": "SPX", "close": "7222.54"}
    assert len(item["checksum"]) == 64
    assert item["lineage_item_ids"] == ["raw-item-1"]
    assert item["created_by"] == "agent-1"

    validated = run_workspace.set_run_data_item_validation(
        item["_id"],
        run_id=run["_id"],
        team_id="team-1",
        agent_id="agent-1",
        target_status="validated",
        validation_code="schema_and_business_rules_passed",
        at=NOW + timedelta(seconds=1),
    )
    assert validated["status"] == "validated"
    assert validated["payload"] == item["payload"]
    assert validated["validated_by"] == "agent-1"

    with pytest.raises(RunWorkspaceError, match="already validated"):
        run_workspace.set_run_data_item_validation(
            item["_id"],
            run_id=run["_id"],
            team_id="team-1",
            agent_id="agent-1",
            target_status="rejected",
        )


def test_only_approved_runs_can_retain_data_and_artifacts(workspace):
    run, _created = _create_run()
    run_workspace.add_run_data_item(
        run["_id"],
        team_id="team-1",
        actor_id="owner-1",
        item_type="analysis_draft",
        schema_id_value="report.analysis",
        schema_version_value=1,
        payload={"summary": "Grounded draft"},
    )
    run_workspace.register_run_artifact(
        run["_id"],
        team_id="team-1",
        actor_id="owner-1",
        artifact_type="source_document",
        direction="input",
        storage_backend="minio",
        object_key=f"run-workspace/{run['_id']}/source.pdf",
        filename="source.pdf",
        content_type="application/pdf",
        size=100,
        sha256="a" * 64,
    )

    with pytest.raises(RunWorkspaceError, match="approved"):
        run_workspace.retain_workspace_resources(
            run["_id"], team_id="team-1", actor_id="owner-1"
        )

    workspace["runs"].documents[run["_id"]]["status"] = "approved"
    retained = run_workspace.retain_workspace_resources(
        run["_id"], team_id="team-1", actor_id="owner-1", at=NOW
    )

    assert retained == {"data_items": 1, "artifacts": 1}
    assert workspace["runs"].documents[run["_id"]]["expires_at"] is None
    assert next(iter(workspace["data_items"].documents.values()))[
        "retention_class"
    ] == "retained"
    assert next(iter(workspace["artifacts"].documents.values()))[
        "expires_at"
    ] is None


def test_indexes_cover_acl_lifecycle_idempotency_and_ttl(workspace):
    run_workspace.ensure_run_workspace_indexes()

    assert len(workspace["runs"].indexes) == 4
    assert len(workspace["data_items"].indexes) == 3
    assert len(workspace["artifacts"].indexes) == 2
    assert any(
        kwargs.get("expireAfterSeconds") == 0
        for _args, kwargs in workspace["runs"].indexes
    )
