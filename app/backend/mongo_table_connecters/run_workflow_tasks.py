from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from pymongo import ReturnDocument

from core.run_workspace import (
    RunWorkspaceError,
    canonical_json,
    required_identifier,
    schema_id,
    schema_version,
    utc_datetime,
    workflow_type,
)
from mongo_table_connecters.mongo_connector import get_database
from mongo_table_connecters.run_workspace import get_workspace_run

TASK_PHASES = ("collecting", "validating", "processing")
TASK_STATUSES = frozenset(
    {"blocked", "queued", "running", "succeeded", "failed", "cancelled"}
)
DEFAULT_MAX_ATTEMPTS = 3
MAX_TASKS_PER_RUN = 100
MAX_REFERENCES_PER_TASK = 100
MAX_TASK_INSTRUCTION_CHARACTERS = 2_000
LEASE_DURATION = timedelta(minutes=5)

collection = get_database()["run_workflow_tasks"]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def ensure_run_workflow_task_indexes() -> None:
    collection.create_index(
        [("run_id", 1), ("task_key", 1)],
        unique=True,
        name="run_workflow_task_key",
    )
    collection.create_index(
        [("status", 1), ("lease_expires_at", 1), ("created_at", 1)],
        name="run_workflow_task_recovery",
    )
    collection.create_index(
        [("team_id", 1), ("run_id", 1), ("phase", 1), ("created_at", 1)],
        name="run_workflow_task_timeline",
    )
    collection.create_index("expires_at", expireAfterSeconds=0)


def _normalize_references(values: object, label: str) -> list[str]:
    if values is None:
        return []
    if not isinstance(values, list) or len(values) > MAX_REFERENCES_PER_TASK:
        raise RunWorkspaceError(
            f"{label} must be a list of at most {MAX_REFERENCES_PER_TASK} IDs"
        )
    result: list[str] = []
    for value in values:
        reference = required_identifier(value, label.rstrip("s"))
        if reference not in result:
            result.append(reference)
    return result


