from __future__ import annotations

import asyncio

import pytest

import app as backend_app
from core import system_health


def _matches(document, query):
    for key, expected in query.items():
        actual = document.get(key)
        if isinstance(expected, dict) and "$in" in expected:
            if actual not in expected["$in"]:
                return False
        elif actual != expected:
            return False
    return True


class _Collection:
    def __init__(self, documents=None):
        self.documents = list(documents or [])

    def count_documents(self, query):
        return sum(1 for document in self.documents if _matches(document, query))


class _Database:
    def __init__(self):
        self.collections = {
            "mcp_servers": _Collection(
                [
                    {"delete_at": None, "enabled": True, "provisioning_status": "ready"},
                    {"delete_at": None, "enabled": True, "provisioning_status": "failed"},
                ]
            ),
            "external_apis": _Collection([{"delete_at": None, "enabled": False}]),
            "ingestion_jobs": _Collection(
                [{"status": "uploaded"}, {"status": "embedding"}, {"status": "failed"}]
            ),
            "chat_attachment_metadata": _Collection(
                [{"status": "stored", "delete_at": None}, {"status": "failed", "delete_at": None}]
            ),
            "agent_invocation_jobs": _Collection(
                [{"status": "queued"}, {"status": "running"}, {"status": "failed"}]
            ),
        }

    def command(self, name):
        assert name == "ping"
        return {"ok": 1}

    def __getitem__(self, name):
        return self.collections.setdefault(name, _Collection())


class _Task:
    def __init__(self, done=False):
        self._done = done

    def done(self):
        return self._done


@pytest.mark.asyncio
async def test_health_snapshot_contains_safe_service_integration_and_job_counts(monkeypatch):
    async def successful_probe(*_args, **_kwargs):
        return 12

    monkeypatch.setattr(system_health, "_http_probe", successful_probe)
    monkeypatch.setattr(
        system_health,
        "_resource_snapshot",
        lambda: {"scope": "runtime_environment", "scope_label": "Runtime", "status": "healthy"},
    )
    snapshot = await system_health.build_system_health_snapshot(
        _Database(),
        {
            "llm_profiles": {"default": object()},
            "ingestion_recovery_task": _Task(),
            "chat_attachment_recovery_task": _Task(),
            "chat_attachment_cleanup_task": _Task(),
            "agent_invocation_job_recovery_task": _Task(),
        },
        {
            "KNOWLEDGE_STORAGE_PROVIDER": "minio",
            "MINIO_ENDPOINT": "minio:9000",
            "KNOWLEDGE_SEARCH_PROVIDER": "qdrant",
            "QDRANT_URL": "http://qdrant:6333",
            "INTEGRATION_CONTROLLER_URL": "http://integration-controller:8080",
            "NEXORA_TLS_GATEWAY_HEALTH_URL": "http://tls-gateway:8081",
            "GPUSTACK_CONTROL_PLANE_URL": "http://gpustack:80",
            "WEB_SEARCH_PROVIDER": "brave",
            "WEB_SEARCH_API_KEY": "web-secret",
            "USE_USER_UPLOAD": "true",
            "CHAT_ATTACHMENT_STORE": "local",
            "SECRET_VALUE": "must-not-leak",
        },
    )

    assert snapshot["status"] == "healthy"
    assert snapshot["integrations"] == {
        "total": 3,
        "enabled": 2,
        "disabled": 1,
        "attention": 1,
        "by_kind": [
            {"kind": "rest_api", "total": 1, "enabled": 0, "attention": 0},
            {"kind": "database", "total": 0, "enabled": 0, "attention": 0},
            {"kind": "mail", "total": 0, "enabled": 0, "attention": 0},
            {"kind": "messaging", "total": 0, "enabled": 0, "attention": 0},
            {"kind": "business_documents", "total": 0, "enabled": 0, "attention": 0},
            {"kind": "mcp", "total": 2, "enabled": 2, "attention": 1},
            {"kind": "web_search", "total": 0, "enabled": 0, "attention": 0},
        ],
    }
    assert snapshot["jobs"]["ingestion"]["processing"] == 1
    assert snapshot["jobs"]["attachments"]["failed"] == 1
    assert snapshot["jobs"]["agent_invocations"] == {
        "queued": 1,
        "processing": 1,
        "failed": 1,
        "worker_status": "running",
    }
    assert next(item for item in snapshot["services"] if item["id"] == "tls_gateway") == {
        "id": "tls_gateway",
        "name": "HTTPS gateway",
        "status": "healthy",
        "detail": "Health endpoint responded",
        "provider": "Nginx",
        "latency_ms": 12,
    }
    assert next(
        item for item in snapshot["services"] if item["id"] == "private_model_control_plane"
    ) == {
        "id": "private_model_control_plane",
        "name": "Private model control plane",
        "status": "healthy",
        "detail": "Health endpoint responded",
        "provider": "GPUStack",
        "latency_ms": 12,
    }
    assert next(item for item in snapshot["services"] if item["id"] == "web_search") == {
        "id": "web_search",
        "name": "Live web search",
        "status": "configured",
        "detail": "Configured; connectivity is verified when an Agent searches",
        "provider": "Brave Search",
    }
    assert "web-secret" not in str(snapshot)
    assert "must-not-leak" not in str(snapshot)


