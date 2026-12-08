from __future__ import annotations

import hashlib
import json
import math
import re
import uuid
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from urllib.parse import urlparse

import regex as bounded_regex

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
_SCHEMA_TYPES = frozenset({"object", "array", "string", "number", "integer", "boolean", "null"})
_SCHEMA_FORMATS = frozenset({"date-time", "date", "time", "uuid", "uri"})
_SCHEMA_PATTERN_TIMEOUT_SECONDS = 0.05
_SCHEMA_KEYWORDS = frozenset(
    {
        "type",
        "title",
        "description",
        "properties",
        "required",
        "additionalProperties",
        "items",
        "enum",
        "const",
        "minimum",
        "maximum",
        "minLength",
        "maxLength",
        "pattern",
        "format",
        "minItems",
        "maxItems",
    }
)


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


def validate_schema_definition(definition: object, *, depth: int = 0) -> dict[str, Any]:
    if not isinstance(definition, dict):
        raise RunWorkspaceError("Schema definition must be an object")
    if depth > MAX_JSON_DEPTH:
        raise RunWorkspaceError(f"Schema must not exceed {MAX_JSON_DEPTH} levels")
    unsupported = sorted(str(key) for key in definition if key not in _SCHEMA_KEYWORDS)
    if unsupported:
        raise RunWorkspaceError(
            f"Schema contains unsupported keyword: {unsupported[0]}"
        )
    schema_type = str(definition.get("type") or "").strip()
    if schema_type not in _SCHEMA_TYPES:
        raise RunWorkspaceError(
            f"Schema type must be one of: {', '.join(sorted(_SCHEMA_TYPES))}"
        )
    for label in ("title", "description"):
        if label in definition and (
            not isinstance(definition[label], str) or len(definition[label]) > 1000
        ):
            raise RunWorkspaceError(
                f"Schema {label} must be a string of at most 1000 characters"
            )
    if "enum" in definition:
        enum = definition["enum"]
        if not isinstance(enum, list) or not enum or len(enum) > 1000:
            raise RunWorkspaceError("Schema enum must contain 1-1000 values")
        canonical_json(enum, max_bytes=MAX_METADATA_BYTES, label="Schema enum")
    if "const" in definition:
        canonical_json(
            definition["const"],
            max_bytes=MAX_METADATA_BYTES,
            label="Schema const",
        )
    if schema_type == "object":
        properties = definition.get("properties", {})
        required = definition.get("required", [])
        additional = definition.get("additionalProperties", False)
        if not isinstance(properties, dict) or len(properties) > 1000:
            raise RunWorkspaceError(
                "Schema properties must be an object with at most 1000 fields"
            )
        if not isinstance(required, list) or any(
            not isinstance(item, str) for item in required
        ):
            raise RunWorkspaceError("Schema required must be a list of property names")
        if len(required) != len(set(required)) or any(
            item not in properties for item in required
        ):
            raise RunWorkspaceError(
                "Schema required contains duplicate or unknown properties"
            )
        if not isinstance(additional, bool):
            raise RunWorkspaceError("Schema additionalProperties must be true or false")
        for key, child in properties.items():
            if not isinstance(key, str) or not key or len(key) > 128:
                raise RunWorkspaceError(
                    "Schema property names must contain 1-128 characters"
                )
            validate_schema_definition(child, depth=depth + 1)
    elif any(key in definition for key in ("properties", "required", "additionalProperties")):
        raise RunWorkspaceError("Object schema keywords require type=object")
    if schema_type == "array":
        if "items" not in definition:
            raise RunWorkspaceError("Array schema requires items")
        validate_schema_definition(definition["items"], depth=depth + 1)
        _validate_schema_integer_bound(definition, "minItems", minimum=0)
        _validate_schema_integer_bound(definition, "maxItems", minimum=0)
        if int(definition.get("maxItems", 0)) > MAX_COLLECTION_ITEMS:
            raise RunWorkspaceError(
                f"Schema maxItems must not exceed {MAX_COLLECTION_ITEMS}"
            )
        if int(definition.get("minItems", 0)) > int(
            definition.get("maxItems", MAX_COLLECTION_ITEMS)
        ):
            raise RunWorkspaceError("Schema minItems must not exceed maxItems")
    elif any(key in definition for key in ("items", "minItems", "maxItems")):
        raise RunWorkspaceError("Array schema keywords require type=array")
    if schema_type == "string":
        _validate_schema_integer_bound(definition, "minLength", minimum=0)
        _validate_schema_integer_bound(definition, "maxLength", minimum=0)
        if int(definition.get("maxLength", 0)) > MAX_PAYLOAD_BYTES:
            raise RunWorkspaceError(
                f"Schema maxLength must not exceed {MAX_PAYLOAD_BYTES}"
            )
        if int(definition.get("minLength", 0)) > int(
            definition.get("maxLength", MAX_PAYLOAD_BYTES)
        ):
            raise RunWorkspaceError("Schema minLength must not exceed maxLength")
        if "pattern" in definition:
            pattern = definition["pattern"]
            if not isinstance(pattern, str) or len(pattern) > 500:
                raise RunWorkspaceError(
                    "Schema pattern must be a string of at most 500 characters"
                )
            try:
                bounded_regex.compile(pattern)
            except bounded_regex.error as error:
                raise RunWorkspaceError("Schema pattern is invalid") from error
        if "format" in definition:
            schema_format = definition["format"]
            if not isinstance(schema_format, str) or schema_format not in _SCHEMA_FORMATS:
                raise RunWorkspaceError(
                    "Schema format must be one of: "
                    f"{', '.join(sorted(_SCHEMA_FORMATS))}"
                )
    elif any(key in definition for key in ("minLength", "maxLength", "pattern", "format")):
        raise RunWorkspaceError("String schema keywords require type=string")
    if schema_type in {"number", "integer"}:
        for label in ("minimum", "maximum"):
            value = definition.get(label)
            if value is not None and (
                not _is_finite_number(value)
            ):
                raise RunWorkspaceError(f"Schema {label} must be a finite number")
        if definition.get("minimum") is not None and definition.get("maximum") is not None:
            if float(definition["minimum"]) > float(definition["maximum"]):
                raise RunWorkspaceError("Schema minimum must not exceed maximum")
    elif any(key in definition for key in ("minimum", "maximum")):
        raise RunWorkspaceError("Numeric schema keywords require type=number or type=integer")
    if "enum" in definition:
        encoded_values = [canonical_json(item) for item in definition["enum"]]
        if len(encoded_values) != len(set(encoded_values)):
            raise RunWorkspaceError("Schema enum values must be unique")
        if any(
            not _matches_schema_type(item, schema_type)
            for item in definition["enum"]
        ):
            raise RunWorkspaceError("Schema enum values must match the schema type")
    if "const" in definition and not _matches_schema_type(
        definition["const"], schema_type
    ):
        raise RunWorkspaceError("Schema const must match the schema type")
    canonical_json(
        definition,
        max_bytes=MAX_METADATA_BYTES,
        label="Schema definition",
    )
    return definition


