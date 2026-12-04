from datetime import datetime, timedelta, timezone

import pytest

import app as backend_app
import mongo_table_connecters.agent_audit as agent_audit
from approaches.approach import DataPoints, ExtraInfo
from mongo_table_connecters.agent_audit import (
    agent_audit_retention_days,
    summarize_agent_audit_runs,
)
from core.run_diagnostics import classify_run_error


def _event(
    event_id: str,
    run_id: str,
    event_type: str,
    created_at: datetime,
    *,
    status: str = "ok",
    parent_run_id: str | None = None,
    details: dict | None = None,
):
    return {
        "_id": event_id,
        "run_id": run_id,
        "parent_run_id": parent_run_id,
        "agent_id": "agent-1",
        "team_id": "team-1",
        "actor_id": "user-1",
        "execution_context": "chat",
        "event_type": event_type,
        "status": status,
        "details": details or {},
        "created_at": created_at,
    }


def test_agent_run_summary_groups_timeline_and_preserves_terminal_status():
    started = datetime(2026, 12, 4, 8, 0, tzinfo=timezone.utc)
    events = [
        _event("1", "parent", "chat_run_started", started),
        _event("2", "parent", "agent_run_started", started + timedelta(seconds=1)),
        _event(
            "3",
            "parent",
            "model_iteration",
            started + timedelta(seconds=2),
            details={"duration_ms": 250, "usage": {"total_tokens": 120}},
        ),
        _event(
            "4",
            "parent",
            "tool_execution",
            started + timedelta(seconds=3),
            status="error",
            details={"error_type": "TimeoutError", "duration_ms": 500},
        ),
        _event(
            "5",
            "parent",
            "chat_run_completed",
            started + timedelta(seconds=4),
        ),
        _event(
            "6",
            "child",
            "agent_run_started",
            started + timedelta(seconds=2),
            parent_run_id="parent",
        ),
        _event(
            "7",
            "child",
            "agent_run_cancelled",
            started + timedelta(seconds=3),
            status="cancelled",
            parent_run_id="parent",
            details={"duration_ms": 1000},
        ),
    ]

    runs = summarize_agent_audit_runs(events)
    parent = next(item for item in runs if item["run_id"] == "parent")
    child = next(item for item in runs if item["run_id"] == "child")

    assert parent["status"] == "completed"
    assert parent["model_iterations"] == 1
    assert parent["tool_calls"] == 1
    assert parent["failed_tool_calls"] == 1
    assert parent["child_run_count"] == 1
    assert parent["duration_ms"] == 4000
    assert child["status"] == "cancelled"
    assert child["parent_run_id"] == "parent"
    assert child["duration_ms"] == 1000


def test_agent_run_summary_marks_stale_start_without_terminal_event_incomplete():
    started = datetime(2026, 12, 4, 8, 0, tzinfo=timezone.utc)
    runs = summarize_agent_audit_runs(
        [_event("1", "run-1", "chat_run_started", started)]
    )

    assert runs[0]["status"] == "incomplete"
    assert runs[0]["ended_at"] is None


@pytest.mark.asyncio
async def test_agent_runs_route_requires_system_admin_and_forwards_filters(client, monkeypatch):
    authorization_calls = []
    observed = []
    monkeypatch.setattr(
        backend_app,
        "_require_system_admin",
        lambda claims: authorization_calls.append(claims),
    )

    def list_runs(**filters):
        observed.append(filters)
        return [{"run_id": "run-1", "status": "completed"}]

    monkeypatch.setattr(backend_app, "list_agent_runs", list_runs)
    monkeypatch.setattr(backend_app, "agent_audit_retention_days", lambda: 90)
    response = await client.get(
        "/admin/agent-runs?agent_id=agent-1&actor_id=user-1&status=completed&hours=168&limit=50"
    )

    assert response.status_code == 200
    assert (await response.get_json())["runs"][0]["run_id"] == "run-1"
    assert len(authorization_calls) == 1
    assert observed == [
        {
            "run_id": None,
            "parent_run_id": None,
            "agent_id": "agent-1",
            "actor_id": "user-1",
            "team_id": None,
            "execution_context": None,
            "status": "completed",
            "hours": 168,
            "limit": 50,
        }
    ]


@pytest.mark.asyncio
async def test_agent_runs_route_rejects_invalid_window(client, monkeypatch):
    monkeypatch.setattr(backend_app, "_require_system_admin", lambda _claims: None)
    response = await client.get("/admin/agent-runs?hours=invalid")

    assert response.status_code == 400
    assert (await response.get_json())["error"] == "hours and limit must be integers"


