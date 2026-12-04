from datetime import datetime, timedelta, timezone
from typing import Any

from mongo_table_connecters.mongo_connector import get_database

db = get_database()
collection = db["agent_audit_events"]
settings_collection = db["application_settings"]
SETTINGS_ID = "agent_audit_retention:system"
DEFAULT_RETENTION_DAYS = 90
ALLOWED_RETENTION_DAYS = {30, 60, 90, 180, 365}

_START_EVENTS = {"chat_run_started", "agent_run_started"}
_COMPLETED_EVENTS = {"chat_run_completed", "agent_run_completed"}
_FAILED_EVENTS = {"chat_run_failed", "agent_run_failed"}
_CANCELLED_EVENTS = {"chat_run_cancelled", "agent_run_cancelled"}


def agent_audit_retention_days() -> int:
    document = settings_collection.find_one({"_id": SETTINGS_ID}) or {}
    try:
        value = int(document.get("retention_days", DEFAULT_RETENTION_DAYS))
    except (TypeError, ValueError):
        return DEFAULT_RETENTION_DAYS
    return value if value in ALLOWED_RETENTION_DAYS else DEFAULT_RETENTION_DAYS


def save_agent_audit_retention_days(value: object) -> int:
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


def insert_agent_audit_event(event: dict[str, Any]) -> None:
    created_at = _as_aware(event.get("created_at")) or datetime.now(timezone.utc)
    event["created_at"] = created_at
    event.setdefault(
        "expires_at", created_at + timedelta(days=agent_audit_retention_days())
    )
    collection.insert_one(event)


def ensure_agent_audit_indexes() -> None:
    collection.create_index("created_at", name="agent_audit_created")
    collection.create_index(
        [("run_id", 1), ("created_at", 1)], name="agent_audit_run_timeline"
    )
    collection.create_index(
        [("agent_id", 1), ("created_at", -1)], name="agent_audit_agent_period"
    )
    collection.create_index(
        [("actor_id", 1), ("created_at", -1)], name="agent_audit_actor_period"
    )
    collection.create_index(
        "expires_at", expireAfterSeconds=0, name="agent_audit_expiry"
    )
    days = agent_audit_retention_days()
    now = datetime.now(timezone.utc)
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


def list_agent_audit_events(
    *,
    agent_id: str | None = None,
    run_id: str | None = None,
    event_type: str | None = None,
    status: str | None = None,
    hours: int = 24,
    limit: int = 200,
) -> list[dict[str, Any]]:
    query: dict[str, Any] = {
        "created_at": {
            "$gte": datetime.now(timezone.utc)
            - timedelta(hours=max(1, min(hours, 8760)))
        }
    }
    if agent_id:
        query["agent_id"] = agent_id
    if run_id:
        query["run_id"] = run_id
    if event_type:
        query["event_type"] = event_type
    if status:
        query["status"] = status
    return list(
        collection.find(query).sort("created_at", -1).limit(max(1, min(limit, 1000)))
    )


def _as_aware(value: Any) -> datetime | None:
    if not isinstance(value, datetime):
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _duration_from_event(event: dict[str, Any]) -> float | None:
    details = event.get("details") if isinstance(event.get("details"), dict) else {}
    try:
        value = float(details.get("duration_ms"))
    except (TypeError, ValueError):
        return None
    return round(max(0.0, value), 2)


