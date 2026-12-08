from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime, timedelta, timezone
from typing import Any


DEFAULT_RETENTION_DAYS = 30
MAX_RETENTION_DAYS = 3650
MAX_PAYLOAD_BYTES = 1024 * 1024
MAX_METADATA_BYTES = 64 * 1024
MAX_JSON_DEPTH = 12
MAX_COLLECTION_ITEMS = 10_000

RUN_STATUSES = frozenset(
    {
        "created",
        "collecting",
        "validating",
        "processing",
        "awaiting_review",
        "rejected",
        "approved",
        "published",
        "failed",
        "cancelled",
        "expired",
        "archived",
    }
)
RUN_TRANSITIONS: dict[str, frozenset[str]] = {
    "created": frozenset({"collecting", "cancelled", "failed"}),
    "collecting": frozenset({"validating", "cancelled", "failed"}),
    "validating": frozenset({"processing", "cancelled", "failed"}),
    "processing": frozenset({"awaiting_review", "cancelled", "failed"}),
    "awaiting_review": frozenset({"approved", "rejected", "cancelled", "failed"}),
    "rejected": frozenset({"processing", "cancelled"}),
    "approved": frozenset({"published", "archived"}),
    "published": frozenset({"archived"}),
    "failed": frozenset({"collecting", "validating", "processing", "cancelled"}),
    "cancelled": frozenset(),
    "expired": frozenset(),
    "archived": frozenset(),
}
DATA_STATUSES = frozenset({"staged", "validated", "rejected"})
DATA_CLASSIFICATIONS = frozenset({"public", "internal", "confidential", "restricted"})
RETENTION_CLASSES = frozenset({"temporary", "retained"})
ARTIFACT_DIRECTIONS = frozenset({"input", "intermediate", "output"})

_TYPE_NAME = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_SCHEMA_NAME = re.compile(r"^[a-z][a-z0-9_.-]{1,127}$")


class RunWorkspaceError(ValueError):
    def __init__(self, message: str, *, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def required_identifier(value: object, label: str, *, max_length: int = 256) -> str:
    normalized = str(value or "").strip()
    if (
        not normalized
        or len(normalized) > max_length
        or any(ord(character) < 32 for character in normalized)
    ):
        raise RunWorkspaceError(
            f"{label} must be a non-empty identifier of at most {max_length} characters"
        )
    return normalized


def workflow_type(value: object) -> str:
    normalized = str(value or "").strip().lower()
    if not _TYPE_NAME.fullmatch(normalized):
        raise RunWorkspaceError(
            "workflow_type must use 2-64 lowercase letters, numbers, or underscores"
        )
    return normalized


def schema_id(value: object) -> str:
    normalized = str(value or "").strip().lower()
    if not _SCHEMA_NAME.fullmatch(normalized):
        raise RunWorkspaceError(
            "schema_id must use 2-128 lowercase letters, numbers, dots, dashes, or underscores"
        )
    return normalized


def schema_version(value: object) -> int:
    try:
        normalized = int(value)
    except (TypeError, ValueError) as error:
        raise RunWorkspaceError("schema_version must be a positive integer") from error
    if normalized < 1 or normalized > 1_000_000:
        raise RunWorkspaceError("schema_version must be between 1 and 1000000")
    return normalized


def utc_datetime(value: datetime | None = None, *, label: str = "timestamp") -> datetime:
    normalized = value or datetime.now(timezone.utc)
    if not isinstance(normalized, datetime) or normalized.tzinfo is None:
        raise RunWorkspaceError(f"{label} must include a timezone")
    return normalized.astimezone(timezone.utc)


def retention_days(value: object | None) -> int:
    if value is None:
        return DEFAULT_RETENTION_DAYS
    try:
        normalized = int(value)
    except (TypeError, ValueError) as error:
        raise RunWorkspaceError("retention_days must be an integer") from error
    if normalized < 1 or normalized > MAX_RETENTION_DAYS:
        raise RunWorkspaceError(
            f"retention_days must be between 1 and {MAX_RETENTION_DAYS}"
        )
    return normalized


def expires_at(created_at: datetime, days: int) -> datetime:
    return utc_datetime(created_at, label="created_at") + timedelta(
        days=retention_days(days)
    )


def validate_transition(current: object, target: object) -> tuple[str, str]:
    source = str(current or "").strip().lower()
    destination = str(target or "").strip().lower()
    if source not in RUN_STATUSES or destination not in RUN_STATUSES:
        raise RunWorkspaceError("Run status is invalid")
    if destination not in RUN_TRANSITIONS.get(source, frozenset()):
        raise RunWorkspaceError(
            f"Run cannot transition from {source} to {destination}", status_code=409
        )
    return source, destination


def _validate_json_value(value: Any, *, depth: int = 0) -> None:
    if depth > MAX_JSON_DEPTH:
        raise RunWorkspaceError(
            f"Structured data must not exceed {MAX_JSON_DEPTH} levels"
        )
    if value is None or isinstance(value, (bool, int, str)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise RunWorkspaceError("Structured data cannot contain NaN or Infinity")
        return
    if isinstance(value, list):
        if len(value) > MAX_COLLECTION_ITEMS:
            raise RunWorkspaceError("Structured data contains too many list items")
        for item in value:
            _validate_json_value(item, depth=depth + 1)
        return
    if isinstance(value, dict):
        if len(value) > MAX_COLLECTION_ITEMS:
            raise RunWorkspaceError("Structured data contains too many object fields")
        for key, item in value.items():
            if not isinstance(key, str) or not key or len(key) > 128:
                raise RunWorkspaceError(
                    "Structured data keys must contain 1-128 characters"
                )
            _validate_json_value(item, depth=depth + 1)
        return
    raise RunWorkspaceError(
        "Structured data must contain only JSON-compatible values"
    )


def canonical_json(
    value: Any, *, max_bytes: int = MAX_PAYLOAD_BYTES, label: str = "Structured data"
) -> str:
    _validate_json_value(value)
    serialized = json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    )
    if len(serialized.encode("utf-8")) > max_bytes:
        raise RunWorkspaceError(f"{label} must not exceed {max_bytes} bytes")
    return serialized


def payload_checksum(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def normalized_choice(value: object, choices: frozenset[str], label: str) -> str:
    normalized = str(value or "").strip().lower()
    if normalized not in choices:
        raise RunWorkspaceError(
            f"{label} must be one of: {', '.join(sorted(choices))}"
        )
    return normalized


def normalized_lineage_ids(values: object) -> list[str]:
    if values is None:
        return []
    if not isinstance(values, list) or len(values) > 100:
        raise RunWorkspaceError("lineage_item_ids must be a list of at most 100 IDs")
    result: list[str] = []
    for value in values:
        identifier = required_identifier(value, "lineage item ID")
        if identifier not in result:
            result.append(identifier)
    return result
