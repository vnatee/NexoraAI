from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from core.run_workspace import (
    RunWorkspaceError,
    canonical_json,
    validate_payload_against_schema,
    validate_schema_definition,
    validate_transition,
)
from mongo_table_connecters import run_data_schemas, run_workspace

NOW = datetime(2026, 12, 8, 3, 0, tzinfo=timezone.utc)


class _Result:
    def __init__(self, modified_count: int = 0):
        self.modified_count = modified_count


class _Cursor(list):
    def sort(self, key, direction):
        super().sort(key=lambda item: item.get(key), reverse=direction < 0)
        return self

    def limit(self, value):
        return _Cursor(self[:value])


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
            if key == "$or":
                if not any(cls._matches(document, branch) for branch in expected):
                    return False
                continue
            actual = document
            for part in key.split("."):
                actual = actual.get(part) if isinstance(actual, dict) else None
            if isinstance(expected, dict):
                for operator, value in expected.items():
                    if operator == "$in" and actual not in value:
                        return False
                    if operator == "$type" and value == "string" and not isinstance(actual, str):
                        return False
            elif isinstance(actual, list):
                if expected not in actual:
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

    def find(self, query):
        return _Cursor(
            deepcopy(document)
            for document in self.documents.values()
            if self._matches(document, query)
        )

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
        "schemas": _Collection(),
    }
    for name, collection in collections.items():
        if name == "schemas":
            monkeypatch.setattr(run_data_schemas, name, collection)
            continue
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


def test_run_listing_and_human_review_follow_acl_and_reviewer_assignment(workspace):
    run, _created = _create_run(
        reviewer_user_ids=["reviewer-1"],
    )
    other, _created = _create_run(
        owner_id="owner-2",
        authorized_user_ids=[],
        reviewer_user_ids=[],
        idempotency_key="other-run",
    )
    visible = run_workspace.list_workspace_runs(
        team_id="team-1",
        actor_id="reviewer-1",
    )
    assert [item["_id"] for item in visible] == [run["_id"]]
    assert other["_id"] not in {item["_id"] for item in visible}

    workspace["runs"].documents[run["_id"]]["status"] = "awaiting_review"
    with pytest.raises(RunWorkspaceError, match="assigned reviewer") as denied:
        run_workspace.review_workspace_run(
            run["_id"],
            team_id="team-1",
            actor_id="owner-1",
            action="approve",
            comment="",
            at=NOW,
        )
    assert denied.value.status_code == 403

    approved = run_workspace.review_workspace_run(
        run["_id"],
        team_id="team-1",
        actor_id="reviewer-1",
        action="approve",
        comment="Evidence checked",
        at=NOW,
    )
    assert approved["status"] == "approved"
    assert approved["review"] == {
        "action": "approve",
        "reviewer_id": "reviewer-1",
        "comment": "Evidence checked",
        "reviewed_at": NOW,
    }


