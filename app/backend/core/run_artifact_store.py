from __future__ import annotations

import base64
import hashlib
import hmac
import math
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol
from urllib.parse import urlparse

from core.knowledge_store import (
    AzureKnowledgeObjectStore,
    KnowledgeObjectContent,
    KnowledgeObjectNotFound,
    KnowledgeObjectStore,
    MinioKnowledgeObjectStore,
)

DEFAULT_RUN_ARTIFACT_TTL = timedelta(days=30)
DEFAULT_MAX_RUN_ARTIFACT_BYTES = 100 * 1024 * 1024
_PREFIX = "runs"


class RunArtifactStoreError(ValueError):
    pass


class RunArtifactNotFoundError(RunArtifactStoreError):
    pass


class RunArtifactExpiredError(RunArtifactNotFoundError):
    pass


class RunArtifactIntegrityError(RunArtifactStoreError):
    pass


@dataclass(frozen=True)
class RunArtifactObject:
    artifact_id: str
    team_id: str
    run_id: str
    object_key: str
    size: int
    sha256: str
    content_type: str
    retention_class: str
    expires_at: datetime | None
    url: str


@dataclass(frozen=True)
class StoredRunArtifact:
    info: RunArtifactObject
    content: bytes


class RunArtifactStore(Protocol):
    backend_name: str

    async def ensure_ready(self) -> None: ...

    async def put(
        self,
        *,
        artifact_id: str,
        team_id: str,
        run_id: str,
        content: bytes,
        content_type: str,
        ttl: timedelta | None = None,
    ) -> RunArtifactObject: ...

    async def read(
        self, artifact_id: str, *, team_id: str, run_id: str
    ) -> StoredRunArtifact: ...

    async def delete(self, artifact_id: str, *, team_id: str, run_id: str) -> None: ...

    async def promote(
        self, artifact_id: str, *, team_id: str, run_id: str
    ) -> RunArtifactObject: ...

    async def delete_expired(self, *, now: datetime | None = None) -> int: ...

    async def close(self) -> None: ...


def _required_identifier(value: object, label: str) -> str:
    normalized = str(value or "").strip()
    if (
        not normalized
        or len(normalized) > 256
        or any(ord(character) < 32 for character in normalized)
    ):
        raise RunArtifactStoreError(
            f"{label} must be a non-empty identifier of at most 256 characters"
        )
    return normalized


def _artifact_id(value: object) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (TypeError, ValueError, AttributeError) as error:
        raise RunArtifactNotFoundError("Run artifact was not found") from error


def _encoded_segment(value: str) -> str:
    return base64.urlsafe_b64encode(value.encode("utf-8")).decode("ascii").rstrip("=")


def run_artifact_key(*, team_id: str, run_id: str, artifact_id: str) -> str:
    team = _required_identifier(team_id, "team_id")
    run = _required_identifier(run_id, "run_id")
    artifact = _artifact_id(artifact_id)
    return "/".join(
        (
            _PREFIX,
            _encoded_segment(team),
            _encoded_segment(run),
            artifact,
        )
    )


def _utc(value: datetime | None = None) -> datetime:
    normalized = value or datetime.now(timezone.utc)
    if normalized.tzinfo is None:
        raise RunArtifactStoreError("Run artifact timestamps must include a timezone")
    return normalized.astimezone(timezone.utc)


def _parse_expiry(value: object) -> datetime | None:
    normalized = str(value or "").strip()
    if normalized == "retained":
        return None
    try:
        return _utc(datetime.fromisoformat(normalized))
    except (TypeError, ValueError) as error:
        raise RunArtifactIntegrityError(
            "Run artifact retention metadata is invalid"
        ) from error


