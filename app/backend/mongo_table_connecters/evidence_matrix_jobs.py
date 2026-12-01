from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from pymongo import ReturnDocument

from core.provider_secrets import decrypt_secret, encrypt_secret
from mongo_table_connecters.mongo_connector import get_database

LEASE_DURATION = timedelta(minutes=5)
DEFAULT_RETENTION_HOURS = 24
MAX_RETENTION_HOURS = 168
MAX_ATTEMPTS = 3

collection = get_database()["evidence_matrix_jobs"]


class EvidenceMatrixJobError(ValueError):
    def __init__(self, message: str, *, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _retention_hours() -> int:
    try:
        value = int(os.getenv("EVIDENCE_MATRIX_JOB_RETENTION_HOURS", str(DEFAULT_RETENTION_HOURS)))
    except ValueError:
        value = DEFAULT_RETENTION_HOURS
    return max(1, min(value, MAX_RETENTION_HOURS))


def ensure_evidence_matrix_job_indexes() -> None:
    collection.create_index([("owner_id", 1), ("created_at", -1)])
    collection.create_index([("status", 1), ("lease_expires_at", 1), ("updated_at", 1)])
    collection.create_index("expires_at", expireAfterSeconds=0)


def create_evidence_matrix_job(
    *,
    owner_id: str,
    mode: str,
    conversation_id: str,
    request_payload: dict[str, Any],
    auth_claims: dict[str, Any],
) -> dict[str, Any]:
    if mode not in {"ask", "chat"}:
        raise EvidenceMatrixJobError("Evidence Matrix mode is invalid")
    now = _now()
    document = {
        "_id": str(uuid.uuid4()),
        "owner_id": str(owner_id),
        "mode": mode,
        "conversation_id": str(conversation_id),
        "request_ciphertext": encrypt_secret(
            json.dumps(request_payload, ensure_ascii=False, separators=(",", ":"))
        ),
        "claims_ciphertext": encrypt_secret(
            json.dumps(auth_claims, ensure_ascii=False, separators=(",", ":"), default=str)
        ),
        "result_ciphertext": None,
        "status": "queued",
        "stage": "queued",
        "progress_percent": 0,
        "attempt": 0,
        "worker_id": None,
        "lease_expires_at": None,
        "error": None,
        "created_at": now,
        "updated_at": now,
        "started_at": None,
        "completed_at": None,
        "expires_at": now + timedelta(hours=_retention_hours()),
    }
    collection.insert_one(document)
    return document


def get_evidence_matrix_job(job_id: str, *, owner_id: str | None = None) -> dict[str, Any] | None:
    query: dict[str, Any] = {"_id": str(job_id)}
    if owner_id is not None:
        query["owner_id"] = str(owner_id)
    return collection.find_one(query)


def decrypt_evidence_matrix_job_input(document: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    request_value = decrypt_secret(document.get("request_ciphertext"))
    claims_value = decrypt_secret(document.get("claims_ciphertext"))
    if not request_value or not claims_value:
        raise EvidenceMatrixJobError("Evidence Matrix job input is unavailable", status_code=409)
    request_payload = json.loads(request_value)
    auth_claims = json.loads(claims_value)
    if not isinstance(request_payload, dict) or not isinstance(auth_claims, dict):
        raise EvidenceMatrixJobError("Evidence Matrix job input is invalid", status_code=409)
    return request_payload, auth_claims


def serialize_evidence_matrix_job(
    document: dict[str, Any], *, include_result: bool = True
) -> dict[str, Any]:
    result = None
    if include_result and document.get("status") == "succeeded":
        raw_result = decrypt_secret(document.get("result_ciphertext"))
        if raw_result:
            result = json.loads(raw_result)
    return {
        "id": str(document.get("_id") or ""),
        "mode": str(document.get("mode") or ""),
        "conversation_id": str(document.get("conversation_id") or ""),
        "status": str(document.get("status") or ""),
        "stage": str(document.get("stage") or ""),
        "progress_percent": int(document.get("progress_percent") or 0),
        "attempt": int(document.get("attempt") or 0),
        "created_at": document.get("created_at"),
        "updated_at": document.get("updated_at"),
        "completed_at": document.get("completed_at"),
        "expires_at": document.get("expires_at"),
        "result": result,
        "error": document.get("error") if document.get("status") == "failed" else None,
    }


def claim_evidence_matrix_job(job_id: str, worker_id: str, *, at: datetime | None = None) -> dict[str, Any] | None:
    now = at or _now()
    return collection.find_one_and_update(
        {
            "_id": str(job_id),
            "attempt": {"$lt": MAX_ATTEMPTS},
            "$or": [
                {"status": "queued", "worker_id": {"$in": [None, ""]}},
                {"status": "running", "lease_expires_at": {"$lte": now}},
            ],
        },
        {
            "$set": {
                "status": "running",
                "stage": "preparing",
                "progress_percent": 10,
                "worker_id": str(worker_id),
                "lease_expires_at": now + LEASE_DURATION,
                "started_at": now,
                "updated_at": now,
                "error": None,
            },
            "$inc": {"attempt": 1},
        },
        return_document=ReturnDocument.AFTER,
    )


def heartbeat_evidence_matrix_job(job_id: str, worker_id: str) -> bool:
    now = _now()
    result = collection.update_one(
        {"_id": str(job_id), "status": "running", "worker_id": str(worker_id)},
        {"$set": {"lease_expires_at": now + LEASE_DURATION, "updated_at": now}},
    )
    return bool(result.modified_count)


def update_evidence_matrix_job_progress(
    job_id: str, worker_id: str, *, stage: str, progress_percent: int
) -> bool:
    now = _now()
    result = collection.update_one(
        {"_id": str(job_id), "status": "running", "worker_id": str(worker_id)},
        {
            "$set": {
                "stage": str(stage)[:80],
                "progress_percent": max(0, min(int(progress_percent), 99)),
                "updated_at": now,
                "lease_expires_at": now + LEASE_DURATION,
            }
        },
    )
    return bool(result.modified_count)


def release_evidence_matrix_job(job_id: str, worker_id: str) -> None:
    now = _now()
    collection.update_one(
        {"_id": str(job_id), "status": "running", "worker_id": str(worker_id)},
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


def complete_evidence_matrix_job(
    job_id: str,
    worker_id: str,
    *,
    result: dict[str, Any] | None = None,
    error: Exception | str | None = None,
) -> dict[str, Any] | None:
    now = _now()
    succeeded = result is not None and error is None
    safe_error = None
    if not succeeded:
        safe_error = {
            "code": type(error).__name__ if isinstance(error, Exception) else "EvaluationError",
            "message": "Evidence Matrix evaluation failed",
        }
    return collection.find_one_and_update(
        {"_id": str(job_id), "status": "running", "worker_id": str(worker_id)},
        {
            "$set": {
                "status": "succeeded" if succeeded else "failed",
                "stage": "completed" if succeeded else "failed",
                "progress_percent": 100 if succeeded else 0,
                "worker_id": None,
                "lease_expires_at": None,
                "result_ciphertext": (
                    encrypt_secret(json.dumps(result, ensure_ascii=False, separators=(",", ":"), default=str))
                    if succeeded
                    else None
                ),
                "error": safe_error,
                "updated_at": now,
                "completed_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )


def retry_evidence_matrix_job(job_id: str, owner_id: str) -> dict[str, Any] | None:
    now = _now()
    return collection.find_one_and_update(
        {
            "_id": str(job_id),
            "owner_id": str(owner_id),
            "status": "failed",
            "attempt": {"$lt": MAX_ATTEMPTS},
            "expires_at": {"$gt": now},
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


def list_recoverable_evidence_matrix_jobs(
    *, at: datetime | None = None, limit: int = 20
) -> list[dict[str, Any]]:
    now = at or _now()
    return list(
        collection.find(
            {
                "attempt": {"$lt": MAX_ATTEMPTS},
                "expires_at": {"$gt": now},
                "$or": [
                    {"status": "queued", "worker_id": {"$in": [None, ""]}},
                    {"status": "running", "lease_expires_at": {"$lte": now}},
                ],
            }
        )
        .sort("updated_at", 1)
        .limit(max(1, min(int(limit), 100)))
    )


def delete_conversation_evidence_matrix_jobs(*, owner_id: str, conversation_id: str) -> int:
    result = collection.delete_many(
        {"owner_id": str(owner_id), "conversation_id": str(conversation_id)}
    )
    return int(result.deleted_count)