def summarize_agent_audit_runs(
    events: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Group metadata-only audit events into one operational summary per Run."""

    grouped: dict[str, list[dict[str, Any]]] = {}
    for event in events:
        run_id = str(event.get("run_id") or "").strip()
        if run_id:
            grouped.setdefault(run_id, []).append(event)

    parent_counts: dict[str, int] = {}
    for run_events in grouped.values():
        parent_run_id = next(
            (
                str(item.get("parent_run_id") or "")
                for item in run_events
                if item.get("parent_run_id")
            ),
            "",
        )
        if parent_run_id:
            parent_counts[parent_run_id] = parent_counts.get(parent_run_id, 0) + 1

    summaries = []
    for run_id, run_events in grouped.items():
        ordered = sorted(
            run_events,
            key=lambda item: _as_aware(item.get("created_at"))
            or datetime.min.replace(tzinfo=timezone.utc),
        )
        event_types = {str(item.get("event_type") or "") for item in ordered}
        statuses = {str(item.get("status") or "") for item in ordered}
        first_at = _as_aware(ordered[0].get("created_at"))
        last_at = _as_aware(ordered[-1].get("created_at"))

        if event_types & _CANCELLED_EVENTS:
            status = "cancelled"
        elif event_types & _FAILED_EVENTS:
            status = "failed"
        elif event_types & _COMPLETED_EVENTS:
            status = "completed"
        elif "cancelled" in statuses:
            status = "cancelled"
        elif "error" in statuses:
            status = "failed"
        elif event_types & _START_EVENTS:
            status = "incomplete"
        elif statuses & {"policy_denied", "denied"}:
            status = "blocked"
        else:
            status = "incomplete"

        terminal = next(
            (
                item
                for item in reversed(ordered)
                if str(item.get("event_type") or "")
                in (_COMPLETED_EVENTS | _FAILED_EVENTS | _CANCELLED_EVENTS)
            ),
            None,
        )
        duration_ms = _duration_from_event(terminal or {})
        if duration_ms is None and first_at and last_at and first_at != last_at:
            duration_ms = round(max(0.0, (last_at - first_at).total_seconds() * 1000), 2)

        model_events = [item for item in ordered if item.get("event_type") == "model_iteration"]
        knowledge_events = [
            item
            for item in ordered
            if item.get("event_type") in {"knowledge_retrieval", "knowledge_pipeline"}
        ]
        tool_events = [item for item in ordered if item.get("event_type") == "tool_execution"]
        error_event = next(
            (
                item
                for item in reversed(ordered)
                if str(item.get("status") or "") in {"error", "unknown_tool"}
                or str(item.get("event_type") or "") in _FAILED_EVENTS
            ),
            None,
        )
        error_details = (
            error_event.get("details")
            if error_event and isinstance(error_event.get("details"), dict)
            else {}
        )
        first = ordered[0]
        last = ordered[-1]
        summaries.append(
            {
                "run_id": run_id,
                "parent_run_id": str(first.get("parent_run_id") or "") or None,
                "agent_id": str(first.get("agent_id") or ""),
                "team_id": str(first.get("team_id") or "") or None,
                "actor_id": str(first.get("actor_id") or "unknown"),
                "execution_context": str(first.get("execution_context") or "runtime"),
                "status": status,
                "started_at": first_at,
                "ended_at": (
                    _as_aware((terminal or {}).get("created_at"))
                    if terminal
                    else None
                ),
                "last_event_at": last_at,
                "duration_ms": duration_ms,
                "event_count": len(ordered),
                "model_iterations": len(model_events),
                "knowledge_steps": len(knowledge_events),
                "tool_calls": len(tool_events),
                "failed_tool_calls": sum(
                    1
                    for item in tool_events
                    if str(item.get("status") or "") not in {"ok", "success"}
                ),
                "child_run_count": parent_counts.get(run_id, 0),
                "last_event_type": str(last.get("event_type") or ""),
                "error_type": str(error_details.get("error_type") or "") or None,
                "error_category": str(error_details.get("error_category") or "") or None,
                "agent_mode": None,
                "route_type": None,
                "provider": None,
                "model": None,
                "trace_id": str(last.get("trace_id") or first.get("trace_id") or "") or None,
                "span_id": str(last.get("span_id") or first.get("span_id") or "") or None,
            }
        )
        configuration = next(
            (
                item.get("details")
                for item in reversed(ordered)
                if item.get("event_type") == "run_configuration"
                and isinstance(item.get("details"), dict)
            ),
            {},
        )
        summaries[-1].update(
            {
                key: str(configuration.get(key) or "") or None
                for key in ("agent_mode", "route_type", "provider", "model")
            }
        )
    return sorted(
        summaries,
        key=lambda item: item.get("last_event_at") or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )


def _friendly_name_maps(
    runs: list[dict[str, Any]],
) -> tuple[dict[str, str], dict[str, str], dict[str, dict[str, str]]]:
    agent_ids = {str(item.get("agent_id") or "") for item in runs if item.get("agent_id")}
    team_ids = {str(item.get("team_id") or "") for item in runs if item.get("team_id")}
    actor_ids = {str(item.get("actor_id") or "") for item in runs if item.get("actor_id")}
    agents = {
        str(item.get("_id")): str(
            item.get("agent_name") or item.get("name") or item.get("_id")
        )
        for item in db["agents"].find({"_id": {"$in": list(agent_ids)}})
    }
    teams = {
        str(item.get("_id")): str(item.get("name") or item.get("_id"))
        for item in db["teams"].find({"_id": {"$in": list(team_ids)}})
    }
    users: dict[str, dict[str, str]] = {}
    for item in db["users"].find({"_id": {"$in": list(actor_ids)}}):
        display_name = " ".join(
            str(item.get(field) or "").strip() for field in ("first_name", "last_name")
        ).strip()
        email = str(item.get("email") or item.get("ad_email") or "").strip()
        users[str(item.get("_id"))] = {
            "name": display_name or email or str(item.get("_id")),
            "email": email,
        }
    return agents, teams, users


def _usage_by_run_id(run_ids: list[str]) -> dict[str, dict[str, Any]]:
    result = {}
    for item in db["users_usage"].find({"_id": {"$in": run_ids}}):
        model_calls = [
            call for call in item.get("model_calls") or [] if isinstance(call, dict)
        ]
        priced_calls = 0
        estimated_cost_usd = 0.0
        for call in model_calls:
            cost = call.get("cost_snapshot") if isinstance(call.get("cost_snapshot"), dict) else {}
            if cost.get("estimated_cost_usd") is not None:
                priced_calls += 1
                estimated_cost_usd += float(cost.get("estimated_cost_usd") or 0)
        result[str(item.get("_id"))] = {
            "total_tokens": max(0, int(item.get("tokens_total_sum") or 0)),
            "model_call_count": len(model_calls),
            "reported_call_count": sum(
                1 for call in model_calls if call.get("usage_status") == "reported"
            ),
            "priced_call_count": priced_calls,
            "estimated_cost_usd": round(estimated_cost_usd, 10) if priced_calls else None,
            "user_id": str((item.get("user") or {}).get("_id") or ""),
            "user_name": str((item.get("user") or {}).get("name") or ""),
            "team_name": str((item.get("group") or {}).get("name") or ""),
            "agent_name": str((item.get("metadata") or {}).get("agent_name") or ""),
        }
    return result


def list_agent_runs(
    *,
    run_id: str | None = None,
    parent_run_id: str | None = None,
    agent_id: str | None = None,
    actor_id: str | None = None,
    team_id: str | None = None,
    execution_context: str | None = None,
    status: str | None = None,
    hours: int = 24,
    limit: int = 200,
) -> list[dict[str, Any]]:
    query: dict[str, Any] = {
        "created_at": {
            "$gte": datetime.now(timezone.utc)
            - timedelta(hours=max(1, min(hours, 8760)))
        }
    }
    for key, value in (
        ("run_id", run_id),
        ("parent_run_id", parent_run_id),
        ("agent_id", agent_id),
        ("actor_id", actor_id),
        ("team_id", team_id),
        ("execution_context", execution_context),
    ):
        if value:
            query[key] = value
    event_limit = min(50_000, max(5_000, max(1, min(limit, 500)) * 100))
    events = list(collection.find(query).sort("created_at", -1).limit(event_limit))
    runs = summarize_agent_audit_runs(events)
    if status:
        runs = [item for item in runs if item["status"] == status]
    runs = runs[: max(1, min(limit, 500))]

    agents, teams, users = _friendly_name_maps(runs)
    usage = _usage_by_run_id([item["run_id"] for item in runs])
    service_ids = {
        item["actor_id"].removeprefix("service:")
        for item in runs
        if str(item.get("actor_id") or "").startswith("service:")
    }
    service_names = {
        str(item.get("_id")): str(item.get("name") or "Agent API key")
        for item in db["agent_invocation_keys"].find(
            {"_id": {"$in": list(service_ids)}}, {"_id": 1, "name": 1}
        )
    }
    for item in runs:
        run_usage = usage.get(item["run_id"])
        actor = users.get(item["actor_id"])
        service_name = service_names.get(
            str(item.get("actor_id") or "").removeprefix("service:")
        )
        item["agent_name"] = agents.get(
            item["agent_id"],
            str((run_usage or {}).get("agent_name") or "")
            or item["agent_id"]
            or "System default",
        )
        item["team_name"] = teams.get(
            str(item.get("team_id") or ""),
            str((run_usage or {}).get("team_name") or "") or None,
        )
        item["actor_name"] = str(
            (actor or {}).get("name")
            or (run_usage or {}).get("user_name")
            or (f"API key: {service_name}" if service_name else "")
            or "Unknown user"
        )
        item["actor_email"] = str((actor or {}).get("email") or "") or None
        item["usage"] = (
            {
                key: value
                for key, value in (run_usage or {}).items()
                if key
                in {
                    "total_tokens",
                    "model_call_count",
                    "reported_call_count",
                    "priced_call_count",
                    "estimated_cost_usd",
                }
            }
            if run_usage
            else None
        )
    return runs