class ObjectStoreRunArtifactStore:
    """Run-scoped storage over a dedicated object-store bucket or container."""

    def __init__(
        self,
        store: KnowledgeObjectStore,
        *,
        backend_name: str,
        default_ttl: timedelta = DEFAULT_RUN_ARTIFACT_TTL,
        max_bytes: int = DEFAULT_MAX_RUN_ARTIFACT_BYTES,
        clock: Any = None,
    ) -> None:
        if default_ttl <= timedelta(0):
            raise RunArtifactStoreError("Run artifact TTL must be greater than zero")
        if max_bytes < 1:
            raise RunArtifactStoreError("Run artifact size limit must be positive")
        self._store = store
        self.backend_name = _required_identifier(backend_name, "backend_name")
        self.default_ttl = default_ttl
        self.max_bytes = max_bytes
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    async def ensure_ready(self) -> None:
        await self._store.ensure_ready()

    async def put(
        self,
        *,
        artifact_id: str,
        team_id: str,
        run_id: str,
        content: bytes,
        content_type: str,
        ttl: timedelta | None = None,
    ) -> RunArtifactObject:
        if not isinstance(content, bytes) or not content or len(content) > self.max_bytes:
            raise RunArtifactStoreError(
                f"Run artifact must contain 1 to {self.max_bytes} bytes"
            )
        media_type = str(content_type or "").strip().lower()
        if not media_type or len(media_type) > 255:
            raise RunArtifactStoreError("content_type is required")
        retention = ttl or self.default_ttl
        if retention <= timedelta(0):
            raise RunArtifactStoreError("Run artifact TTL must be greater than zero")
        artifact = _artifact_id(artifact_id)
        key = run_artifact_key(
            team_id=team_id,
            run_id=run_id,
            artifact_id=artifact,
        )
        try:
            await self._store.get_tags("team", key)
        except KnowledgeObjectNotFound:
            pass
        else:
            raise RunArtifactStoreError("Run artifact already exists")
        digest = hashlib.sha256(content).hexdigest()
        expires_at = _utc(self._clock()) + retention
        tags = {
            "artifact_id": artifact,
            "sha256": digest,
            "size": str(len(content)),
            "retention": "temporary",
            "expires_at": expires_at.isoformat(),
        }
        try:
            url = await self._store.put(
                "team",
                key,
                content,
                size=len(content),
                tags=tags,
                content_type=media_type,
            )
        except Exception:
            try:
                await self._store.delete("team", key)
            except Exception:
                pass
            raise
        return RunArtifactObject(
            artifact_id=artifact,
            team_id=_required_identifier(team_id, "team_id"),
            run_id=_required_identifier(run_id, "run_id"),
            object_key=key,
            size=len(content),
            sha256=digest,
            content_type=media_type,
            retention_class="temporary",
            expires_at=expires_at,
            url=url,
        )

    async def _load(
        self, artifact_id: str, *, team_id: str, run_id: str
    ) -> tuple[RunArtifactObject, KnowledgeObjectContent]:
        artifact = _artifact_id(artifact_id)
        key = run_artifact_key(
            team_id=team_id,
            run_id=run_id,
            artifact_id=artifact,
        )
        try:
            tags = await self._store.get_tags("team", key)
            stored = await self._store.read("team", key)
        except KnowledgeObjectNotFound as error:
            raise RunArtifactNotFoundError("Run artifact was not found") from error
        try:
            size = int(tags["size"])
            digest = str(tags["sha256"])
            retention_class = str(tags["retention"])
            expires_at = _parse_expiry(tags.get("expires_at"))
        except (KeyError, TypeError, ValueError) as error:
            raise RunArtifactIntegrityError(
                "Run artifact integrity metadata is invalid"
            ) from error
        if tags.get("artifact_id") != artifact or retention_class not in {
            "temporary",
            "retained",
        }:
            raise RunArtifactIntegrityError("Run artifact identity metadata is invalid")
        if len(stored.data) != size or not hmac.compare_digest(
            hashlib.sha256(stored.data).hexdigest(), digest
        ):
            raise RunArtifactIntegrityError("Run artifact failed its integrity check")
        if retention_class == "temporary" and (
            expires_at is None or expires_at <= _utc(self._clock())
        ):
            await self._store.delete("team", key)
            raise RunArtifactExpiredError("Run artifact has expired")
        info = RunArtifactObject(
            artifact_id=artifact,
            team_id=_required_identifier(team_id, "team_id"),
            run_id=_required_identifier(run_id, "run_id"),
            object_key=key,
            size=size,
            sha256=digest,
            content_type=stored.content_type,
            retention_class=retention_class,
            expires_at=expires_at,
            url=stored.url,
        )
        return info, stored

    async def read(
        self, artifact_id: str, *, team_id: str, run_id: str
    ) -> StoredRunArtifact:
        info, stored = await self._load(
            artifact_id,
            team_id=team_id,
            run_id=run_id,
        )
        return StoredRunArtifact(info=info, content=stored.data)

    async def delete(self, artifact_id: str, *, team_id: str, run_id: str) -> None:
        key = run_artifact_key(
            team_id=team_id,
            run_id=run_id,
            artifact_id=artifact_id,
        )
        try:
            await self._store.delete("team", key)
        except KnowledgeObjectNotFound as error:
            raise RunArtifactNotFoundError("Run artifact was not found") from error

    async def promote(
        self, artifact_id: str, *, team_id: str, run_id: str
    ) -> RunArtifactObject:
        info, _stored = await self._load(
            artifact_id,
            team_id=team_id,
            run_id=run_id,
        )
        tags = await self._store.get_tags("team", info.object_key)
        tags.update({"retention": "retained", "expires_at": "retained"})
        await self._store.set_tags("team", info.object_key, tags)
        return RunArtifactObject(
            **{
                **info.__dict__,
                "retention_class": "retained",
                "expires_at": None,
            }
        )

    async def delete_expired(self, *, now: datetime | None = None) -> int:
        cutoff = _utc(now or self._clock())
        deleted = 0
        for item in await self._store.list("team", prefix=f"{_PREFIX}/"):
            try:
                tags = await self._store.get_tags("team", item.key)
                if tags.get("retention") == "retained":
                    continue
                expires_at = _parse_expiry(tags.get("expires_at"))
                if expires_at is not None and expires_at > cutoff:
                    continue
            except (KnowledgeObjectNotFound, RunArtifactStoreError):
                pass
            try:
                await self._store.delete("team", item.key)
                deleted += 1
            except KnowledgeObjectNotFound:
                continue
        return deleted

    async def close(self) -> None:
        await self._store.close()