def test_agent_run_summary_exposes_safe_configuration_and_error_category():
    started = datetime(2026, 12, 4, 8, 0, tzinfo=timezone.utc)
    runs = summarize_agent_audit_runs(
        [
            _event(
                "1",
                "run-1",
                "run_configuration",
                started,
                details={
                    "agent_mode": "agentic",
                    "route_type": "external_gateway",
                    "provider": "mulesoft",
                    "model": "claude",
                },
            ),
            _event(
                "2",
                "run-1",
                "knowledge_retrieval",
                started + timedelta(seconds=1),
                details={"result_count": 3},
            ),
            _event(
                "3",
                "run-1",
                "agent_run_failed",
                started + timedelta(seconds=2),
                status="error",
                details={
                    "error_type": "APIConnectionError",
                    "error_category": "provider_connection",
                },
            ),
        ]
    )

    assert runs[0]["status"] == "failed"
    assert runs[0]["knowledge_steps"] == 1
    assert runs[0]["route_type"] == "external_gateway"
    assert runs[0]["provider"] == "mulesoft"
    assert runs[0]["error_category"] == "provider_connection"


def test_agent_audit_retention_uses_managed_setting_and_safe_default(monkeypatch):
    stored = {}
    monkeypatch.setattr(
        agent_audit.settings_collection,
        "find_one",
        lambda _query: stored,
    )
    assert agent_audit_retention_days() == 90
    stored["retention_days"] = 180
    assert agent_audit_retention_days() == 180
    stored["retention_days"] = 2
    assert agent_audit_retention_days() == 90
    stored["retention_days"] = "invalid"
    assert agent_audit_retention_days() == 90


def test_run_error_classification_is_stable_and_does_not_include_messages():
    APIConnectionError = type("APIConnectionError", (Exception,), {})
    BadRequestError = type("BadRequestError", (Exception,), {})

    assert classify_run_error(APIConnectionError("secret endpoint")) == "provider_connection"
    assert classify_run_error(BadRequestError("raw provider payload")) == "provider_request"


def test_agent_audit_insert_sets_expiry_without_changing_created_time(monkeypatch):
    inserted = []
    monkeypatch.setattr(agent_audit.collection, "insert_one", inserted.append)
    monkeypatch.setattr(agent_audit, "agent_audit_retention_days", lambda: 30)
    created_at = datetime(2026, 12, 4, 8, 0, tzinfo=timezone.utc)
    event = {"_id": "event-1", "created_at": created_at}

    agent_audit.insert_agent_audit_event(event)

    assert inserted == [event]
    assert event["created_at"] == created_at
    assert event["expires_at"] == created_at + timedelta(days=30)


def test_save_agent_audit_retention_recalculates_existing_expiry(monkeypatch):
    settings_updates = []
    event_updates = []

    class Settings:
        def update_one(self, *args, **kwargs):
            settings_updates.append((args, kwargs))

    class Events:
        def update_many(self, *args, **kwargs):
            event_updates.append((args, kwargs))

    monkeypatch.setattr(agent_audit, "settings_collection", Settings())
    monkeypatch.setattr(agent_audit, "collection", Events())

    assert agent_audit.save_agent_audit_retention_days(60) == 60
    assert settings_updates[0][1]["upsert"] is True
    pipeline = event_updates[0][0][1]
    assert pipeline[0]["$set"]["expires_at"]["$dateAdd"]["amount"] == 60

    with pytest.raises(ValueError, match="30, 60, 90, 180, or 365"):
        agent_audit.save_agent_audit_retention_days(45)


@pytest.mark.asyncio
async def test_agent_audit_retention_route_updates_existing_policy(client, monkeypatch):
    authorization_calls = []
    saved = []
    monkeypatch.setattr(
        backend_app,
        "_require_system_admin",
        lambda claims: authorization_calls.append(claims),
    )
    monkeypatch.setattr(
        backend_app,
        "save_agent_audit_retention_days",
        lambda value: saved.append(value) or 180,
    )

    response = await client.put(
        "/admin/agent-audit-retention", json={"retention_days": 180}
    )

    assert response.status_code == 200
    assert await response.get_json() == {"retention_days": 180}
    assert saved == [180]
    assert len(authorization_calls) == 1


def test_knowledge_result_count_supports_typed_and_dictionary_contexts():
    assert backend_app._knowledge_result_count(
        {"context": ExtraInfo(data_points=DataPoints(text=["a", "b"]))}
    ) == 2
    assert backend_app._knowledge_result_count(
        {"context": {"data_points": {"text": ["a"]}}}
    ) == 1