def test_rejection_requires_reason(workspace):
    run, _created = _create_run()
    workspace["runs"].documents[run["_id"]]["status"] = "awaiting_review"
    with pytest.raises(RunWorkspaceError, match="rejection reason"):
        run_workspace.review_workspace_run(
            run["_id"],
            team_id="team-1",
            actor_id="owner-1",
            action="reject",
            comment="",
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
    run_data_schemas.ensure_run_data_schema_indexes()

    assert len(workspace["runs"].indexes) == 4
    assert len(workspace["data_items"].indexes) == 4
    assert any(
        options.get("name") == "run_data_item_workflow_task"
        and options.get("unique") is True
        for _keys, options in workspace["data_items"].indexes
    )
    assert len(workspace["artifacts"].indexes) == 3
    assert any(
        options.get("name") == "run_artifact_lineage"
        for _keys, options in workspace["artifacts"].indexes
    )
    assert len(workspace["schemas"].indexes) == 2
    assert any(
        kwargs.get("expireAfterSeconds") == 0
        for _args, kwargs in workspace["runs"].indexes
    )


def _observation_schema():
    return {
        "type": "object",
        "title": "Observation",
        "properties": {
            "symbol": {
                "type": "string",
                "minLength": 1,
                "maxLength": 20,
                "pattern": "^[A-Z0-9.-]+$",
            },
            "value": {"type": "number", "minimum": 0},
            "observed_at": {"type": "string", "format": "date-time"},
            "source_uri": {"type": "string", "format": "uri"},
        },
        "required": ["symbol", "value", "observed_at"],
        "additionalProperties": False,
    }


def test_bounded_schema_contract_rejects_unsafe_or_ambiguous_definitions():
    assert validate_schema_definition(_observation_schema())["type"] == "object"

    with pytest.raises(RunWorkspaceError, match="unsupported keyword"):
        validate_schema_definition({"type": "object", "$ref": "https://example/schema"})
    with pytest.raises(RunWorkspaceError, match="must match the schema type"):
        validate_schema_definition({"type": "integer", "enum": [True]})
    with pytest.raises(RunWorkspaceError, match="must be unique"):
        validate_schema_definition({"type": "string", "enum": ["a", "a"]})
    with pytest.raises(RunWorkspaceError, match="Schema format"):
        validate_schema_definition({"type": "string", "format": ["date-time"]})
    with pytest.raises(RunWorkspaceError, match="finite number"):
        validate_schema_definition({"type": "number", "maximum": 10**1000})


def test_payload_validation_checks_shape_ranges_and_timezone():
    definition = _observation_schema()
    validate_payload_against_schema(
        {
            "symbol": "SET50",
            "value": 842.31,
            "observed_at": "2026-12-08T10:00:00+07:00",
            "source_uri": "https://example.test/feed/SET50",
        },
        definition,
    )

    with pytest.raises(RunWorkspaceError, match="unknown property"):
        validate_payload_against_schema(
            {
                "symbol": "SET50",
                "value": 842.31,
                "observed_at": "2026-12-08T10:00:00+07:00",
                "unreviewed": True,
            },
            definition,
        )
    with pytest.raises(RunWorkspaceError, match="date-time"):
        validate_payload_against_schema(
            {
                "symbol": "SET50",
                "value": 842.31,
                "observed_at": "2026-12-08T10:00:00",
            },
            definition,
        )


def test_schema_registry_lifecycle_is_versioned_and_team_scoped(workspace):
    definition = _observation_schema()
    draft = run_data_schemas.create_run_data_schema(
        scope="team",
        team_id="team-1",
        schema_id_value="market.observation",
        version=1,
        definition=definition,
        actor_id="owner-1",
        at=NOW,
    )
    definition["title"] = "Changed outside the registry"
    assert draft["definition"]["title"] == "Observation"
    assert draft["status"] == "draft"

    with pytest.raises(RunWorkspaceError, match="No active schema"):
        run_data_schemas.get_active_run_data_schema(
            team_id="team-1",
            schema_id_value="market.observation",
            version=1,
        )

    active = run_data_schemas.activate_run_data_schema(
        scope="team",
        team_id="team-1",
        schema_id_value="market.observation",
        version=1,
        actor_id="owner-1",
        at=NOW + timedelta(seconds=1),
    )
    assert active["status"] == "active"
    assert run_data_schemas.get_active_run_data_schema(
        team_id="team-1",
        schema_id_value="market.observation",
        version=1,
    )["_id"] == draft["_id"]

    retired = run_data_schemas.retire_run_data_schema(
        scope="team",
        team_id="team-1",
        schema_id_value="market.observation",
        version=1,
        actor_id="owner-1",
        at=NOW + timedelta(seconds=2),
    )
    assert retired["status"] == "retired"
    with pytest.raises(RunWorkspaceError, match="Only a draft"):
        run_data_schemas.activate_run_data_schema(
            scope="team",
            team_id="team-1",
            schema_id_value="market.observation",
            version=1,
            actor_id="owner-1",
        )


def test_system_schema_requires_explicit_admin_boundary_and_falls_back(workspace):
    with pytest.raises(RunWorkspaceError, match="System Administrator") as denied:
        run_data_schemas.create_run_data_schema(
            scope="system",
            schema_id_value="common.observation",
            version=1,
            definition=_observation_schema(),
            actor_id="owner-1",
        )
    assert denied.value.status_code == 403

    run_data_schemas.create_run_data_schema(
        scope="system",
        schema_id_value="common.observation",
        version=1,
        definition=_observation_schema(),
        actor_id="system-admin",
        allow_system_scope=True,
        at=NOW,
    )
    run_data_schemas.activate_run_data_schema(
        scope="system",
        schema_id_value="common.observation",
        version=1,
        actor_id="system-admin",
        allow_system_scope=True,
        at=NOW,
    )

    resolved = run_data_schemas.get_active_run_data_schema(
        team_id="team-2",
        schema_id_value="common.observation",
        version=1,
    )
    assert resolved["scope"] == "system"
    assert resolved["team_id"] == ""


def test_builtin_system_schema_bootstrap_is_idempotent_and_immutable(workspace):
    definition = {
        "type": "object",
        "properties": {"summary": {"type": "string", "maxLength": 100}},
        "required": ["summary"],
        "additionalProperties": False,
    }
    first = run_data_schemas.ensure_system_run_data_schema(
        schema_id_value="insightsphere.test_builtin",
        version=1,
        definition=definition,
    )
    second = run_data_schemas.ensure_system_run_data_schema(
        schema_id_value="insightsphere.test_builtin",
        version=1,
        definition=definition,
    )

    assert first["status"] == "active"
    assert second["_id"] == first["_id"]
    assert len(workspace["schemas"].documents) == 1
    with pytest.raises(RunWorkspaceError, match="immutable definition"):
        run_data_schemas.ensure_system_run_data_schema(
            schema_id_value="insightsphere.test_builtin",
            version=1,
            definition={
                "type": "object",
                "properties": {"changed": {"type": "boolean"}},
                "required": ["changed"],
                "additionalProperties": False,
            },
        )


def test_active_schema_controls_staged_item_validation(workspace):
    run_data_schemas.create_run_data_schema(
        scope="team",
        team_id="team-1",
        schema_id_value="market.observation",
        version=1,
        definition=_observation_schema(),
        actor_id="owner-1",
        at=NOW,
    )
    run_data_schemas.activate_run_data_schema(
        scope="team",
        team_id="team-1",
        schema_id_value="market.observation",
        version=1,
        actor_id="owner-1",
        at=NOW,
    )
    run, _created = _create_run()
    valid_item = run_workspace.add_run_data_item(
        run["_id"],
        team_id="team-1",
        agent_id="agent-1",
        item_type="market_observation",
        schema_id_value="market.observation",
        schema_version_value=1,
        payload={
            "symbol": "SET50",
            "value": 842.31,
            "observed_at": "2026-12-08T10:00:00+07:00",
        },
        at=NOW,
    )
    validated = run_data_schemas.validate_run_data_item(
        valid_item["_id"],
        run_id=run["_id"],
        team_id="team-1",
        agent_id="agent-1",
        at=NOW,
    )
    assert validated["status"] == "validated"
    assert validated["validation_code"] == "schema_validation_passed"

    invalid_item = run_workspace.add_run_data_item(
        run["_id"],
        team_id="team-1",
        agent_id="agent-1",
        item_type="market_observation",
        schema_id_value="market.observation",
        schema_version_value=1,
        payload={
            "symbol": "set 50",
            "value": -1,
            "observed_at": "2026-12-08T10:00:00+07:00",
        },
        at=NOW,
    )
    with pytest.raises(RunWorkspaceError, match="pattern mismatch"):
        run_data_schemas.validate_run_data_item(
            invalid_item["_id"],
            run_id=run["_id"],
            team_id="team-1",
            agent_id="agent-1",
            at=NOW,
        )
    rejected = workspace["data_items"].documents[invalid_item["_id"]]
    assert rejected["status"] == "rejected"
    assert rejected["validation_code"] == "schema_validation_failed"

    with pytest.raises(RunWorkspaceError, match="denied"):
        run_data_schemas.validate_run_data_item(
            invalid_item["_id"],
            run_id=run["_id"],
            team_id="team-1",
            actor_id="other-user",
        )
