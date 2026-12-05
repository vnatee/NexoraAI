from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

import app as backend_app
import core.operational_alert_service as service
import mongo_table_connecters.operational_alerts as operational_alerts
from mongo_table_connecters.operational_alerts import (
    default_operational_alert_policy,
    normalize_operational_alert_policy,
)


def _policy(**overrides):
    policy = {
        **default_operational_alert_policy(),
        "enabled": True,
        "mail_connection_id": "mail-system",
        "recipient_user_ids": ["admin-1"],
    }
    policy.update(overrides)
    return policy


def _healthy_snapshot():
    return {
        "services": [{"id": "mongodb", "name": "MongoDB", "status": "healthy"}],
        "resources": {"status": "healthy"},
        "jobs": {
            "ingestion": {"failed": 0, "worker_status": "running"},
            "attachments": {"failed": 0, "worker_status": "running"},
        },
    }


def test_policy_normalization_is_bounded_and_disabled_by_default():
    default = default_operational_alert_policy()
    assert default["enabled"] is False

    policy = normalize_operational_alert_policy(
        {
            **_policy(),
            "window_minutes": 15,
            "cooldown_minutes": 180,
            "application_error_threshold": 7,
        },
        actor_id="admin-1",
    )

    assert policy["window_minutes"] == 15
    assert policy["cooldown_minutes"] == 180
    assert policy["application_error_threshold"] == 7
    with pytest.raises(ValueError, match="window_minutes"):
        normalize_operational_alert_policy(
            {**_policy(), "window_minutes": 10}, actor_id="admin-1"
        )


def test_application_error_threshold_excludes_expected_request_failures(monkeypatch):
    captured = []

    class Events:
        def count_documents(self, query):
            captured.append(query)
            return 3

    monkeypatch.setattr(
        operational_alerts, "db", {"system_operation_events": Events()}
    )
    since = datetime(2026, 12, 4, 9, tzinfo=timezone.utc)

    assert operational_alerts.count_recent_application_errors(since=since) == 3
    assert captured[0]["category"]["$nin"] == [
        "authentication",
        "authorization",
        "validation",
    ]


def test_candidates_cover_services_resources_jobs_and_error_threshold(monkeypatch):
    monkeypatch.setattr(service, "count_recent_application_errors", lambda **_kwargs: 8)
    snapshot = {
        "services": [
            {"id": "mongodb", "name": "MongoDB", "status": "unavailable"}
        ],
        "resources": {
            "status": "warning",
            "cpu": {"usage_percent": 83},
            "memory": {"usage_percent": 91},
        },
        "jobs": {
            "ingestion": {"failed": 2, "worker_status": "running"},
        },
    }

    candidates = service.operational_alert_candidates(
        _policy(application_error_threshold=5),
        snapshot,
        now=datetime(2026, 12, 4, 10, tzinfo=timezone.utc),
    )

    assert {item["category"] for item in candidates} == {
        "service_health",
        "resource_pressure",
        "background_jobs",
        "application_errors",
    }
    assert all("alert_key" in item for item in candidates)
    assert "prompt" not in str(candidates).lower()


@pytest.mark.asyncio
async def test_alert_delivery_is_cooled_down_and_recovery_is_sent(monkeypatch):
    now = datetime(2026, 12, 4, 10, tzinfo=timezone.utc)
    states = {}
    deliveries = []
    sent = []

    monkeypatch.setattr(service, "count_recent_application_errors", lambda **_kwargs: 0)
    monkeypatch.setattr(service, "get_operational_alert_state", lambda key: states.get(key))
    monkeypatch.setattr(
        service,
        "list_active_operational_alert_states",
        lambda: [dict(value) for value in states.values() if value.get("active")],
    )

    def save_state(key, **values):
        if values.get("notified_at") is not None:
            values["last_notified_at"] = values["notified_at"]
        states[key] = {"_id": key, **states.get(key, {}), **values}

    def claim(**values):
        deliveries.append(values)
        return f"delivery-{len(deliveries)}"

    async def send(_policy, alerts, *, notification_kind, now):
        sent.append((notification_kind, alerts, now))
        return 1

    monkeypatch.setattr(service, "save_operational_alert_state", save_state)
    monkeypatch.setattr(service, "claim_operational_alert_delivery", claim)
    monkeypatch.setattr(service, "finish_operational_alert_delivery", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(service, "_send_operational_email", send)
    warning = _healthy_snapshot()
    warning["services"][0]["status"] = "unavailable"

    assert await service.evaluate_operational_alerts(_policy(), warning, now=now) == 1
    assert await service.evaluate_operational_alerts(
        _policy(), warning, now=now + timedelta(minutes=5)
    ) == 0
    assert await service.evaluate_operational_alerts(
        _policy(), _healthy_snapshot(), now=now + timedelta(minutes=6)
    ) == 1

    assert [item[0] for item in sent] == ["active", "recovery"]
    assert len(deliveries) == 2


@pytest.mark.asyncio
async def test_operational_alert_routes_require_system_admin(client, monkeypatch):
    authorization = []
    saved = []
    monkeypatch.setattr(
        backend_app,
        "_require_system_admin",
        lambda _claims: authorization.append(True) or {"_id": "admin-1"},
    )
    monkeypatch.setattr(
        backend_app, "get_operational_alert_policy", lambda: _policy()
    )
    monkeypatch.setattr(
        backend_app,
        "normalize_operational_alert_policy",
        lambda payload, **_kwargs: payload,
    )
    monkeypatch.setattr(
        backend_app, "validate_operational_alert_policy", lambda policy: None
    )
    monkeypatch.setattr(
        backend_app,
        "save_operational_alert_policy",
        lambda policy: saved.append(policy) or policy,
    )

    response = await client.put("/admin/operational-alerts", json=_policy())

    assert response.status_code == 200
    assert authorization == [True]
    assert saved[0]["recipient_user_ids"] == ["admin-1"]


def test_alert_email_contains_metadata_notice_without_raw_content():
    body = service._email_body(
        [
            {
                "severity": "warning",
                "label": "Application error threshold reached",
                "value": "5 errors in 5 minutes",
            }
        ],
        notification_kind="active",
        checked_at=datetime(2026, 12, 4, 10, tzinfo=timezone.utc),
    )

    assert "metadata only" in body
    assert "raw logs" in body
    assert "prompt text" not in body
