from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from core import run_artifact_service
from core.knowledge_store import (
    KnowledgeObjectContent,
    KnowledgeObjectInfo,
    KnowledgeObjectNotFound,
)
from core.run_artifact_store import (
    ObjectStoreRunArtifactStore,
    RunArtifactExpiredError,
    RunArtifactIntegrityError,
    RunArtifactNotFoundError,
    RunArtifactStoreError,
    create_run_artifact_store,
    run_artifact_key,
)

NOW = datetime(2026, 12, 8, 6, 0, tzinfo=timezone.utc)
ARTIFACT_ID = "0e7f714d-4b53-4508-9386-3f44341654a3"


class _ObjectStore:
    def __init__(self):
        self.objects = {}
        self.ready = False
        self.closed = False

    async def ensure_ready(self):
        self.ready = True

    async def put(
        self,
        scope,
        key,
        content,
        *,
        size=None,
        metadata=None,
        tags=None,
        content_type=None,
    ):
        self.objects[(scope, key)] = {
            "content": bytes(content),
            "content_type": content_type,
            "tags": dict(tags or {}),
            "updated_at": NOW,
        }
        return f"memory://{scope}/{key}"

    async def read(self, scope, key):
        try:
            item = self.objects[(scope, key)]
        except KeyError as error:
            raise KnowledgeObjectNotFound(key) from error
        return KnowledgeObjectContent(
            data=item["content"],
            content_type=item["content_type"],
            url=f"memory://{scope}/{key}",
        )

    async def delete(self, scope, key):
        try:
            del self.objects[(scope, key)]
        except KeyError as error:
            raise KnowledgeObjectNotFound(key) from error

    async def list(self, scope, *, prefix=""):
        return [
            KnowledgeObjectInfo(
                key=key,
                size=len(item["content"]),
                last_modified=item["updated_at"],
                tags=dict(item["tags"]),
            )
            for (item_scope, key), item in self.objects.items()
            if item_scope == scope and key.startswith(prefix)
        ]

    async def get_tags(self, scope, key):
        try:
            return dict(self.objects[(scope, key)]["tags"])
        except KeyError as error:
            raise KnowledgeObjectNotFound(key) from error

    async def set_tags(self, scope, key, tags):
        try:
            self.objects[(scope, key)]["tags"] = dict(tags)
        except KeyError as error:
            raise KnowledgeObjectNotFound(key) from error

    async def close(self):
        self.closed = True


@pytest.fixture
def store():
    object_store = _ObjectStore()
    return ObjectStoreRunArtifactStore(
        object_store,
        backend_name="memory",
        default_ttl=timedelta(hours=1),
        max_bytes=1024,
        clock=lambda: NOW,
    )


@pytest.mark.asyncio
async def test_artifact_round_trip_integrity_and_scope(store):
    await store.ensure_ready()
    info = await store.put(
        artifact_id=ARTIFACT_ID,
        team_id="team/one",
        run_id="run/one",
        content=b"reviewed output",
        content_type="Application/PDF",
    )

    assert store._store.ready is True
    assert "team/one" not in info.object_key
    assert "run/one" not in info.object_key
    assert info.sha256
    stored = await store.read(
        ARTIFACT_ID,
        team_id="team/one",
        run_id="run/one",
    )
    assert stored.content == b"reviewed output"
    assert stored.info.content_type == "application/pdf"

    with pytest.raises(RunArtifactNotFoundError):
        await store.read(
            ARTIFACT_ID,
            team_id="team/two",
            run_id="run/one",
        )
    with pytest.raises(RunArtifactStoreError, match="already exists"):
        await store.put(
            artifact_id=ARTIFACT_ID,
            team_id="team/one",
            run_id="run/one",
            content=b"replacement",
            content_type="application/pdf",
        )


@pytest.mark.asyncio
async def test_artifact_detects_payload_tampering(store):
    info = await store.put(
        artifact_id=ARTIFACT_ID,
        team_id="team-1",
        run_id="run-1",
        content=b"trusted",
        content_type="text/plain",
    )
    store._store.objects[("team", info.object_key)]["content"] = b"tampered"

    with pytest.raises(RunArtifactIntegrityError, match="integrity"):
        await store.read(ARTIFACT_ID, team_id="team-1", run_id="run-1")


