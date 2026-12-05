from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from pymongo.errors import DuplicateKeyError

from mongo_table_connecters.mongo_connector import get_database

db = get_database()
policies_collection = db["operational_alert_policies"]
states_collection = db["operational_alert_states"]
deliveries_collection = db["operational_alert_deliveries"]

POLICY_ID = "system"
ALLOWED_WINDOW_MINUTES = {5, 15, 30}
ALLOWED_COOLDOWN_MINUTES = {15, 30, 60, 180, 360, 720, 1440}


def ensure_operational_alert_indexes() -> None:
    states_collection.create_index("active", name="operational_alert_active")
    deliveries_collection.create_index(
        "deduplication_key",
        unique=True,
        name="operational_alert_delivery_deduplication",
    )
    deliveries_collection.create_index(
        "created_at", name="operational_alert_delivery_created"
    )


def default_operational_alert_policy() -> dict[str, Any]:
    return {
        "_id": POLICY_ID,
        "enabled": False,
        "mail_connection_id": "",
        "recipient_user_ids": [],
        "categories": {
            "service_health": True,
            "application_errors": True,
            "resource_pressure": True,
            "background_jobs": True,
        },
        "application_error_threshold": 5,
        "window_minutes": 5,
        "cooldown_minutes": 60,
    }


def get_operational_alert_policy() -> dict[str, Any]:
    return policies_collection.find_one({"_id": POLICY_ID}) or default_operational_alert_policy()


def _integer(
    value: object,
    field: str,
    *,
    minimum: int,
    maximum: int,
) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be an integer")
    try:
        number = int(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{field} must be an integer") from error
    if number < minimum or number > maximum:
        raise ValueError(f"{field} must be between {minimum} and {maximum}")
    return number


def _user_ids(value: object) -> list[str]:
    if not isinstance(value, list):
        raise ValueError("recipient_user_ids must be a list")
    result: list[str] = []
    for item in value:
        user_id = str(item or "").strip()
        if user_id and user_id not in result:
            result.append(user_id)
    if len(result) > 100:
        raise ValueError("No more than 100 recipients may be selected")
    return result


def normalize_operational_alert_policy(
    payload: object,
    *,
    actor_id: str,
    existing: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("Operational alert policy must be an object")
    old = existing or default_operational_alert_policy()
    categories_payload = payload.get("categories", old.get("categories", {}))
    if not isinstance(categories_payload, dict):
        raise ValueError("categories must be an object")
    categories = {
        name: categories_payload.get(name, True) is not False
        for name in (
            "service_health",
            "application_errors",
            "resource_pressure",
            "background_jobs",
        )
    }
    window_minutes = _integer(
        payload.get("window_minutes", old.get("window_minutes", 5)),
        "window_minutes",
        minimum=5,
        maximum=30,
    )
    if window_minutes not in ALLOWED_WINDOW_MINUTES:
        raise ValueError("window_minutes must be 5, 15, or 30")
    cooldown_minutes = _integer(
        payload.get("cooldown_minutes", old.get("cooldown_minutes", 60)),
        "cooldown_minutes",
        minimum=15,
        maximum=1440,
    )
    if cooldown_minutes not in ALLOWED_COOLDOWN_MINUTES:
        raise ValueError(
            "cooldown_minutes must be 15, 30, 60, 180, 360, 720, or 1440"
        )
    now = datetime.now(timezone.utc)
    return {
        "_id": POLICY_ID,
        "enabled": payload.get("enabled", old.get("enabled", False)) is True,
        "mail_connection_id": str(
            payload.get(
                "mail_connection_id", old.get("mail_connection_id", "")
            )
            or ""
        ).strip(),
        "recipient_user_ids": _user_ids(
            payload.get(
                "recipient_user_ids", old.get("recipient_user_ids", [])
            )
        ),
        "categories": categories,
        "application_error_threshold": _integer(
            payload.get(
                "application_error_threshold",
                old.get("application_error_threshold", 5),
            ),
            "application_error_threshold",
            minimum=1,
            maximum=10000,
        ),
        "window_minutes": window_minutes,
        "cooldown_minutes": cooldown_minutes,
        "updated_at": now,
        "updated_by": str(actor_id or "system"),
    }


def save_operational_alert_policy(document: dict[str, Any]) -> dict[str, Any]:
    stored = dict(document)
    stored.pop("_id", None)
    created_at = datetime.now(timezone.utc)
    policies_collection.update_one(
        {"_id": POLICY_ID},
        {"$set": stored, "$setOnInsert": {"created_at": created_at}},
        upsert=True,
    )
    return get_operational_alert_policy()


def count_recent_application_errors(*, since: datetime) -> int:
    return db["system_operation_events"].count_documents(
        {
            "event_type": "application_error",
            "category": {
                "$nin": ["authentication", "authorization", "validation"]
            },
            "created_at": {"$gte": since},
        }
    )


def list_active_operational_alert_states() -> list[dict[str, Any]]:
    return list(states_collection.find({"active": True}))


def get_operational_alert_state(alert_key: str) -> dict[str, Any] | None:
    return states_collection.find_one({"_id": alert_key})


def save_operational_alert_state(
    alert_key: str,
    *,
    active: bool,
    category: str,
    label: str,
    severity: str,
    value: str,
    now: datetime,
    notified_at: datetime | None = None,
) -> None:
    changes: dict[str, Any] = {
        "active": active,
        "category": category,
        "label": label[:160],
        "severity": severity[:20],
        "value": value[:200],
        "last_seen_at": now,
        "updated_at": now,
    }
    if notified_at is not None:
        changes["last_notified_at"] = notified_at
    states_collection.update_one(
        {"_id": alert_key},
        {
            "$set": changes,
            "$setOnInsert": {"created_at": now, "first_seen_at": now},
        },
        upsert=True,
    )


def claim_operational_alert_delivery(
    *,
    deduplication_key: str,
    notification_kind: str,
    alerts: list[dict[str, Any]],
    now: datetime,
) -> str | None:
    delivery_id = str(uuid.uuid4())
    try:
        deliveries_collection.insert_one(
            {
                "_id": delivery_id,
                "deduplication_key": deduplication_key,
                "notification_kind": notification_kind,
                "alerts": alerts,
                "status": "pending",
                "created_at": now,
            }
        )
    except DuplicateKeyError:
        return None
    return delivery_id


def finish_operational_alert_delivery(
    delivery_id: str,
    *,
    status: str,
    recipient_count: int = 0,
    error_code: str = "",
) -> None:
    deliveries_collection.update_one(
        {"_id": delivery_id},
        {
            "$set": {
                "status": status,
                "recipient_count": max(0, int(recipient_count)),
                "error_code": str(error_code or "")[:160],
                "completed_at": datetime.now(timezone.utc),
            }
        },
    )


def list_operational_alert_deliveries(*, limit: int = 20) -> list[dict[str, Any]]:
    return list(
        deliveries_collection.find({})
        .sort("created_at", -1)
        .limit(max(1, min(int(limit), 100)))
    )


def serialize_operational_alert(document: dict[str, Any]) -> dict[str, Any]:
    result = dict(document)
    result["_id"] = str(result.get("_id") or "")
    for key, value in tuple(result.items()):
        if isinstance(value, datetime):
            result[key] = (
                value.replace(tzinfo=timezone.utc)
                if value.tzinfo is None
                else value.astimezone(timezone.utc)
            ).isoformat()
    return result