@pytest.mark.asyncio
async def test_health_snapshot_degrades_without_database_or_controller(monkeypatch):
    database = _Database()
    database.command = lambda _name: (_ for _ in ()).throw(RuntimeError("mongodb://user:secret@host"))
    async def failed_probe(*_args, **_kwargs):
        raise RuntimeError("Bearer secret")

    monkeypatch.setattr(system_health, "_http_probe", failed_probe)
    monkeypatch.setattr(
        system_health,
        "_resource_snapshot",
        lambda: {"scope": "runtime_environment", "scope_label": "Runtime", "status": "healthy"},
    )

    snapshot = await system_health.build_system_health_snapshot(
        database,
        {"llm_profiles": {}},
        {
            "KNOWLEDGE_STORAGE_PROVIDER": "azure",
            "KNOWLEDGE_SEARCH_PROVIDER": "azure",
            "INTEGRATION_CONTROLLER_URL": "http://controller:8080",
        },
    )

    assert snapshot["status"] == "degraded"
    assert next(item for item in snapshot["services"] if item["id"] == "mongodb")["status"] == "unavailable"
    assert "secret" not in str(snapshot).lower()


def test_resource_thresholds():
    assert system_health._resource_status(79.9) == "healthy"
    assert system_health._resource_status(80) == "warning"
    assert system_health._resource_status(90) == "critical"


@pytest.mark.asyncio
async def test_health_snapshot_omits_tls_gateway_when_overlay_is_not_configured(monkeypatch):
    monkeypatch.setattr(
        system_health,
        "_resource_snapshot",
        lambda: {"scope": "runtime_environment", "scope_label": "Runtime", "status": "healthy"},
    )
    snapshot = await system_health.build_system_health_snapshot(
        _Database(),
        {"llm_profiles": {}},
        {
            "KNOWLEDGE_STORAGE_PROVIDER": "azure",
            "KNOWLEDGE_SEARCH_PROVIDER": "azure",
            "INTEGRATION_CONTROLLER_URL": "",
        },
    )

    assert all(item["id"] != "tls_gateway" for item in snapshot["services"])
    assert all(item["id"] != "private_model_control_plane" for item in snapshot["services"])


@pytest.mark.asyncio
async def test_system_health_route_requires_system_admin(client, monkeypatch):
    calls = []
    monkeypatch.setattr(backend_app, "_require_system_admin", lambda claims: calls.append(claims))

    async def snapshot(*_args):
        await asyncio.sleep(0)
        return {"status": "healthy", "checked_at": "2026-09-08T00:00:00+00:00", "services": [], "integrations": {}, "jobs": {}}

    monkeypatch.setattr(backend_app, "build_system_health_snapshot", snapshot)
    monkeypatch.setattr(backend_app, "record_health_snapshot", lambda _snapshot: None)
    response = await client.get("/admin/system-health")

    assert response.status_code == 200
    assert (await response.get_json())["status"] == "healthy"
    assert len(calls) == 1


def test_web_search_health_prefers_managed_integrations_over_environment():
    result = system_health._web_search_service(
        {},
        {
            "by_kind": [
                {
                    "kind": "web_search",
                    "total": 2,
                    "enabled": 1,
                    "attention": 0,
                }
            ]
        },
    )

    assert result["status"] == "configured"
    assert result["provider"] == "Managed Integration"
    assert "1 enabled managed connection" in result["detail"]


def test_readiness_snapshot_is_minimal_and_secret_free():
    ready = system_health.build_readiness_snapshot(_Database())

    assert ready["status"] == "ready"
    assert set(ready) == {"status", "checked_at"}

    database = _Database()
    database.command = lambda _name: (_ for _ in ()).throw(
        RuntimeError("mongodb://user:secret@host")
    )
    unavailable = system_health.build_readiness_snapshot(database)

    assert unavailable["status"] == "not_ready"
    assert "secret" not in str(unavailable)


@pytest.mark.asyncio
async def test_liveness_route_is_public_and_detail_free(client):
    response = await client.get("/health/live")

    assert response.status_code == 200
    assert await response.get_json() == {"status": "alive"}


@pytest.mark.asyncio
async def test_readiness_route_returns_503_without_exposing_details(client, monkeypatch):
    monkeypatch.setattr(
        backend_app,
        "build_readiness_snapshot",
        lambda _database: {
            "status": "not_ready",
            "checked_at": "2026-10-19T00:00:00+00:00",
        },
    )

    response = await client.get("/health/ready")

    assert response.status_code == 503
    assert await response.get_json() == {
        "status": "not_ready",
        "checked_at": "2026-10-19T00:00:00+00:00",
    }
