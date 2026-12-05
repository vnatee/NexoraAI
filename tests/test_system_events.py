from __future__ import annotations

import logging
from datetime import datetime, timezone

import pytest

import app as backend_app
import mongo_table_connecters.system_events as system_events
from core.observability import ObservabilitySettings
from core.system_event_logging import MetadataErrorHandler


def test_system_event_insert_persists_metadata_without_message_content(monkeypatch):
    inserted = []
    monkeypatch.setattr(system_events.collection, "insert_one", inserted.append)
    monkeypatch.setattr(system_events, "system_event_retention_days", lambda: 30)
    created_at = datetime(2026, 12, 4, 8, 0, tzinfo=timezone.utc)

    system_events.insert_system_event(
        {
            "event_type": "application_error",
            "severity": "ERROR",
            "category": "model_provider",
            "service": "nexoraai",
            "logger": "app",
            "exception_type": "APIConnectionError",
            "message": "Bearer secret raw prompt",
            "created_at": created_at,
        }
    )

    assert len(inserted) == 1
    assert inserted[0]["exception_type"] == "APIConnectionError"
    assert inserted[0]["expires_at"] > created_at
    assert "message" not in inserted[0]
    assert "secret" not in str(inserted[0]).lower()


def test_metadata_error_handler_queues_only_safe_fields(monkeypatch):
    queued = []
    monkeypatch.setattr(
        "core.system_event_logging._event_queue.put_nowait", queued.append
    )
    settings = ObservabilitySettings(
        provider="none",
        service_name="nexoraai",
        environment="test",
        service_version="2.3.0",
        json_logs=False,
    )
    handler = MetadataErrorHandler(settings)
    try:
        raise ConnectionError("credential and raw prompt")
    except ConnectionError:
        record = logging.LogRecord(
            name="app",
            level=logging.ERROR,
            pathname=__file__,
            lineno=1,
            msg="request failed: %s",
            args=("credential and raw prompt",),
            exc_info=__import__("sys").exc_info(),
        )
    handler.emit(record)

    assert queued[0]["exception_type"] == "ConnectionError"
    assert queued[0]["category"] == "connection"
    assert "message" not in queued[0]
    assert "credential" not in str(queued[0])


def test_metadata_error_handler_classifies_expected_authentication_failures(monkeypatch):
    queued = []
    monkeypatch.setattr(
        "core.system_event_logging._event_queue.put_nowait", queued.append
    )
    settings = ObservabilitySettings(
        provider="none",
        service_name="nexoraai",
        environment="test",
        service_version="2.3.0",
        json_logs=False,
    )
    handler = MetadataErrorHandler(settings)

    class AuthError(Exception):
        pass

    try:
        raise AuthError("Authorization header is expected")
    except AuthError:
        record = logging.LogRecord(
            name="root",
            level=logging.ERROR,
            pathname=__file__,
            lineno=1,
            msg="Authentication failed",
            args=(),
            exc_info=__import__("sys").exc_info(),
        )
    handler.emit(record)

    assert queued[0]["category"] == "authentication"


def test_health_snapshot_records_only_changes_and_initial_failures(monkeypatch):
    stored = {}
    inserted = []

    class Settings:
        def find_one(self, _query):
            return stored

        def update_one(self, _query, update, **_kwargs):
            stored.update(update.get("$set") or {})

    monkeypatch.setattr(system_events, "settings_collection", Settings())
    monkeypatch.setattr(system_events, "insert_system_event", inserted.append)
    snapshot = {
        "services": [
            {"id": "mongodb", "status": "healthy"},
            {"id": "qdrant", "status": "unavailable"},
        ]
    }

    system_events.record_health_snapshot(snapshot)
    system_events.record_health_snapshot(snapshot)

    assert len(inserted) == 1
    assert inserted[0]["service"] == "qdrant"
    assert inserted[0]["severity"] == "ERROR"


@pytest.mark.asyncio
async def test_system_events_routes_require_admin_and_forward_filters(client, monkeypatch):
    authorization_calls = []
    observed = []
    monkeypatch.setattr(
        backend_app,
        "_require_system_admin",
        lambda claims: authorization_calls.append(claims),
    )
    monkeypatch.setattr(
        backend_app,
        "list_system_events",
        lambda **filters: observed.append(filters) or [{"_id": "event-1"}],
    )
    monkeypatch.setattr(backend_app, "system_event_retention_days", lambda: 30)

    response = await client.get(
        "/admin/system-events?severity=ERROR&event_type=application_error&hours=168&limit=25"
    )

    assert response.status_code == 200
    assert (await response.get_json())["events"] == [{"_id": "event-1"}]
    assert observed == [
        {
            "severity": "ERROR",
            "event_type": "application_error",
            "service": None,
            "hours": 168,
            "limit": 25,
        }
    ]
    assert len(authorization_calls) == 1


@pytest.mark.asyncio
async def test_system_event_retention_route_updates_policy(client, monkeypatch):
    monkeypatch.setattr(backend_app, "_require_system_admin", lambda _claims: None)
    saved = []
    monkeypatch.setattr(
        backend_app,
        "save_system_event_retention_days",
        lambda value: saved.append(value) or 60,
    )

    response = await client.put(
        "/admin/system-event-retention", json={"retention_days": 60}
    )

    assert response.status_code == 200
    assert await response.get_json() == {"retention_days": 60}
    assert saved == [60]