def _validate_schema_integer_bound(
    definition: dict[str, Any], label: str, *, minimum: int
) -> None:
    if label not in definition:
        return
    value = definition[label]
    if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
        raise RunWorkspaceError(
            f"Schema {label} must be an integer of at least {minimum}"
        )


def validate_payload_against_schema(payload: Any, definition: dict[str, Any]) -> None:
    validate_schema_definition(definition)
    canonical_json(payload)
    _validate_schema_value(payload, definition, path="$")


def _validate_schema_value(value: Any, definition: dict[str, Any], *, path: str) -> None:
    schema_type = str(definition["type"])
    if not _matches_schema_type(value, schema_type):
        raise RunWorkspaceError(
            f"Schema validation failed at {path}: expected {schema_type}"
        )
    if "enum" in definition and value not in definition["enum"]:
        raise RunWorkspaceError(
            f"Schema validation failed at {path}: value is not allowed"
        )
    if "const" in definition and value != definition["const"]:
        raise RunWorkspaceError(
            f"Schema validation failed at {path}: value does not match const"
        )
    if schema_type == "object":
        properties = definition.get("properties", {})
        missing = [key for key in definition.get("required", []) if key not in value]
        if missing:
            raise RunWorkspaceError(
                f"Schema validation failed at {path}: missing required property {missing[0]}"
            )
        if definition.get("additionalProperties", False) is False:
            unknown = sorted(str(key) for key in value if key not in properties)
            if unknown:
                raise RunWorkspaceError(
                    f"Schema validation failed at {path}: unknown property {unknown[0]}"
                )
        for key, child in properties.items():
            if key in value:
                _validate_schema_value(value[key], child, path=f"{path}.{key}")
    elif schema_type == "array":
        minimum = int(definition.get("minItems", 0))
        maximum = int(definition.get("maxItems", MAX_COLLECTION_ITEMS))
        if len(value) < minimum or len(value) > maximum:
            raise RunWorkspaceError(
                f"Schema validation failed at {path}: array length is outside {minimum}-{maximum}"
            )
        for index, item in enumerate(value):
            _validate_schema_value(item, definition["items"], path=f"{path}[{index}]")
    elif schema_type == "string":
        minimum = int(definition.get("minLength", 0))
        maximum = int(definition.get("maxLength", MAX_PAYLOAD_BYTES))
        if len(value) < minimum or len(value) > maximum:
            raise RunWorkspaceError(
                f"Schema validation failed at {path}: string length is outside {minimum}-{maximum}"
            )
        if "pattern" in definition:
            try:
                matched = bounded_regex.search(
                    definition["pattern"],
                    value,
                    timeout=_SCHEMA_PATTERN_TIMEOUT_SECONDS,
                )
            except TimeoutError as error:
                raise RunWorkspaceError(
                    f"Schema validation failed at {path}: pattern timed out"
                ) from error
            if matched is None:
                raise RunWorkspaceError(
                    f"Schema validation failed at {path}: pattern mismatch"
                )
        if "format" in definition and not _matches_schema_format(
            value, definition["format"]
        ):
            raise RunWorkspaceError(
                f"Schema validation failed at {path}: invalid {definition['format']} format"
            )
    elif schema_type in {"number", "integer"}:
        numeric = float(value)
        if definition.get("minimum") is not None and numeric < float(
            definition["minimum"]
        ):
            raise RunWorkspaceError(
                f"Schema validation failed at {path}: below minimum"
            )
        if definition.get("maximum") is not None and numeric > float(
            definition["maximum"]
        ):
            raise RunWorkspaceError(
                f"Schema validation failed at {path}: above maximum"
            )


def _matches_schema_type(value: Any, schema_type: str) -> bool:
    if schema_type == "null":
        return value is None
    if schema_type == "boolean":
        return isinstance(value, bool)
    if schema_type == "integer":
        return (
            isinstance(value, int)
            and not isinstance(value, bool)
            and _is_finite_number(value)
        )
    if schema_type == "number":
        return _is_finite_number(value)
    if schema_type == "string":
        return isinstance(value, str)
    if schema_type == "array":
        return isinstance(value, list)
    if schema_type == "object":
        return isinstance(value, dict)
    return False


def _is_finite_number(value: Any) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(float(value))
    except (OverflowError, ValueError):
        return False


def _matches_schema_format(value: str, format_name: str) -> bool:
    try:
        if format_name == "date-time":
            parsed_datetime = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed_datetime.tzinfo is not None
        if format_name == "date":
            date.fromisoformat(value)
            return True
        if format_name == "time":
            time.fromisoformat(value)
            return True
        if format_name == "uuid":
            uuid.UUID(value)
            return True
        if format_name == "uri":
            parsed = urlparse(value)
            return bool(parsed.scheme and (parsed.netloc or parsed.path))
    except (TypeError, ValueError):
        return False
    return False
