from __future__ import annotations

import math
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from mongo_table_connecters.mongo_connector import get_database

db = get_database()
policies_collection = db["usage_automation_policies"]
runs_collection = db["usage_automation_runs"]
alerts_collection = db["usage_automation_alerts"]

FREQUENCIES = {"daily", "weekly", "monthly"}
SCOPES = {"system", "team"}


def _number(
    value: Any,
    field: str,
    *,
    minimum: float = 0,
    maximum: float = 1_000_000_000,
    allow_none: bool = False,
) -> float | None:
    if value in (None, "") and allow_none:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{field} must be numeric") from error
    if not math.isfinite(result) or result < minimum or result > maximum:
        raise ValueError(f"{field} must be between {minimum} and {maximum}")
    return result


def _integer(value: Any, field: str, *, minimum: int, maximum: int) -> int:
    try:
        result = int(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{field} must be an integer") from error
    if result < minimum or result > maximum:
        raise ValueError(f"{field} must be between {minimum} and {maximum}")
    return result


def _timezone(value: Any) -> str:
    name = str(value or "UTC").strip()
    try:
        ZoneInfo(name)
    except ZoneInfoNotFoundError as error:
        raise ValueError("timezone must be a valid IANA timezone") from error
    return name


def _user_ids(value: Any) -> list[str]:
    if not isinstance(value, list) or not value or len(value) > 50:
        raise ValueError("recipient_user_ids must contain 1 to 50 users")
    result: list[str] = []
    for item in value:
        user_id = str(item or "").strip()
        if not user_id:
            raise ValueError("recipient_user_ids contains an invalid user")
        if user_id not in result:
            result.append(user_id)
    return result


def next_report_time(policy: dict[str, Any], *, after: datetime | None = None) -> datetime:
    current = after or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    zone = ZoneInfo(str(policy.get("timezone") or "UTC"))
    local = current.astimezone(zone)
    hour = int(policy.get("delivery_hour") or 0)
    minute = int(policy.get("delivery_minute") or 0)
    candidate = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    frequency = str(policy.get("frequency") or "weekly")
    if frequency == "daily":
        if candidate <= local:
            candidate += timedelta(days=1)
    elif frequency == "weekly":
        days = (int(policy.get("day_of_week") or 0) - candidate.weekday()) % 7
        candidate += timedelta(days=days)
        if candidate <= local:
            candidate += timedelta(days=7)
    else:
        day = int(policy.get("day_of_month") or 1)
        year, month = local.year, local.month
        candidate = candidate.replace(day=day)
        if candidate <= local:
            month += 1
            if month == 13:
                year += 1
                month = 1
            candidate = candidate.replace(year=year, month=month, day=day)
    return candidate.astimezone(timezone.utc)


def normalize_usage_automation_policy(
    payload: Any,
    *,
    actor_id: str,
    existing: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("Automation policy must be an object")
    old = existing or {}
    name = str(payload.get("name", old.get("name", ""))).strip()
    if not name or len(name) > 120:
        raise ValueError("name must contain 1 to 120 characters")
    scope = str(payload.get("scope", old.get("scope", "system"))).strip().lower()
    if scope not in SCOPES:
        raise ValueError("scope must be system or team")
    team_id = str(payload.get("team_id", old.get("team_id", ""))).strip()
    if scope == "team" and not team_id:
        raise ValueError("team_id is required for Team automation")
    if scope == "system":
        team_id = ""
    frequency = str(payload.get("frequency", old.get("frequency", "weekly"))).strip().lower()
    if frequency not in FREQUENCIES:
        raise ValueError("frequency must be daily, weekly or monthly")
    timezone_name = _timezone(payload.get("timezone", old.get("timezone", "UTC")))
    delivery_hour = _integer(
        payload.get("delivery_hour", old.get("delivery_hour", 8)),
        "delivery_hour",
        minimum=0,
        maximum=23,
    )
    delivery_minute = _integer(
        payload.get("delivery_minute", old.get("delivery_minute", 0)),
        "delivery_minute",
        minimum=0,
        maximum=59,
    )
    day_of_week = _integer(
        payload.get("day_of_week", old.get("day_of_week", 0)),
        "day_of_week",
        minimum=0,
        maximum=6,
    )
    day_of_month = _integer(
        payload.get("day_of_month", old.get("day_of_month", 1)),
        "day_of_month",
        minimum=1,
        maximum=28,
    )
    mail_connection_id = str(
        payload.get("mail_connection_id", old.get("mail_connection_id", ""))
    ).strip()
    if not mail_connection_id:
        raise ValueError("mail_connection_id is required")
    recipients = _user_ids(
        payload.get("recipient_user_ids", old.get("recipient_user_ids", []))
    )
    alerts_payload = payload.get("alerts", old.get("alerts", {}))
    if not isinstance(alerts_payload, dict):
        raise ValueError("alerts must be an object")
    alerts = {
        "enabled": alerts_payload.get("enabled", True) is not False,
        "monthly_budget_usd": _number(
            alerts_payload.get("monthly_budget_usd"),
            "monthly_budget_usd",
            minimum=0.000001,
            allow_none=True,
        ),
        "budget_warning_percent": _number(
            alerts_payload.get("budget_warning_percent", 80),
            "budget_warning_percent",
            minimum=1,
            maximum=100,
        ),
        "usage_coverage_min_percent": _number(
            alerts_payload.get("usage_coverage_min_percent", 95),
            "usage_coverage_min_percent",
            minimum=0,
            maximum=100,
        ),
        "pricing_coverage_min_percent": _number(
            alerts_payload.get("pricing_coverage_min_percent", 100),
            "pricing_coverage_min_percent",
            minimum=0,
            maximum=100,
        ),
        "minimum_model_calls": _integer(
            alerts_payload.get("minimum_model_calls", 10),
            "minimum_model_calls",
            minimum=1,
            maximum=1_000_000,
        ),
        "cooldown_hours": _number(
            alerts_payload.get("cooldown_hours", 24),
            "cooldown_hours",
            minimum=1,
            maximum=720,
        ),
    }
    now = datetime.now(timezone.utc)
    document = {
        "name": name,
        "scope": scope,
        "team_id": team_id,
        "frequency": frequency,
        "timezone": timezone_name,
        "delivery_hour": delivery_hour,
        "delivery_minute": delivery_minute,
        "day_of_week": day_of_week,
        "day_of_month": day_of_month,
        "mail_connection_id": mail_connection_id,
        "recipient_user_ids": recipients,
        "attach_pdf": payload.get("attach_pdf", old.get("attach_pdf", True)) is not False,
        "attach_xlsx": payload.get("attach_xlsx", old.get("attach_xlsx", True)) is not False,
        "alerts": alerts,
        "enabled": payload.get("enabled", old.get("enabled", True)) is not False,
        "updated_at": now,
        "updated_by": actor_id,
    }
    document["next_report_at"] = next_report_time(document, after=now)
    document["next_alert_at"] = now
    return document


def ensure_usage_automation_indexes() -> None:
    policies_collection.create_index(
        [("enabled", 1), ("next_report_at", 1), ("next_alert_at", 1)],
        name="usage_automation_due",
    )
    runs_collection.create_index(
        [("policy_id", 1), ("run_kind", 1), ("period_key", 1)],
        unique=True,
        name="usage_automation_run_idempotency",
    )
    runs_collection.create_index("created_at", name="usage_automation_run_history")
    alerts_collection.create_index(
        [("policy_id", 1), ("alert_type", 1), ("level", 1), ("period_key", 1)],
        unique=True,
        name="usage_automation_alert_idempotency",
    )
    alerts_collection.create_index("created_at", name="usage_automation_alert_history")


def create_usage_automation_policy(document: dict[str, Any]) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    stored = {
        "_id": str(uuid.uuid4()),
        "schema_version": 1,
        **document,
        "created_at": now,
        "delete_at": None,
        "lease_owner": None,
        "lease_expires_at": None,
    }
    policies_collection.insert_one(stored)
    return stored


def update_usage_automation_policy(
    policy_id: str, document: dict[str, Any]
) -> dict[str, Any] | None:
    policies_collection.update_one(
        {"_id": policy_id, "delete_at": None},
        {"$set": document},
    )
    return get_usage_automation_policy(policy_id)


def get_usage_automation_policy(policy_id: str) -> dict[str, Any] | None:
    return policies_collection.find_one({"_id": policy_id, "delete_at": None})


def list_usage_automation_policies() -> list[dict[str, Any]]:
    return list(policies_collection.find({"delete_at": None}).sort("name", 1))


def delete_usage_automation_policy(policy_id: str, *, actor_id: str) -> bool:
    now = datetime.now(timezone.utc)
    return policies_collection.update_one(
        {"_id": policy_id, "delete_at": None},
        {"$set": {"enabled": False, "delete_at": now, "updated_at": now, "updated_by": actor_id}},
    ).modified_count == 1


def queue_usage_automation_policy(policy_id: str) -> bool:
    now = datetime.now(timezone.utc)
    return policies_collection.update_one(
        {"_id": policy_id, "delete_at": None, "enabled": True},
        {"$set": {
            "next_report_at": now,
            "next_alert_at": now,
            "lease_owner": None,
            "lease_expires_at": None,
        }},
    ).modified_count == 1


def claim_due_usage_automation_policy(
    *, worker_id: str, now: datetime, lease_seconds: int = 300
) -> dict[str, Any] | None:
    return policies_collection.find_one_and_update(
        {
            "enabled": True,
            "delete_at": None,
            "$and": [
                {"$or": [{"next_report_at": {"$lte": now}}, {"next_alert_at": {"$lte": now}}]},
                {"$or": [{"lease_expires_at": None}, {"lease_expires_at": {"$lte": now}}]},
            ],
        },
        {"$set": {"lease_owner": worker_id, "lease_expires_at": now + timedelta(seconds=lease_seconds)}},
        sort=[("next_alert_at", 1), ("next_report_at", 1)],
        return_document=ReturnDocument.AFTER,
    )


def release_usage_automation_policy(
    policy_id: str,
    *,
    worker_id: str,
    next_report_at: datetime,
    next_alert_at: datetime,
    error_code: str | None = None,
) -> None:
    policies_collection.update_one(
        {"_id": policy_id, "lease_owner": worker_id},
        {"$set": {
            "lease_owner": None,
            "lease_expires_at": None,
            "next_report_at": next_report_at,
            "next_alert_at": next_alert_at,
            "last_error_code": error_code,
            "last_checked_at": datetime.now(timezone.utc),
        }},
    )


def insert_usage_automation_run(document: dict[str, Any]) -> bool:
    try:
        runs_collection.insert_one({"_id": str(uuid.uuid4()), **document})
        return True
    except DuplicateKeyError:
        return False


def claim_usage_automation_run(document: dict[str, Any], *, now: datetime) -> dict[str, Any] | None:
    key = {
        "policy_id": document["policy_id"],
        "run_kind": document["run_kind"],
        "period_key": document["period_key"],
    }
    try:
        stored = {
            "_id": str(uuid.uuid4()),
            **document,
            "status": "sending",
            "attempts": 1,
            "created_at": now,
            "updated_at": now,
        }
        runs_collection.insert_one(stored)
        return stored
    except DuplicateKeyError:
        return runs_collection.find_one_and_update(
            {
                **key,
                "status": "failed",
                "attempts": {"$lt": 3},
                "next_retry_at": {"$lte": now},
            },
            {
                "$set": {"status": "sending", "updated_at": now},
                "$inc": {"attempts": 1},
            },
            return_document=ReturnDocument.AFTER,
        )


def finish_usage_automation_run(
    run_id: str,
    *,
    status: str,
    error_code: str | None = None,
    recipient_count: int = 0,
    retry_after: datetime | None = None,
) -> None:
    now = datetime.now(timezone.utc)
    runs_collection.update_one(
        {"_id": run_id},
        {"$set": {
            "status": status,
            "error_code": error_code,
            "recipient_count": recipient_count,
            "next_retry_at": retry_after,
            "updated_at": now,
            **({"completed_at": now} if status == "completed" else {}),
        }},
    )


def insert_usage_automation_alert(document: dict[str, Any]) -> bool:
    try:
        alerts_collection.insert_one({"_id": str(uuid.uuid4()), **document})
        return True
    except DuplicateKeyError:
        return False


def mark_usage_automation_alert_delivery(
    *, policy_id: str, period_key: str, status: str, error_code: str | None = None
) -> None:
    alerts_collection.update_many(
        {"policy_id": policy_id, "period_key": period_key, "delivery_status": "pending"},
        {"$set": {
            "delivery_status": status,
            "delivery_error_code": error_code,
            "delivered_at": datetime.now(timezone.utc) if status == "sent" else None,
        }},
    )


def list_usage_automation_runs(*, limit: int = 100) -> list[dict[str, Any]]:
    return list(runs_collection.find({}).sort("created_at", -1).limit(max(1, min(limit, 500))))


def list_usage_automation_alerts(*, limit: int = 100) -> list[dict[str, Any]]:
    return list(alerts_collection.find({}).sort("created_at", -1).limit(max(1, min(limit, 500))))


def serialize_usage_automation(document: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value.isoformat() if isinstance(value, datetime) else value
        for key, value in document.items()
        if key not in {"lease_owner", "lease_expires_at", "updated_by"}
    }
