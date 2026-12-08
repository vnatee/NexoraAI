from __future__ import annotations

import hashlib
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from core.run_workspace import (
    ARTIFACT_DIRECTIONS,
    DATA_CLASSIFICATIONS,
    DATA_STATUSES,
    MAX_METADATA_BYTES,
    RETENTION_CLASSES,
    RUN_STATUSES,
    RunWorkspaceError,
    canonical_json,
    expires_at,
    normalized_choice,
    normalized_lineage_ids,
    payload_checksum,
    required_identifier,
    retention_days,
    schema_id,
    schema_version,
    utc_datetime,
    validate_transition,
    workflow_type,
)
from mongo_table_connecters.mongo_connector import get_database

database = get_database()
runs = database["workflow_runs"]
data_items = database["run_data_items"]
artifacts = database["run_artifacts"]

_SHA256 = re.compile(r"^[a-f0-9]{64}$")
_WRITABLE_RUN_STATUSES = {
    "created",
    "collecting",
    "validating",
    "processing",
    "awaiting_review",
    "rejected",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def ensure_run_workspace_indexes() -> None:
    runs.create_index([("team_id", 1), ("created_at", -1)])
    runs.create_index(
        [("team_id", 1), ("workflow_type", 1), ("status", 1), ("as_of", -1)]
    )
    runs.create_index("expires_at", expireAfterSeconds=0)
    runs.create_index(
        [("team_id", 1), ("idempotency_key_hash", 1)],
        unique=True,
        partialFilterExpression={"idempotency_key_hash": {"$type": "string"}},
        name="run_workspace_idempotency",
    )
    data_items.create_index([("team_id", 1), ("run_id", 1), ("created_at", 1)])
    data_items.create_index(
        [("run_id", 1), ("schema_id", 1), ("schema_version", 1), ("status", 1)]
    )
    data_items.create_index(
        [("team_id", 1), ("run_id", 1), ("source.workflow_task_id", 1)],
        unique=True,
        partialFilterExpression={"source.workflow_task_id": {"$type": "string"}},
        name="run_data_item_workflow_task",
    )
    data_items.create_index("expires_at", expireAfterSeconds=0)
    artifacts.create_index([("team_id", 1), ("run_id", 1), ("created_at", 1)])
    artifacts.create_index(
        [("team_id", 1), ("run_id", 1), ("artifact_type", 1), ("lineage_item_ids", 1)],
        name="run_artifact_lineage",
    )
    artifacts.create_index("expires_at", expireAfterSeconds=0)


def _normalized_id_list(values: object, label: str) -> list[str]:
    if values is None:
        return []
    if not isinstance(values, list) or len(values) > 100:
        raise RunWorkspaceError(f"{label} must be a list of at most 100 IDs")
    result: list[str] = []
    for value in values:
        identifier = required_identifier(value, label.rstrip("s"))
        if identifier not in result:
            result.append(identifier)
    return result


def _idempotency_hash(team_id: str, value: object) -> str | None:
    normalized = str(value or "").strip()
    if not normalized:
        return None
    if len(normalized) > 128:
        raise RunWorkspaceError("idempotency_key must not exceed 128 characters")
    return hashlib.sha256(f"{team_id}\0{normalized}".encode()).hexdigest()


def _run_fingerprint(
    *,
    kind: str,
    as_of: datetime,
    owner_id: str,
    metadata: dict[str, Any],
    authorized_user_ids: list[str],
    authorized_agent_ids: list[str],
    reviewer_user_ids: list[str],
) -> str:
    value = {
        "workflow_type": kind,
        "as_of": as_of.isoformat(),
        "owner_id": owner_id,
        "metadata": metadata,
        "authorized_user_ids": authorized_user_ids,
        "authorized_agent_ids": authorized_agent_ids,
        "reviewer_user_ids": reviewer_user_ids,
    }
    return hashlib.sha256(canonical_json(value).encode()).hexdigest()


def _authorize(
    document: dict[str, Any] | None,
    *,
    team_id: str,
    actor_id: str = "",
    agent_id: str = "",
) -> dict[str, Any]:
    if document is None or str(document.get("team_id") or "") != str(team_id):
        raise RunWorkspaceError("Run Workspace was not found", status_code=404)
    actor = str(actor_id or "").strip()
    agent = str(agent_id or "").strip()
    users = set(document.get("authorized_user_ids") or [])
    agents = set(document.get("authorized_agent_ids") or [])
    if actor and (actor == str(document.get("owner_id") or "") or actor in users):
        return document
    if agent and agent in agents:
        return document
    raise RunWorkspaceError("Run Workspace access is denied", status_code=403)


def create_workspace_run(
    *,
    team_id: str,
    owner_id: str,
    workflow_type_name: str,
    as_of: datetime,
    authorized_user_ids: list[str] | None = None,
    authorized_agent_ids: list[str] | None = None,
    reviewer_user_ids: list[str] | None = None,
    metadata: dict[str, Any] | None = None,
    retention_days_value: int | None = None,
    idempotency_key: str | None = None,
    at: datetime | None = None,
) -> tuple[dict[str, Any], bool]:
    team = required_identifier(team_id, "team_id")
    owner = required_identifier(owner_id, "owner_id")
    kind = workflow_type(workflow_type_name)
    snapshot_time = utc_datetime(as_of, label="as_of")
    created_at = utc_datetime(at)
    days = retention_days(retention_days_value)
    safe_metadata = dict(metadata or {})
    canonical_json(safe_metadata, max_bytes=MAX_METADATA_BYTES, label="Run metadata")
    users = _normalized_id_list(authorized_user_ids, "authorized_user_ids")
    if owner not in users:
        users.insert(0, owner)
    agents = _normalized_id_list(authorized_agent_ids, "authorized_agent_ids")
    reviewers = _normalized_id_list(reviewer_user_ids, "reviewer_user_ids")
    for reviewer in reviewers:
        if reviewer not in users:
            users.append(reviewer)
    key_hash = _idempotency_hash(team, idempotency_key)
    fingerprint = _run_fingerprint(
        kind=kind,
        as_of=snapshot_time,
        owner_id=owner,
        metadata=safe_metadata,
        authorized_user_ids=users,
        authorized_agent_ids=agents,
        reviewer_user_ids=reviewers,
    )
    if key_hash:
        existing = runs.find_one(
            {"team_id": team, "idempotency_key_hash": key_hash}
        )
        if existing:
            if existing.get("request_fingerprint") != fingerprint:
                raise RunWorkspaceError(
                    "idempotency_key was already used for a different Run Workspace",
                    status_code=409,
                )
            return existing, False
    document = {
        "_id": str(uuid.uuid4()),
        "team_id": team,
        "owner_id": owner,
        "authorized_user_ids": users,
        "authorized_agent_ids": agents,
        "reviewer_user_ids": reviewers,
        "workflow_type": kind,
        "as_of": snapshot_time,
        "status": "created",
        "stage": "created",
        "metadata": safe_metadata,
        "idempotency_key_hash": key_hash,
        "request_fingerprint": fingerprint,
        "retention_days": days,
        "retention_class": "temporary",
        "created_at": created_at,
        "updated_at": created_at,
        "completed_at": None,
        "expires_at": expires_at(created_at, days),
        "last_transition": None,
        "review": None,
    }
    try:
        runs.insert_one(document)
        return document, True
    except DuplicateKeyError:
        existing = runs.find_one(
            {"team_id": team, "idempotency_key_hash": key_hash}
        )
        if existing and existing.get("request_fingerprint") == fingerprint:
            return existing, False
        raise RunWorkspaceError(
            "idempotency_key was already used for a different Run Workspace",
            status_code=409,
        )


def get_workspace_run(
    run_id: str,
    *,
    team_id: str,
    actor_id: str = "",
    agent_id: str = "",
) -> dict[str, Any]:
    document = runs.find_one(
        {
            "_id": required_identifier(run_id, "run_id"),
            "team_id": required_identifier(team_id, "team_id"),
        }
    )
    return _authorize(
        document, team_id=team_id, actor_id=actor_id, agent_id=agent_id
    )


def get_workspace_run_internal(run_id: str, *, team_id: str) -> dict[str, Any]:
    document = runs.find_one(
        {
            "_id": required_identifier(run_id, "run_id"),
            "team_id": required_identifier(team_id, "team_id"),
        }
    )
    if document is None:
        raise RunWorkspaceError("Run Workspace was not found", status_code=404)
    return document


def list_workspace_runs(
    *,
    team_id: str,
    actor_id: str,
    status: str = "",
    limit: int = 100,
    include_all_team_runs: bool = False,
) -> list[dict[str, Any]]:
    normalized_team = required_identifier(team_id, "team_id")
    normalized_actor = required_identifier(actor_id, "actor_id")
    try:
        normalized_limit = max(1, min(int(limit), 500))
    except (TypeError, ValueError) as error:
        raise RunWorkspaceError("limit must be an integer") from error
    query: dict[str, Any] = {"team_id": normalized_team}
    if status:
        normalized_status = str(status).strip().lower()
        if normalized_status not in RUN_STATUSES:
            raise RunWorkspaceError("Run status is invalid")
        query["status"] = normalized_status
    if not include_all_team_runs:
        query["$or"] = [
            {"owner_id": normalized_actor},
            {"authorized_user_ids": normalized_actor},
        ]
    return list(runs.find(query).sort("created_at", -1).limit(normalized_limit))


def transition_workspace_run(
    run_id: str,
    *,
    team_id: str,
    actor_id: str,
    target_status: str,
    stage: str = "",
    reason_code: str = "",
    at: datetime | None = None,
) -> dict[str, Any]:
    current = get_workspace_run(run_id, team_id=team_id, actor_id=actor_id)
    source, destination = validate_transition(current.get("status"), target_status)
    now = utc_datetime(at)
    transition = {
        "from": source,
        "to": destination,
        "actor_id": required_identifier(actor_id, "actor_id"),
        "reason_code": str(reason_code or "")[:100],
        "at": now,
    }
    updates: dict[str, Any] = {
        "status": destination,
        "stage": str(stage or destination)[:100],
        "updated_at": now,
        "last_transition": transition,
    }
    if destination in {"published", "cancelled", "archived"}:
        updates["completed_at"] = now
    result = runs.find_one_and_update(
        {
            "_id": current["_id"],
            "team_id": current["team_id"],
            "status": source,
        },
        {"$set": updates},
        return_document=ReturnDocument.AFTER,
    )
    if result is None:
        raise RunWorkspaceError(
            "Run Workspace changed while the transition was being applied",
            status_code=409,
        )
    return result


def review_workspace_run(
    run_id: str,
    *,
    team_id: str,
    actor_id: str,
    action: str,
    comment: str,
    at: datetime | None = None,
) -> dict[str, Any]:
    current = get_workspace_run(run_id, team_id=team_id, actor_id=actor_id)
    normalized_action = str(action or "").strip().lower()
    if normalized_action not in {"approve", "reject"}:
        raise RunWorkspaceError("Review action must be approve or reject")
    reviewers = set(current.get("reviewer_user_ids") or [])
    if reviewers and actor_id not in reviewers:
        raise RunWorkspaceError(
            "Only an assigned reviewer can review this Run Workspace",
            status_code=403,
        )
    normalized_comment = str(comment or "").strip()
    if normalized_action == "reject" and not normalized_comment:
        raise RunWorkspaceError("A rejection reason is required")
    if len(normalized_comment) > 2000:
        raise RunWorkspaceError("Review comment must not exceed 2000 characters")
    source, destination = validate_transition(
        current.get("status"),
        "approved" if normalized_action == "approve" else "rejected",
    )
    now = utc_datetime(at)
    reviewer = required_identifier(actor_id, "actor_id")
    review = {
        "action": normalized_action,
        "reviewer_id": reviewer,
        "comment": normalized_comment,
        "reviewed_at": now,
    }
    result = runs.find_one_and_update(
        {
            "_id": current["_id"],
            "team_id": current["team_id"],
            "status": source,
        },
        {
            "$set": {
                "status": destination,
                "stage": destination,
                "review": review,
                "updated_at": now,
                "last_transition": {
                    "from": source,
                    "to": destination,
                    "actor_id": reviewer,
                    "reason_code": f"human_review_{normalized_action}",
                    "at": now,
                },
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if result is None:
        raise RunWorkspaceError(
            "Run Workspace changed while the review was being applied",
            status_code=409,
        )
    return result


def transition_workspace_run_internal(
    run_id: str,
    *,
    team_id: str,
    target_status: str,
    system_actor: str,
    stage: str = "",
    reason_code: str = "workflow_progress",
    at: datetime | None = None,
) -> dict[str, Any]:
    current = runs.find_one(
        {
            "_id": required_identifier(run_id, "run_id"),
            "team_id": required_identifier(team_id, "team_id"),
        }
    )
    if current is None:
        raise RunWorkspaceError("Run Workspace was not found", status_code=404)
    source, destination = validate_transition(current.get("status"), target_status)
    now = utc_datetime(at)
    transition = {
        "from": source,
        "to": destination,
        "actor_id": f"system:{required_identifier(system_actor, 'system_actor')}",
        "reason_code": str(reason_code or "workflow_progress")[:100],
        "at": now,
    }
    updates: dict[str, Any] = {
        "status": destination,
        "stage": str(stage or destination)[:100],
        "updated_at": now,
        "last_transition": transition,
    }
    if destination in {"published", "cancelled", "archived"}:
        updates["completed_at"] = now
    result = runs.find_one_and_update(
        {
            "_id": current["_id"],
            "team_id": current["team_id"],
            "status": source,
        },
        {"$set": updates},
        return_document=ReturnDocument.AFTER,
    )
    if result is None:
        raise RunWorkspaceError(
            "Run Workspace changed while workflow progress was being applied",
            status_code=409,
        )
    return result


def add_run_data_item(
    run_id: str,
    *,
    team_id: str,
    actor_id: str = "",
    agent_id: str = "",
    item_type: str,
    schema_id_value: str,
    schema_version_value: int,
    payload: Any,
    status: str = "staged",
    classification: str = "internal",
    source: dict[str, Any] | None = None,
    lineage_item_ids: list[str] | None = None,
    at: datetime | None = None,
) -> dict[str, Any]:
    run = get_workspace_run(
        run_id,
        team_id=team_id,
        actor_id=actor_id,
        agent_id=agent_id,
    )
    if run.get("status") not in _WRITABLE_RUN_STATUSES:
        raise RunWorkspaceError(
            "Run Workspace no longer accepts structured data", status_code=409
        )
    kind = workflow_type(item_type)
    item_status = normalized_choice(status, DATA_STATUSES, "status")
    if item_status != "staged":
        raise RunWorkspaceError(
            "New structured data must start in staged status"
        )
    data_classification = normalized_choice(
        classification, DATA_CLASSIFICATIONS, "classification"
    )
    safe_source = dict(source or {})
    canonical_json(safe_source, max_bytes=MAX_METADATA_BYTES, label="Source metadata")
    canonical_json(payload)
    created_at = utc_datetime(at)
    document = {
        "_id": str(uuid.uuid4()),
        "run_id": run["_id"],
        "team_id": run["team_id"],
        "item_type": kind,
        "schema_id": schema_id(schema_id_value),
        "schema_version": schema_version(schema_version_value),
        "payload": payload,
        "checksum": payload_checksum(payload),
        "status": item_status,
        "classification": data_classification,
        "source": safe_source,
        "lineage_item_ids": normalized_lineage_ids(lineage_item_ids),
        "retention_class": "temporary",
        "created_by": str(actor_id or agent_id),
        "created_at": created_at,
        "updated_at": created_at,
        "expires_at": run.get("expires_at"),
    }
    data_items.insert_one(document)
    return document


def get_run_data_item(
    item_id: str,
    *,
    run_id: str,
    team_id: str,
    actor_id: str = "",
    agent_id: str = "",
) -> dict[str, Any]:
    run = get_workspace_run(
        run_id,
        team_id=team_id,
        actor_id=actor_id,
        agent_id=agent_id,
    )
    document = data_items.find_one(
        {
            "_id": required_identifier(item_id, "item_id"),
            "run_id": run["_id"],
            "team_id": run["team_id"],
        }
    )
    if document is None:
        raise RunWorkspaceError("Structured data was not found", status_code=404)
    return document


def get_run_data_item_by_workflow_task(
    workflow_task_id: str,
    *,
    run_id: str,
    team_id: str,
    actor_id: str = "",
    agent_id: str = "",
) -> dict[str, Any] | None:
    run = get_workspace_run(
        run_id,
        team_id=team_id,
        actor_id=actor_id,
        agent_id=agent_id,
    )
    return data_items.find_one(
        {
            "run_id": run["_id"],
            "team_id": run["team_id"],
            "source.workflow_task_id": required_identifier(
                workflow_task_id, "workflow_task_id"
            ),
        }
    )


def list_run_data_items(
    run_id: str,
    *,
    team_id: str,
    actor_id: str = "",
    agent_id: str = "",
) -> list[dict[str, Any]]:
    run = get_workspace_run(
        run_id,
        team_id=team_id,
        actor_id=actor_id,
        agent_id=agent_id,
    )
    return list(
        data_items.find(
            {"run_id": run["_id"], "team_id": run["team_id"]}
        ).sort("created_at", 1)
    )


def set_run_data_item_validation(
    item_id: str,
    *,
    run_id: str,
    team_id: str,
    actor_id: str = "",
    agent_id: str = "",
    target_status: str,
    validation_code: str = "",
    at: datetime | None = None,
) -> dict[str, Any]:
    run = get_workspace_run(
        run_id,
        team_id=team_id,
        actor_id=actor_id,
        agent_id=agent_id,
    )
    if run.get("status") not in _WRITABLE_RUN_STATUSES:
        raise RunWorkspaceError(
            "Run Workspace no longer accepts validation results", status_code=409
        )
    destination = normalized_choice(target_status, DATA_STATUSES, "target_status")
    if destination not in {"validated", "rejected"}:
        raise RunWorkspaceError(
            "Structured data can transition only from staged to validated or rejected"
        )
    now = utc_datetime(at)
    result = data_items.find_one_and_update(
        {
            "_id": required_identifier(item_id, "item_id"),
            "run_id": run["_id"],
            "team_id": run["team_id"],
            "status": "staged",
        },
        {
            "$set": {
                "status": destination,
                "validation_code": str(validation_code or "")[:100],
                "validated_by": str(actor_id or agent_id),
                "validated_at": now,
                "updated_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if result is None:
        raise RunWorkspaceError(
            "Structured data was not found or was already validated",
            status_code=409,
        )
    return result


def register_run_artifact(
    run_id: str,
    *,
    team_id: str,
    actor_id: str = "",
    agent_id: str = "",
    artifact_type: str,
    direction: str,
    storage_backend: str,
    object_key: str,
    filename: str,
    content_type: str,
    size: int,
    sha256: str,
    lineage_item_ids: list[str] | None = None,
    classification: str = "internal",
    artifact_id_value: str = "",
    at: datetime | None = None,
) -> dict[str, Any]:
    run = get_workspace_run(
        run_id,
        team_id=team_id,
        actor_id=actor_id,
        agent_id=agent_id,
    )
    if run.get("status") not in _WRITABLE_RUN_STATUSES:
        raise RunWorkspaceError(
            "Run Workspace no longer accepts artifacts", status_code=409
        )
    try:
        byte_size = int(size)
    except (TypeError, ValueError) as error:
        raise RunWorkspaceError("Artifact size must be a positive integer") from error
    if byte_size < 1:
        raise RunWorkspaceError("Artifact size must be a positive integer")
    digest = str(sha256 or "").strip().lower()
    if not _SHA256.fullmatch(digest):
        raise RunWorkspaceError("Artifact sha256 must contain 64 hexadecimal characters")
    if artifact_id_value:
        try:
            artifact_id = str(uuid.UUID(str(artifact_id_value)))
        except (TypeError, ValueError, AttributeError) as error:
            raise RunWorkspaceError("artifact_id must be a UUID") from error
    else:
        artifact_id = str(uuid.uuid4())
    created_at = utc_datetime(at)
    document = {
        "_id": artifact_id,
        "run_id": run["_id"],
        "team_id": run["team_id"],
        "artifact_type": workflow_type(artifact_type),
        "direction": normalized_choice(direction, ARTIFACT_DIRECTIONS, "direction"),
        "storage_backend": required_identifier(storage_backend, "storage_backend", max_length=64),
        "object_key": required_identifier(object_key, "object_key", max_length=1024),
        "filename": required_identifier(filename, "filename", max_length=255),
        "content_type": required_identifier(content_type, "content_type", max_length=255),
        "size": byte_size,
        "sha256": digest,
        "classification": normalized_choice(
            classification, DATA_CLASSIFICATIONS, "classification"
        ),
        "lineage_item_ids": normalized_lineage_ids(lineage_item_ids),
        "retention_class": "temporary",
        "created_by": str(actor_id or agent_id),
        "created_at": created_at,
        "updated_at": created_at,
        "expires_at": run.get("expires_at"),
    }
    artifacts.insert_one(document)
    return document


def get_run_artifact(
    artifact_id: str,
    *,
    run_id: str,
    team_id: str,
    actor_id: str = "",
    agent_id: str = "",
) -> dict[str, Any]:
    run = get_workspace_run(
        run_id,
        team_id=team_id,
        actor_id=actor_id,
        agent_id=agent_id,
    )
    document = artifacts.find_one(
        {
            "_id": required_identifier(artifact_id, "artifact_id"),
            "run_id": run["_id"],
            "team_id": run["team_id"],
        }
    )
    if document is None:
        raise RunWorkspaceError("Run artifact was not found", status_code=404)
    return document


def list_run_artifacts(
    run_id: str,
    *,
    team_id: str,
    actor_id: str = "",
    agent_id: str = "",
) -> list[dict[str, Any]]:
    run = get_workspace_run(
        run_id,
        team_id=team_id,
        actor_id=actor_id,
        agent_id=agent_id,
    )
    return list(
        artifacts.find(
            {
                "run_id": run["_id"],
                "team_id": run["team_id"],
            }
        ).sort("created_at", 1)
    )


def find_run_artifact_by_type_and_lineage(
    run_id: str,
    *,
    team_id: str,
    actor_id: str = "",
    agent_id: str = "",
    artifact_type: str,
    lineage_item_ids: list[str],
) -> dict[str, Any] | None:
    run = get_workspace_run(
        run_id,
        team_id=team_id,
        actor_id=actor_id,
        agent_id=agent_id,
    )
    return artifacts.find_one(
        {
            "run_id": run["_id"],
            "team_id": run["team_id"],
            "artifact_type": workflow_type(artifact_type),
            "lineage_item_ids": normalized_lineage_ids(lineage_item_ids),
        }
    )


def retain_workspace_resources(
    run_id: str, *, team_id: str, actor_id: str, at: datetime | None = None
) -> dict[str, int]:
    run = get_workspace_run(run_id, team_id=team_id, actor_id=actor_id)
    if run.get("status") not in {"approved", "published"}:
        raise RunWorkspaceError(
            "Only an approved Run Workspace can retain resources", status_code=409
        )
    now = utc_datetime(at)
    item_result = data_items.update_many(
        {"run_id": run["_id"], "team_id": run["team_id"]},
        {
            "$set": {
                "retention_class": "retained",
                "expires_at": None,
                "updated_at": now,
            }
        },
    )
    artifact_result = artifacts.update_many(
        {"run_id": run["_id"], "team_id": run["team_id"]},
        {
            "$set": {
                "retention_class": "retained",
                "expires_at": None,
                "updated_at": now,
            }
        },
    )
    runs.update_one(
        {"_id": run["_id"], "team_id": run["team_id"]},
        {
            "$set": {
                "retention_class": "retained",
                "expires_at": None,
                "updated_at": now,
            }
        },
    )
    return {
        "data_items": int(item_result.modified_count),
        "artifacts": int(artifact_result.modified_count),
    }


def serialize_workspace_run(document: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(document.get("_id") or ""),
        "team_id": str(document.get("team_id") or ""),
        "owner_id": str(document.get("owner_id") or ""),
        "workflow_type": str(document.get("workflow_type") or ""),
        "as_of": document.get("as_of"),
        "status": str(document.get("status") or ""),
        "stage": str(document.get("stage") or ""),
        "retention_class": normalized_choice(
            document.get("retention_class") or "temporary",
            RETENTION_CLASSES,
            "retention_class",
        ),
        "created_at": document.get("created_at"),
        "updated_at": document.get("updated_at"),
        "completed_at": document.get("completed_at"),
        "expires_at": document.get("expires_at"),
        "metadata": dict(document.get("metadata") or {}),
        "reviewer_user_ids": list(document.get("reviewer_user_ids") or []),
        "review": dict(document.get("review") or {}) or None,
    }


def serialize_run_data_item(
    document: dict[str, Any], *, include_payload: bool = False
) -> dict[str, Any]:
    result = {
        "id": str(document.get("_id") or ""),
        "run_id": str(document.get("run_id") or ""),
        "item_type": str(document.get("item_type") or ""),
        "schema_id": str(document.get("schema_id") or ""),
        "schema_version": int(document.get("schema_version") or 0),
        "checksum": str(document.get("checksum") or ""),
        "status": str(document.get("status") or ""),
        "classification": str(document.get("classification") or ""),
        "source": dict(document.get("source") or {}),
        "lineage_item_ids": list(document.get("lineage_item_ids") or []),
        "retention_class": str(document.get("retention_class") or ""),
        "created_at": document.get("created_at"),
        "expires_at": document.get("expires_at"),
    }
    if include_payload:
        result["payload"] = document.get("payload")
    return result


def serialize_run_artifact(document: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(document.get("_id") or ""),
        "run_id": str(document.get("run_id") or ""),
        "artifact_type": str(document.get("artifact_type") or ""),
        "direction": str(document.get("direction") or ""),
        "filename": str(document.get("filename") or ""),
        "content_type": str(document.get("content_type") or ""),
        "size": int(document.get("size") or 0),
        "sha256": str(document.get("sha256") or ""),
        "classification": str(document.get("classification") or ""),
        "lineage_item_ids": list(document.get("lineage_item_ids") or []),
        "retention_class": str(document.get("retention_class") or ""),
        "created_at": document.get("created_at"),
        "expires_at": document.get("expires_at"),
    }