def create_minio_run_artifact_store(
    env: Mapping[str, str],
    *,
    clock: Any = None,
) -> ObjectStoreRunArtifactStore:
    from minio import Minio

    raw_endpoint = str(env.get("MINIO_ENDPOINT") or "localhost:9000").strip()
    parsed = urlparse(
        raw_endpoint if "://" in raw_endpoint else f"//{raw_endpoint}"
    )
    endpoint = parsed.netloc or parsed.path
    secure_default = parsed.scheme == "https"
    secure = str(env.get("MINIO_SECURE") or secure_default).strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    access_key = str(env.get("MINIO_ACCESS_KEY") or "").strip()
    secret_key = str(env.get("MINIO_SECRET_KEY") or "")
    bucket = str(env.get("MINIO_RUN_ARTIFACT_BUCKET") or "nexora-run-artifacts").strip()
    try:
        ttl_days = float(env.get("RUN_ARTIFACT_TTL_DAYS") or 30)
        max_megabytes = float(env.get("RUN_ARTIFACT_MAX_MB") or 100)
        if not math.isfinite(ttl_days) or not math.isfinite(max_megabytes):
            raise ValueError
    except (TypeError, ValueError) as error:
        raise RunArtifactStoreError(
            "Run artifact TTL and size settings must be numeric"
        ) from error
    if not endpoint or not access_key or not secret_key or not bucket:
        raise RunArtifactStoreError(
            "MINIO_ENDPOINT, MINIO_ACCESS_KEY, MINIO_SECRET_KEY and "
            "MINIO_RUN_ARTIFACT_BUCKET are required"
        )
    object_store = MinioKnowledgeObjectStore(
        Minio(
            endpoint,
            access_key=access_key,
            secret_key=secret_key,
            secure=secure,
        ),
        bucket,
    )
    return ObjectStoreRunArtifactStore(
        object_store,
        backend_name="minio",
        default_ttl=timedelta(days=ttl_days),
        max_bytes=int(max_megabytes * 1024 * 1024),
        clock=clock,
    )


def create_run_artifact_store(
    env: Mapping[str, str],
    *,
    azure_container: Any = None,
    clock: Any = None,
) -> RunArtifactStore | None:
    backend = str(env.get("RUN_ARTIFACT_STORE") or "disabled").strip().lower()
    if backend == "disabled":
        return None
    if backend == "minio":
        return create_minio_run_artifact_store(env, clock=clock)
    if backend == "azure":
        if azure_container is None:
            raise RunArtifactStoreError(
                "AZURE_RUN_ARTIFACTS_CONTAINER must be configured when "
                "RUN_ARTIFACT_STORE=azure"
            )
        try:
            ttl_days = float(env.get("RUN_ARTIFACT_TTL_DAYS") or 30)
            max_megabytes = float(env.get("RUN_ARTIFACT_MAX_MB") or 100)
            if not math.isfinite(ttl_days) or not math.isfinite(max_megabytes):
                raise ValueError
        except (TypeError, ValueError) as error:
            raise RunArtifactStoreError(
                "Run artifact TTL and size settings must be numeric"
            ) from error
        return ObjectStoreRunArtifactStore(
            AzureKnowledgeObjectStore({"team": azure_container}),
            backend_name="azure",
            default_ttl=timedelta(days=ttl_days),
            max_bytes=int(max_megabytes * 1024 * 1024),
            clock=clock,
        )
    raise RunArtifactStoreError(
        "RUN_ARTIFACT_STORE must be disabled, minio, or azure"
    )