def _normalize_task_spec(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise RunWorkspaceError("Workflow task definitions must be objects")
    task_key = workflow_type(value.get("task_key"))
    task_type = workflow_type(value.get("task_type"))
    phase = str(value.get("phase") or "").strip().lower()
    if phase not in TASK_PHASES:
        raise RunWorkspaceError(
            f"Workflow task phase must be one of: {', '.join(TASK_PHASES)}"
        )
    depends_on = _normalize_references(
        value.get("depends_on_task_keys"),
        "depends_on_task_keys",
    )
    if task_key in depends_on:
        raise RunWorkspaceError("Workflow task cannot depend on itself")
    try:
        max_attempts = int(value.get("max_attempts") or DEFAULT_MAX_ATTEMPTS)
    except (TypeError, ValueError) as error:
        raise RunWorkspaceError("max_attempts must be an integer") from error
    if max_attempts < 1 or max_attempts > 10:
        raise RunWorkspaceError("max_attempts must be between 1 and 10")
    expected_schema_id = str(value.get("expected_schema_id") or "").strip()
    expected_schema_version = value.get("expected_schema_version")
    if bool(expected_schema_id) != (expected_schema_version is not None):
        raise RunWorkspaceError(
            "Expected output schema ID and version must be configured together"
        )
    normalized_schema_id = (
        schema_id(expected_schema_id) if expected_schema_id else ""
    )
    normalized_schema_version = (
        schema_version(expected_schema_version) if expected_schema_id else None
    )
    instruction = str(value.get("instruction") or "").strip()
    if len(instruction) > MAX_TASK_INSTRUCTION_CHARACTERS:
        raise RunWorkspaceError(
            "Workflow task instruction must not exceed "
            f"{MAX_TASK_INSTRUCTION_CHARACTERS} characters"
        )
    return {
        "task_key": task_key,
        "task_type": task_type,
        "phase": phase,
        "instruction": instruction,
        "depends_on_task_keys": depends_on,
        "assigned_agent_id": (
            required_identifier(value.get("assigned_agent_id"), "assigned_agent_id")
            if value.get("assigned_agent_id")
            else ""
        ),
        "input_item_ids": _normalize_references(
            value.get("input_item_ids"), "input_item_ids"
        ),
        "input_artifact_ids": _normalize_references(
            value.get("input_artifact_ids"), "input_artifact_ids"
        ),
        "expected_schema_id": normalized_schema_id,
        "expected_schema_version": normalized_schema_version,
        "max_attempts": max_attempts,
    }


def _validate_task_graph(specifications: list[dict[str, Any]]) -> None:
    by_key = {item["task_key"]: item for item in specifications}
    if len(by_key) != len(specifications):
        raise RunWorkspaceError("Workflow task keys must be unique")
    phase_positions = {phase: index for index, phase in enumerate(TASK_PHASES)}
    for item in specifications:
        for dependency in item["depends_on_task_keys"]:
            if dependency not in by_key:
                raise RunWorkspaceError(
                    f"Workflow task dependency was not found: {dependency}"
                )
            if phase_positions[by_key[dependency]["phase"]] > phase_positions[item["phase"]]:
                raise RunWorkspaceError(
                    "Workflow task cannot depend on a later phase"
                )

    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(task_key: str) -> None:
        if task_key in visiting:
            raise RunWorkspaceError("Workflow task dependencies contain a cycle")
        if task_key in visited:
            return
        visiting.add(task_key)
        for dependency in by_key[task_key]["depends_on_task_keys"]:
            visit(dependency)
        visiting.remove(task_key)
        visited.add(task_key)

    for task_key in by_key:
        visit(task_key)


def _task_fingerprint(specification: dict[str, Any]) -> str:
    return hashlib.sha256(
        canonical_json(specification).encode("utf-8")
    ).hexdigest()


def create_run_workflow_tasks(
    run_id: str,
    *,
    team_id: str,
    actor_id: str,
    task_definitions: list[dict[str, Any]],
    at: datetime | None = None,
) -> list[dict[str, Any]]:
    run = get_workspace_run(run_id, team_id=team_id, actor_id=actor_id)
    if run.get("status") not in {"created", "collecting"}:
        raise RunWorkspaceError(
            "Workflow tasks can be planned only before processing begins",
            status_code=409,
        )
    if (
        not isinstance(task_definitions, list)
        or not task_definitions
        or len(task_definitions) > MAX_TASKS_PER_RUN
    ):
        raise RunWorkspaceError(
            f"Workflow plan must contain 1-{MAX_TASKS_PER_RUN} tasks"
        )
    specifications = [_normalize_task_spec(value) for value in task_definitions]
    _validate_task_graph(specifications)
    now = utc_datetime(at)
    documents: list[dict[str, Any]] = []
    for order, specification in enumerate(specifications):
        document = {
            "_id": str(uuid.uuid4()),
            "run_id": run["_id"],
            "team_id": run["team_id"],
            **specification,
            "task_order": order,
            "request_fingerprint": _task_fingerprint(specification),
            "status": "blocked",
            "stage": "planned",
            "progress_percent": 0,
            "attempt": 0,
            "worker_id": None,
            "lease_expires_at": None,
            "output_item_ids": [],
            "output_artifact_ids": [],
            "error": None,
            "created_by": required_identifier(actor_id, "actor_id"),
            "created_at": now,
            "updated_at": now,
            "started_at": None,
            "completed_at": None,
            "expires_at": run.get("expires_at"),
        }
        documents.append(document)
    inserted_ids: list[str] = []
    try:
        for document in documents:
            collection.insert_one(document)
            inserted_ids.append(document["_id"])
    except Exception:
        if inserted_ids:
            collection.delete_many({"_id": {"$in": inserted_ids}})
        raise
    return documents


def list_run_workflow_tasks(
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
        collection.find(
            {"run_id": run["_id"], "team_id": run["team_id"]}
        ).sort("task_order", 1)
    )


def list_run_workflow_tasks_internal(
    run_id: str,
    *,
    team_id: str,
) -> list[dict[str, Any]]:
    return list(
        collection.find(
            {
                "run_id": required_identifier(run_id, "run_id"),
                "team_id": required_identifier(team_id, "team_id"),
            }
        ).sort("task_order", 1)
    )


def delete_planned_run_workflow_tasks(run_id: str, *, team_id: str) -> int:
    result = collection.delete_many(
        {
            "run_id": required_identifier(run_id, "run_id"),
            "team_id": required_identifier(team_id, "team_id"),
            "status": "blocked",
            "attempt": 0,
        }
    )
    return int(result.deleted_count)


def queue_ready_run_workflow_tasks(
    run_id: str,
    *,
    team_id: str,
    phase: str,
    at: datetime | None = None,
) -> list[str]:
    normalized_phase = str(phase or "").strip().lower()
    if normalized_phase not in TASK_PHASES:
        raise RunWorkspaceError("Workflow phase is invalid")
    now = utc_datetime(at)
    documents = list(
        collection.find(
            {
                "run_id": required_identifier(run_id, "run_id"),
                "team_id": required_identifier(team_id, "team_id"),
            }
        )
    )
    by_key = {str(item["task_key"]): item for item in documents}
    queued_ids: list[str] = []
    for item in documents:
        if item.get("phase") != normalized_phase or item.get("status") != "blocked":
            continue
        dependencies = [by_key.get(key) for key in item.get("depends_on_task_keys") or []]
        if any(dependency is None for dependency in dependencies):
            continue
        if not all(dependency.get("status") == "succeeded" for dependency in dependencies):
            continue
        result = collection.update_one(
            {"_id": item["_id"], "status": "blocked"},
            {
                "$set": {
                    "status": "queued",
                    "stage": "queued",
                    "updated_at": now,
                }
            },
        )
        if result.modified_count:
            queued_ids.append(str(item["_id"]))
    return queued_ids


def claim_run_workflow_task(
    task_id: str,
    worker_id: str,
    *,
    at: datetime | None = None,
) -> dict[str, Any] | None:
    now = utc_datetime(at)
    return collection.find_one_and_update(
        {
            "_id": required_identifier(task_id, "task_id"),
            "$or": [
                {"status": "queued", "worker_id": {"$in": [None, ""]}},
                {"status": "failed", "worker_id": {"$in": [None, ""]}},
                {"status": "running", "lease_expires_at": {"$lte": now}},
            ],
            "$expr": {"$lt": ["$attempt", "$max_attempts"]},
        },
        {
            "$set": {
                "status": "running",
                "stage": "running",
                "progress_percent": 1,
                "worker_id": required_identifier(worker_id, "worker_id"),
                "lease_expires_at": now + LEASE_DURATION,
                "started_at": now,
                "updated_at": now,
                "error": None,
            },
            "$inc": {"attempt": 1},
        },
        return_document=ReturnDocument.AFTER,
    )


def heartbeat_run_workflow_task(
    task_id: str,
    worker_id: str,
    *,
    stage: str = "",
    progress_percent: int | None = None,
    at: datetime | None = None,
) -> bool:
    now = utc_datetime(at)
    updates: dict[str, Any] = {
        "lease_expires_at": now + LEASE_DURATION,
        "updated_at": now,
    }
    if stage:
        updates["stage"] = str(stage)[:100]
    if progress_percent is not None:
        updates["progress_percent"] = max(1, min(int(progress_percent), 99))
    result = collection.update_one(
        {
            "_id": required_identifier(task_id, "task_id"),
            "status": "running",
            "worker_id": required_identifier(worker_id, "worker_id"),
        },
        {"$set": updates},
    )
    return bool(result.modified_count)


def release_run_workflow_task(
    task_id: str,
    worker_id: str,
    *,
    at: datetime | None = None,
) -> bool:
    now = utc_datetime(at)
    result = collection.update_one(
        {
            "_id": required_identifier(task_id, "task_id"),
            "status": "running",
            "worker_id": required_identifier(worker_id, "worker_id"),
        },
        {
            "$set": {
                "status": "queued",
                "stage": "queued",
                "progress_percent": 0,
                "worker_id": None,
                "lease_expires_at": None,
                "updated_at": now,
            }
        },
    )
    return bool(result.modified_count)


def complete_run_workflow_task(
    task_id: str,
    worker_id: str,
    *,
    output_item_ids: list[str] | None = None,
    output_artifact_ids: list[str] | None = None,
    error: Exception | str | None = None,
    at: datetime | None = None,
) -> dict[str, Any] | None:
    now = utc_datetime(at)
    succeeded = error is None
    safe_error = None
    if error is not None:
        safe_error = {
            "code": (
                error.__class__.__name__
                if isinstance(error, Exception)
                else "WorkflowTaskError"
            )[:100],
            "message": "Workflow task failed",
        }
    return collection.find_one_and_update(
        {
            "_id": required_identifier(task_id, "task_id"),
            "status": "running",
            "worker_id": required_identifier(worker_id, "worker_id"),
        },
        {
            "$set": {
                "status": "succeeded" if succeeded else "failed",
                "stage": "completed" if succeeded else "failed",
                "progress_percent": 100 if succeeded else 0,
                "worker_id": None,
                "lease_expires_at": None,
                "output_item_ids": _normalize_references(
                    output_item_ids, "output_item_ids"
                ),
                "output_artifact_ids": _normalize_references(
                    output_artifact_ids, "output_artifact_ids"
                ),
                "error": safe_error,
                "updated_at": now,
                "completed_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )


def retry_run_workflow_task(
    task_id: str,
    *,
    run_id: str,
    team_id: str,
    actor_id: str,
    at: datetime | None = None,
) -> dict[str, Any] | None:
    get_workspace_run(run_id, team_id=team_id, actor_id=actor_id)
    now = utc_datetime(at)
    return collection.find_one_and_update(
        {
            "_id": required_identifier(task_id, "task_id"),
            "run_id": required_identifier(run_id, "run_id"),
            "team_id": required_identifier(team_id, "team_id"),
            "status": "failed",
            "$expr": {"$lt": ["$attempt", "$max_attempts"]},
        },
        {
            "$set": {
                "status": "queued",
                "stage": "queued",
                "progress_percent": 0,
                "worker_id": None,
                "lease_expires_at": None,
                "error": None,
                "completed_at": None,
                "updated_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )


def list_recoverable_run_workflow_tasks(
    *,
    at: datetime | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    now = utc_datetime(at)
    return list(
        collection.find(
            {
                "$or": [
                    {"status": "queued"},
                    {"status": "failed"},
                    {"status": "running", "lease_expires_at": {"$lte": now}},
                ],
                "$expr": {"$lt": ["$attempt", "$max_attempts"]},
            }
        )
        .sort("created_at", 1)
        .limit(max(1, min(int(limit), 500)))
    )


def cancel_run_workflow_tasks(
    run_id: str,
    *,
    team_id: str,
    actor_id: str,
    at: datetime | None = None,
) -> int:
    get_workspace_run(run_id, team_id=team_id, actor_id=actor_id)
    now = utc_datetime(at)
    result = collection.update_many(
        {
            "run_id": required_identifier(run_id, "run_id"),
            "team_id": required_identifier(team_id, "team_id"),
            "status": {"$in": ["blocked", "queued", "running", "failed"]},
        },
        {
            "$set": {
                "status": "cancelled",
                "stage": "cancelled",
                "worker_id": None,
                "lease_expires_at": None,
                "updated_at": now,
                "completed_at": now,
            }
        },
    )
    return int(result.modified_count)


def serialize_run_workflow_task(document: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(document.get("_id") or ""),
        "run_id": str(document.get("run_id") or ""),
        "task_key": str(document.get("task_key") or ""),
        "task_type": str(document.get("task_type") or ""),
        "instruction": str(document.get("instruction") or ""),
        "phase": str(document.get("phase") or ""),
        "status": str(document.get("status") or ""),
        "stage": str(document.get("stage") or ""),
        "progress_percent": int(document.get("progress_percent") or 0),
        "attempt": int(document.get("attempt") or 0),
        "max_attempts": int(document.get("max_attempts") or 0),
        "assigned_agent_id": str(document.get("assigned_agent_id") or ""),
        "depends_on_task_keys": list(document.get("depends_on_task_keys") or []),
        "expected_schema_id": str(document.get("expected_schema_id") or ""),
        "expected_schema_version": document.get("expected_schema_version"),
        "output_item_ids": list(document.get("output_item_ids") or []),
        "output_artifact_ids": list(document.get("output_artifact_ids") or []),
        "error": document.get("error") if document.get("status") == "failed" else None,
        "created_at": document.get("created_at"),
        "updated_at": document.get("updated_at"),
        "started_at": document.get("started_at"),
        "completed_at": document.get("completed_at"),
    }
