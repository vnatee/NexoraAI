from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from core.run_artifact_store import (
    RunArtifactIntegrityError,
    RunArtifactStore,
    StoredRunArtifact,
)
from core.run_workspace import RunWorkspaceError
from mongo_table_connecters.run_workspace import (
    get_run_artifact,
    get_workspace_run,
    list_run_artifacts,
    register_run_artifact,
    retain_workspace_resources,
)


async def store_run_artifact(
    store: RunArtifactStore,
    *,
    run_id: str,
    team_id: str,
    actor_id: str = "",
    agent_id: str = "",
    artifact_type: str,
    direction: str,
    filename: str,
    content_type: str,
    content: bytes,
    lineage_item_ids: list[str] | None = None,
    classification: str = "internal",
    ttl: timedelta | None = None,
    at: datetime | None = None,
) -> dict[str, Any]:
    run = get_workspace_run(
        run_id,
        team_id=team_id,
        actor_id=actor_id,
        agent_id=agent_id,
    )
    artifact_id = str(uuid.uuid4())
    stored = await store.put(
        artifact_id=artifact_id,
        team_id=run["team_id"],
        run_id=run["_id"],
        content=content,
        content_type=content_type,
        ttl=ttl,
    )
    try:
        return register_run_artifact(
            run["_id"],
            team_id=run["team_id"],
            actor_id=actor_id,
            agent_id=agent_id,
            artifact_type=artifact_type,
            direction=direction,
            storage_backend=store.backend_name,
            object_key=stored.object_key,
            filename=filename,
            content_type=stored.content_type,
            size=stored.size,
            sha256=stored.sha256,
            lineage_item_ids=lineage_item_ids,
            classification=classification,
            artifact_id_value=artifact_id,
            at=at,
        )
    except Exception:
        try:
            await store.delete(
                artifact_id,
                team_id=run["team_id"],
                run_id=run["_id"],
            )
        except Exception:
            pass
        raise


async def read_run_artifact(
    store: RunArtifactStore,
    artifact_id: str,
    *,
    run_id: str,
    team_id: str,
    actor_id: str = "",
    agent_id: str = "",
) -> StoredRunArtifact:
    metadata = get_run_artifact(
        artifact_id,
        run_id=run_id,
        team_id=team_id,
        actor_id=actor_id,
        agent_id=agent_id,
    )
    stored = await store.read(
        artifact_id,
        team_id=str(metadata["team_id"]),
        run_id=str(metadata["run_id"]),
    )
    if (
        stored.info.object_key != metadata.get("object_key")
        or stored.info.sha256 != metadata.get("sha256")
        or stored.info.size != int(metadata.get("size") or 0)
        or stored.info.content_type != metadata.get("content_type")
        or store.backend_name != metadata.get("storage_backend")
    ):
        raise RunArtifactIntegrityError(
            "Run artifact does not match its registered metadata"
        )
    return stored


async def retain_run_workspace_resources(
    store: RunArtifactStore,
    run_id: str,
    *,
    team_id: str,
    actor_id: str,
    at: datetime | None = None,
) -> dict[str, int]:
    run = get_workspace_run(
        run_id,
        team_id=team_id,
        actor_id=actor_id,
    )
    if run.get("status") not in {"approved", "published"}:
        raise RunWorkspaceError(
            "Only an approved Run Workspace can retain resources",
            status_code=409,
        )
    artifact_documents = list_run_artifacts(
        run["_id"],
        team_id=run["team_id"],
        actor_id=actor_id,
    )
    for artifact in artifact_documents:
        await store.promote(
            str(artifact["_id"]),
            team_id=run["team_id"],
            run_id=run["_id"],
        )
    return retain_workspace_resources(
        run["_id"],
        team_id=run["team_id"],
        actor_id=actor_id,
        at=at,
    )