@pytest.mark.asyncio
async def test_promoted_artifact_is_not_removed_by_expiry_cleanup(store):
    info = await store.put(
        artifact_id=ARTIFACT_ID,
        team_id="team-1",
        run_id="run-1",
        content=b"approved",
        content_type="text/plain",
        ttl=timedelta(minutes=5),
    )
    promoted = await store.promote(
        ARTIFACT_ID,
        team_id="team-1",
        run_id="run-1",
    )

    assert promoted.retention_class == "retained"
    assert promoted.expires_at is None
    assert await store.delete_expired(now=NOW + timedelta(days=1)) == 0
    assert ("team", info.object_key) in store._store.objects


@pytest.mark.asyncio
async def test_expired_artifact_is_deleted_on_read_and_cleanup(store):
    first = await store.put(
        artifact_id=ARTIFACT_ID,
        team_id="team-1",
        run_id="run-1",
        content=b"temporary",
        content_type="text/plain",
        ttl=timedelta(minutes=5),
    )
    store._clock = lambda: NOW + timedelta(minutes=6)
    with pytest.raises(RunArtifactExpiredError):
        await store.read(ARTIFACT_ID, team_id="team-1", run_id="run-1")
    assert ("team", first.object_key) not in store._store.objects

    second_id = "6f3236de-e11c-45f9-92d5-68acc8f7bf5f"
    second = await store.put(
        artifact_id=second_id,
        team_id="team-1",
        run_id="run-1",
        content=b"temporary-2",
        content_type="text/plain",
        ttl=timedelta(minutes=5),
    )
    assert await store.delete_expired(now=NOW + timedelta(minutes=12)) == 1
    assert ("team", second.object_key) not in store._store.objects


def test_artifact_key_requires_uuid_and_encodes_scope():
    key = run_artifact_key(
        team_id="../../team",
        run_id="../run",
        artifact_id=ARTIFACT_ID,
    )
    assert key.startswith("runs/")
    assert ".." not in key
    with pytest.raises(RunArtifactNotFoundError):
        run_artifact_key(team_id="team-1", run_id="run-1", artifact_id="not-uuid")


def test_factory_is_disabled_by_default_and_fails_closed():
    assert create_run_artifact_store({}) is None
    with pytest.raises(RunArtifactStoreError, match="disabled, minio, or azure"):
        create_run_artifact_store({"RUN_ARTIFACT_STORE": "unknown"})
    with pytest.raises(RunArtifactStoreError, match="AZURE_RUN_ARTIFACTS_CONTAINER"):
        create_run_artifact_store({"RUN_ARTIFACT_STORE": "azure"})


@pytest.mark.asyncio
async def test_artifact_service_registers_the_same_object_identity(monkeypatch, store):
    monkeypatch.setattr(
        run_artifact_service,
        "get_workspace_run",
        lambda *args, **kwargs: {"_id": "run-1", "team_id": "team-1"},
    )
    registered = {}

    def register(*args, **kwargs):
        registered.update(kwargs)
        return {"_id": kwargs["artifact_id_value"], **kwargs}

    monkeypatch.setattr(run_artifact_service, "register_run_artifact", register)
    metadata = await run_artifact_service.store_run_artifact(
        store,
        run_id="run-1",
        team_id="team-1",
        actor_id="owner-1",
        artifact_type="report",
        direction="output",
        filename="report.pdf",
        content_type="application/pdf",
        content=b"approved report",
    )

    assert metadata["_id"] == registered["artifact_id_value"]
    assert metadata["object_key"] == registered["object_key"]
    assert metadata["sha256"] == registered["sha256"]
    assert metadata["size"] == len(b"approved report")


@pytest.mark.asyncio
async def test_artifact_service_removes_object_when_registration_fails(
    monkeypatch, store
):
    monkeypatch.setattr(
        run_artifact_service,
        "get_workspace_run",
        lambda *args, **kwargs: {"_id": "run-1", "team_id": "team-1"},
    )

    def fail_registration(*args, **kwargs):
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(
        run_artifact_service,
        "register_run_artifact",
        fail_registration,
    )
    with pytest.raises(RuntimeError, match="database unavailable"):
        await run_artifact_service.store_run_artifact(
            store,
            run_id="run-1",
            team_id="team-1",
            actor_id="owner-1",
            artifact_type="report",
            direction="output",
            filename="report.pdf",
            content_type="application/pdf",
            content=b"unregistered report",
        )
    assert store._store.objects == {}
