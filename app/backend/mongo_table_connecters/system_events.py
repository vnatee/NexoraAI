from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from mongo_table_connecters.mongo_connector import get_database

db = get_database()
collection = db["system_operation_events"]
settings_collection = db["application_settings"]

SETTINGS_ID = "system_event_retention:system"
HEALTH_STATE_ID = "system_health:last_state"
DEFAULT_RETENTION_DAYS = 30
ALLOWED_RETENTION_DAYS = {30, 60, 90, 180, 365}
ALLOWED_SEVERITIES = {"INFO", "WARNING", "ERROR", "CRITICAL"}
ALLOWED_EVENT_TYPES = {"application_error", "service_status_changed"}


def system_event_retention_days() -> int:
    document = settings_collection.find_one({"_id": SETTINGS_ID}) or {}
    try:
        value = int(document.get("retention_days", DEFAULT_RETENTION_DAYS))
    except (TypeError, ValueError):
        return DEFAULT_RETENTION_DAYS
    return value if value in ALLOWED_RETENTION_DAYS else DEFAULT_RETENTION_DAYS


def ensure_system_event_indexes() -> None:
    collection.create_index(
        [("created_at", -1)], name="system_event_created"
    )
    collection.create_index(
        [("event_type", 1), ("created_at", -1)], name="system_event_type_period"
    )
    collection.create_index(
        [("severity", 1), ("created_at", -1)], name="system_event_severity_period"
    )
    collection.create_index(
        "expires_at", expireAfterSeconds=0, name="system_event_expiry"
    )
    now = datetime.now(timezone.utc)
    days = system_event_retention_days()
    settings_collection.update_one(
        {"_id": SETTINGS_ID},
        {
            "$setOnInsert": {
                "retention_days": days,
                "created_at": now,
                "updated_at": now,
            }
        },
        upsert=True,
    )
    collection.update_many(
        {"expires_at": {"$exists": False}},
        [
            {
                "$set": {
                    "expires_at": {
                        "$dateAdd": {
                            "startDate": {"$ifNull": ["$created_at", now]},
                            "unit": "day",
                            "amount": days,
                        }
                    }
                }
            }
        ],
    )


def save_system_event_retention_days(value: object) -> int:
    if isinstance(value, bool):
        raise ValueError("Retention period must be 30, 60, 90, 180, or 365 days")
    try:
        days = int(value)
    except (TypeError, ValueError) as error:
        raise ValueError(
            "Retention period must be 30, 60, 90, 180, or 365 days"
        ) from error
    if days not in ALLOWED_RETENTION_DAYS:
        raise ValueError("Retention period must be 30, 60, 90, 180, or 365 days")
    now = datetime.now(timezone.utc)
    settings_collection.update_one(
        {"_id": SETTINGS_ID},
        {
            "$set": {"retention_days": days, "updated_at": now},
            "$setOnInsert": {"created_at": now},
        },
        upsert=True,
    )
    collection.update_many(
        {},
        [
            {
                "$set": {
                    "expires_at": {
                        "$dateAdd": {
                            "startDate": {"$ifNull": ["$created_at", now]},
                            "unit": "day",
                            "amount": days,
                        }
                    }
                }
            }
        ],
    )
    return days


def insert_system_event(event: dict[str, Any]) -> None:
    created_at = event.get("created_at")
    if not isinstance(created_at, datetime):
        created_at = datetime.now(timezone.utc)
    elif created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    severity = str(event.get("severity") or "ERROR").upper()
    event_type = str(event.get("event_type") or "application_error")
    document = {
        "event_type": event_type if event_type in ALLOWED_EVENT_TYPES else "application_error",
        "severity": severity if severity in ALLOWED_SEVERITIES else "ERROR",
        "category": str(event.get("category") or "application")[:80],
        "service": str(event.get("service") or "nexoraai")[:100],
        "environment": str(event.get("environment") or "")[:100],
        "version": str(event.get("version") or "")[:100],
        "logger": str(event.get("logger") or "")[:160],
        "exception_type": str(event.get("exception_type") or "")[:160],
        "status": str(event.get("status") or "")[:80],
        "previous_status": str(event.get("previous_status") or "")[:80],
        "trace_id": str(event.get("trace_id") or "")[:64],
        "span_id": str(event.get("span_id") or "")[:32],
        "created_at": created_at,
        "expires_at": created_at + timedelta(days=system_event_retention_days()),
    }
    collection.insert_one(document)


def list_system_events(
    *,
    severity: str | None = None,
    event_type: str | None = None,
    service: str | None = None,
    hours: int = 24,
    limit: int = 200,
) -> list[dict[str, Any]]:
    query: dict[str, Any] = {
        "created_at": {
            "$gte": datetime.now(timezone.utc)
            - timedelta(hours=max(1, min(hours, 8760)))
        }
    }
    if severity:
        query["severity"] = str(severity).upper()
    if event_type:
        query["event_type"] = event_type
    if service:
        query["service"] = service
    documents = collection.find(query).sort("created_at", -1).limit(
        max(1, min(limit, 500))
    )
    return [{**item, "_id": str(item["_id"])} for item in documents]


def record_health_snapshot(snapshot: dict[str, Any]) -> None:
    current = {
        str(item.get("id") or ""): str(item.get("status") or "unknown")
        for item in snapshot.get("services") or []
        if item.get("id")
    }
    stored = settings_collection.find_one({"_id": HEALTH_STATE_ID}) or {}
    previous = stored.get("services") if isinstance(stored.get("services"), dict) else {}
    now = datetime.now(timezone.utc)
    settings_collection.update_one(
        {"_id": HEALTH_STATE_ID},
        {
            "$set": {"services": current, "checked_at": now},
            "$setOnInsert": {"created_at": now},
        },
        upsert=True,
    )
    for service_id, status in current.items():
        prior = str(previous.get(service_id) or "")
        if prior == status or (not prior and status not in {"unavailable", "degraded"}):
            continue
        severity = "ERROR" if status == "unavailable" else "WARNING" if status == "degraded" else "INFO"
        insert_system_event(
            {
                "event_type": "service_status_changed",
                "severity": severity,
                "category": "service_health",
                "service": service_id,
                "status": status,
                "previous_status": prior,
                "logger": "system_health",
                "created_at": now,
            }
        )
