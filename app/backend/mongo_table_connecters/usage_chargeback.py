from __future__ import annotations

import hashlib
import io
import json
import math
import uuid
from calendar import monthrange
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from mongo_table_connecters.mongo_connector import get_database
from mongo_table_connecters.usage_analytics import get_usage_analytics
from mongo_table_connecters.usage_pricing import estimate_call_cost, list_price_profiles

db = get_database()
settings_collection = db["usage_chargeback_settings"]
fx_collection = db["usage_chargeback_fx_rates"]
period_collection = db["usage_chargeback_periods"]
audit_collection = db["usage_chargeback_audit"]
usage_collection = db["users_usage"]

ALLOCATION_METHODS = {
    "proportional_estimated_cost",
    "proportional_tokens",
    "equal_active_teams",
}


def list_chargeback_timezones() -> list[str]:
    """Return user-selectable IANA zones supported by this deployment."""

    excluded_names = {"Factory", "localtime", "posixrules"}
    excluded_prefixes = ("posix/", "right/", "SystemV/")
    zones = {
        zone
        for zone in available_timezones()
        if zone not in excluded_names
        and not zone.startswith(excluded_prefixes)
        and zone != "UTC"
    }
    general = sorted(zone for zone in zones if "/" not in zone)
    regional = sorted(zone for zone in zones if "/" in zone)
    return ["UTC", *general, *regional]


def _number(
    value: Any,
    field: str,
    *,
    minimum: float = 0,
    maximum: float = 1_000_000_000,
    nullable: bool = False,
) -> float | None:
    if nullable and value in (None, ""):
        return None
    try:
        result = float(value or 0)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{field} must be numeric") from error
    if not math.isfinite(result) or result < minimum or result > maximum:
        raise ValueError(f"{field} must be between {minimum} and {maximum}")
    return result


def _date(value: Any, field: str, *, required: bool = False) -> datetime | None:
    if value in (None, ""):
        if required:
            raise ValueError(f"{field} is required")
        return None
    if isinstance(value, datetime):
        result = value
    else:
        try:
            result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError as error:
            raise ValueError(f"{field} must be an ISO-8601 date") from error
    if result.tzinfo is None:
        result = result.replace(tzinfo=timezone.utc)
    return result.astimezone(timezone.utc)


def _timezone(value: Any) -> str:
    name = str(value or "UTC").strip()
    try:
        ZoneInfo(name)
    except ZoneInfoNotFoundError as error:
        raise ValueError("timezone must be a valid IANA timezone") from error
    return name


def _month(value: Any) -> str:
    text = str(value or "").strip()
    try:
        parsed = datetime.strptime(text, "%Y-%m")
    except ValueError as error:
        raise ValueError("month must use YYYY-MM") from error
    if parsed.strftime("%Y-%m") != text:
        raise ValueError("month must use YYYY-MM")
    return text


def month_bounds(month: str, timezone_name: str) -> tuple[datetime, datetime, int]:
    period = _month(month)
    zone = ZoneInfo(_timezone(timezone_name))
    year, month_number = (int(item) for item in period.split("-"))
    days = monthrange(year, month_number)[1]
    local_start = datetime(year, month_number, 1, tzinfo=zone)
    if month_number == 12:
        local_end = datetime(year + 1, 1, 1, tzinfo=zone)
    else:
        local_end = datetime(year, month_number + 1, 1, tzinfo=zone)
    return local_start.astimezone(timezone.utc), local_end.astimezone(timezone.utc), days


def _serialize(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: _serialize(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_serialize(item) for item in value]
    return value


def _audit(action: str, *, actor_id: str, details: dict[str, Any]) -> None:
    audit_collection.insert_one({
        "_id": str(uuid.uuid4()),
        "action": action,
        "actor_id": actor_id,
        "details": details,
        "created_at": datetime.now(timezone.utc),
    })


def ensure_usage_chargeback_indexes() -> None:
    fx_collection.create_index(
        [("base_currency", 1), ("quote_currency", 1), ("effective_from", -1)],
        name="chargeback_fx_effective",
    )
    period_collection.create_index(
        [("period_key", 1), ("revision", -1)],
        unique=True,
        name="chargeback_period_revision",
    )
    period_collection.create_index([("status", 1), ("period_start", -1)], name="chargeback_period_status")
    audit_collection.create_index("created_at", name="chargeback_audit_created")


def default_chargeback_settings() -> dict[str, Any]:
    return {
        "_id": "system",
        "schema_version": 1,
        "version": 0,
        "timezone": "UTC",
        "display_currency": "USD",
        "shared_monthly_cost_usd": 0.0,
        "allocation_method": "proportional_estimated_cost",
        "default_markup_percent": 0.0,
        "budget_warning_percent": 80.0,
        "team_rules": [],
        "updated_at": None,
    }


def get_chargeback_settings() -> dict[str, Any]:
    stored = settings_collection.find_one({"_id": "system"})
    return {**default_chargeback_settings(), **stored} if stored else default_chargeback_settings()


def normalize_chargeback_settings(
    payload: dict[str, Any], *, actor_id: str, known_team_ids: set[str]
) -> dict[str, Any]:
    existing = get_chargeback_settings()
    allocation_method = str(
        payload.get("allocation_method") or "proportional_estimated_cost"
    ).strip()
    if allocation_method not in ALLOCATION_METHODS:
        raise ValueError("allocation_method is invalid")
    display_currency = str(payload.get("display_currency") or "USD").strip().upper()
    if display_currency not in {"USD", "THB"}:
        raise ValueError("display_currency must be USD or THB")
    team_rules_payload = payload.get("team_rules") or []
    if not isinstance(team_rules_payload, list) or len(team_rules_payload) > 500:
        raise ValueError("team_rules must be a list with at most 500 entries")
    seen: set[str] = set()
    team_rules = []
    for raw in team_rules_payload:
        if not isinstance(raw, dict):
            raise ValueError("Each team rule must be an object")
        team_id = str(raw.get("team_id") or "").strip()
        if not team_id or team_id not in known_team_ids:
            raise ValueError("Each team rule must reference an active Team")
        if team_id in seen:
            raise ValueError("Each Team may appear only once in team_rules")
        seen.add(team_id)
        team_rules.append({
            "team_id": team_id,
            "monthly_budget_usd": _number(
                raw.get("monthly_budget_usd"),
                "monthly_budget_usd",
                nullable=True,
            ),
            "markup_percent": _number(
                raw.get("markup_percent"),
                "markup_percent",
                minimum=0,
                maximum=1_000,
                nullable=True,
            ),
        })
    return {
        "_id": "system",
        "schema_version": 1,
        "version": int(existing.get("version") or 0) + 1,
        "timezone": _timezone(payload.get("timezone")),
        "display_currency": display_currency,
        "shared_monthly_cost_usd": _number(
            payload.get("shared_monthly_cost_usd"), "shared_monthly_cost_usd"
        ),
        "allocation_method": allocation_method,
        "default_markup_percent": _number(
            payload.get("default_markup_percent"),
            "default_markup_percent",
            minimum=0,
            maximum=1_000,
        ),
        "budget_warning_percent": _number(
            payload.get("budget_warning_percent", 80),
            "budget_warning_percent",
            minimum=1,
            maximum=100,
        ),
        "team_rules": team_rules,
        "updated_at": datetime.now(timezone.utc),
        "updated_by": actor_id,
    }


def save_chargeback_settings(document: dict[str, Any], *, actor_id: str) -> dict[str, Any]:
    settings_collection.replace_one({"_id": "system"}, document, upsert=True)
    _audit(
        "chargeback_settings_updated",
        actor_id=actor_id,
        details={"version": document["version"]},
    )
    return document


def normalize_fx_rate(payload: dict[str, Any], *, actor_id: str) -> dict[str, Any]:
    rate = _number(payload.get("rate"), "rate", minimum=0.000001, maximum=1_000_000)
    effective_from = _date(payload.get("effective_from"), "effective_from", required=True)
    effective_to = _date(payload.get("effective_to"), "effective_to")
    if effective_to and effective_to <= effective_from:
        raise ValueError("effective_to must be later than effective_from")
    source_reference = str(payload.get("source_reference") or "").strip()
    if not source_reference or len(source_reference) > 500:
        raise ValueError("source_reference must contain 1 to 500 characters")
    now = datetime.now(timezone.utc)
    return {
        "_id": str(uuid.uuid4()),
        "schema_version": 1,
        "base_currency": "USD",
        "quote_currency": "THB",
        "rate": rate,
        "effective_from": effective_from,
        "effective_to": effective_to,
        "source_reference": source_reference,
        "enabled": True,
        "created_at": now,
        "created_by": actor_id,
        "retired_at": None,
    }


def create_fx_rate(payload: dict[str, Any], *, actor_id: str) -> dict[str, Any]:
    document = normalize_fx_rate(payload, actor_id=actor_id)
    fx_collection.insert_one(document)
    _audit(
        "chargeback_fx_created",
        actor_id=actor_id,
        details={"fx_rate_id": document["_id"], "effective_from": document["effective_from"]},
    )
    return document


def list_fx_rates() -> list[dict[str, Any]]:
    return list(fx_collection.find({}).sort([("enabled", -1), ("effective_from", -1)]))


def retire_fx_rate(rate_id: str, *, actor_id: str) -> bool:
    now = datetime.now(timezone.utc)
    current = fx_collection.find_one({"_id": rate_id, "enabled": True})
    if not current:
        return False
    existing_end = _date(current.get("effective_to"), "effective_to")
    effective_to = existing_end if existing_end and existing_end < now else now
    result = fx_collection.update_one(
        {"_id": rate_id, "enabled": True},
        {"$set": {
            "enabled": False,
            "effective_to": effective_to,
            "retired_at": now,
            "retired_by": actor_id,
        }},
    )
    if result.modified_count:
        _audit("chargeback_fx_retired", actor_id=actor_id, details={"fx_rate_id": rate_id})
    return result.modified_count == 1


def effective_fx_rate(when: datetime) -> dict[str, Any] | None:
    effective_at = _date(when, "when", required=True)
    candidates = []
    for stored in fx_collection.find({"effective_from": {"$lte": effective_at}}):
        item = dict(stored)
        effective_from = _date(item.get("effective_from"), "effective_from", required=True)
        effective_to = _date(item.get("effective_to"), "effective_to")
        created_at = _date(item.get("created_at"), "created_at") or effective_from
        if effective_to and effective_to <= effective_at:
            continue
        item["effective_from"] = effective_from
        item["effective_to"] = effective_to
        item["created_at"] = created_at
        candidates.append(item)
    if not candidates:
        return None
    return max(candidates, key=lambda item: (item["effective_from"], item["created_at"]))


def _calls(record: dict[str, Any]) -> list[dict[str, Any]]:
    metadata = record.get("metadata") if isinstance(record.get("metadata"), dict) else {}
    calls = [item for item in record.get("model_calls") or [] if isinstance(item, dict)]
    if calls:
        return calls
    return [{
        "provider": metadata.get("provider") or "Unknown",
        "model": metadata.get("model") or "Unknown",
        "prompt_tokens": record.get("tokens_prompt_sum"),
        "completion_tokens": record.get("tokens_completion_sum"),
        "total_tokens": record.get("tokens_total_sum"),
        "usage_status": "reported" if int(record.get("tokens_total_sum") or 0) > 0 else "unavailable",
    }]


def list_missing_price_mappings(
    *, start: datetime, end: datetime, limit: int = 100
) -> list[dict[str, Any]]:
    groups: dict[tuple[str, ...], dict[str, Any]] = {}
    profiles = list_price_profiles()
    for record in usage_collection.find({"create_at": {"$gte": start, "$lt": end}}).sort("create_at", 1):
        metadata = record.get("metadata") if isinstance(record.get("metadata"), dict) else {}
        for call in _calls(record):
            normalized = {
                **call,
                "provider": str(call.get("provider") or metadata.get("provider") or "Unknown"),
                "provider_id": str(call.get("provider_id") or metadata.get("provider_id") or ""),
                "model": str(call.get("actual_model") or call.get("model") or metadata.get("model") or "Unknown"),
                "profile_id": str(call.get("profile_id") or metadata.get("profile_id") or ""),
                "route_type": str(call.get("route_type") or metadata.get("route_type") or "unknown"),
            }
            cost = call.get("cost_snapshot") if isinstance(call.get("cost_snapshot"), dict) else {}
            if not cost or cost.get("estimated_cost_usd") is None:
                cost = estimate_call_cost(normalized, metadata, record.get("create_at"), profiles=profiles)
            if cost.get("estimated_cost_usd") is not None:
                continue
            key = tuple(normalized[field] for field in ("provider", "provider_id", "model", "profile_id", "route_type"))
            row = groups.setdefault(key, {
                "provider": normalized["provider"],
                "provider_id": normalized["provider_id"],
                "model": normalized["model"],
                "profile_id": normalized["profile_id"],
                "profile_name": str(call.get("profile_name") or metadata.get("profile_name") or ""),
                "route_type": normalized["route_type"],
                "calls": 0,
                "tokens": 0,
                "unavailable_calls": 0,
                "first_seen": record.get("create_at"),
                "last_seen": record.get("create_at"),
            })
            row["calls"] += 1
            row["tokens"] += max(0, int(call.get("total_tokens") or 0)) or (
                max(0, int(call.get("prompt_tokens") or 0))
                + max(0, int(call.get("completion_tokens") or 0))
            )
            if str(call.get("usage_status") or "reported") == "unavailable":
                row["unavailable_calls"] += 1
            row["last_seen"] = record.get("create_at")
    return sorted(groups.values(), key=lambda item: (-item["tokens"], -item["calls"]))[:limit]


def _team_rule_map(settings: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        str(item.get("team_id") or ""): item
        for item in settings.get("team_rules") or []
        if isinstance(item, dict) and item.get("team_id")
    }


def _allocation_weights(rows: list[dict[str, Any]], method: str) -> dict[str, float]:
    if not rows:
        return {}
    if method == "equal_active_teams":
        values = {row["team_id"]: 1.0 for row in rows}
    elif method == "proportional_tokens":
        values = {row["team_id"]: float(row.get("total_tokens") or 0) for row in rows}
    else:
        values = {row["team_id"]: float(row.get("variable_cost_usd") or 0) for row in rows}
    total = sum(values.values())
    if total <= 0:
        values = {row["team_id"]: 1.0 for row in rows}
        total = float(len(rows))
    return {key: value / total for key, value in values.items()}


def build_chargeback_summary(
    month: str,
    *,
    now: datetime | None = None,
    settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)
    config = settings or get_chargeback_settings()
    start, end, days_in_month = month_bounds(month, str(config.get("timezone") or "UTC"))
    effective_end = min(end, current_time)
    query = {"delete_at": None, "create_at": {"$gte": start, "$lt": effective_end}}
    analytics = get_usage_analytics(query, bucket="day", reprice_unpriced=True)
    overview = analytics.get("overview") or {}
    team_rows: dict[str, dict[str, Any]] = {}

    for row in (analytics.get("breakdowns") or {}).get("teams") or []:
        team_id = str(row.get("key") or "unknown")
        team_rows[team_id] = {
            "team_id": team_id,
            "team_name": str(row.get("label") or "Unknown / legacy"),
            "requests": int(row.get("requests") or 0),
            "model_calls": int(row.get("model_calls") or 0),
            "total_tokens": int(row.get("total_tokens") or 0),
            "llm_cost_usd": round(float(row.get("estimated_cost_usd") or 0), 8),
            "audio_cost_usd": 0.0,
            "unpriced_model_calls": int(row.get("unpriced_model_calls") or 0),
        }
    for row in (analytics.get("audio_breakdowns") or {}).get("teams") or []:
        team_id = str(row.get("key") or "unknown")
        target = team_rows.setdefault(team_id, {
            "team_id": team_id,
            "team_name": str(row.get("label") or "Unknown / legacy"),
            "requests": 0,
            "model_calls": 0,
            "total_tokens": 0,
            "llm_cost_usd": 0.0,
            "audio_cost_usd": 0.0,
            "unpriced_model_calls": 0,
        })
        target["audio_cost_usd"] = round(float(row.get("estimated_cost_usd") or 0), 8)
        target["audio_requests"] = int(row.get("requests") or 0)
        target["unpriced_audio_requests"] = int(row.get("unpriced_requests") or 0)

    team_rules = _team_rule_map(config)
    team_names = {
        str(item.get("_id")): str(item.get("name") or item.get("_id"))
        for item in db["teams"].find({"delete_at": None}, {"_id": 1, "name": 1})
    }
    for team_id in team_rules:
        team_rows.setdefault(team_id, {
            "team_id": team_id,
            "team_name": team_names.get(team_id, team_id),
            "requests": 0,
            "model_calls": 0,
            "total_tokens": 0,
            "llm_cost_usd": 0.0,
            "audio_cost_usd": 0.0,
            "unpriced_model_calls": 0,
            "audio_requests": 0,
            "unpriced_audio_requests": 0,
        })

    rows = list(team_rows.values())
    for row in rows:
        row["variable_cost_usd"] = round(
            float(row.get("llm_cost_usd") or 0) + float(row.get("audio_cost_usd") or 0), 8
        )

    local_now = current_time.astimezone(ZoneInfo(str(config.get("timezone") or "UTC")))
    selected_month = _month(month)
    current_month = local_now.strftime("%Y-%m")
    is_current = selected_month == current_month
    is_complete = end <= current_time
    if is_current:
        elapsed_seconds = max(1.0, (effective_end - start).total_seconds())
        total_seconds = max(1.0, (end - start).total_seconds())
        progress = min(1.0, elapsed_seconds / total_seconds)
    elif is_complete:
        progress = 1.0
    else:
        progress = 0.0
    forecast_factor = (1 / progress) if is_current and progress > 0 else (1.0 if is_complete else 0.0)
    shared_monthly = float(config.get("shared_monthly_cost_usd") or 0)
    shared_recognized = shared_monthly * progress if is_current else (shared_monthly if is_complete else 0.0)
    weights = _allocation_weights(rows, str(config.get("allocation_method") or "proportional_estimated_cost"))
    fx_when = (effective_end - timedelta(microseconds=1)) if effective_end > start else start
    fx = effective_fx_rate(fx_when)
    fx_value = float(fx.get("rate") or 0) if fx else None

    for row in rows:
        rule = team_rules.get(row["team_id"], {})
        markup = rule.get("markup_percent")
        if markup is None:
            markup = float(config.get("default_markup_percent") or 0)
        budget = rule.get("monthly_budget_usd")
        weight = weights.get(row["team_id"], 0.0)
        shared_actual = shared_recognized * weight
        shared_forecast = shared_monthly * weight if (is_current or is_complete) else 0.0
        variable_actual = float(row["variable_cost_usd"])
        variable_forecast = variable_actual * forecast_factor
        subtotal_actual = variable_actual + shared_actual
        subtotal_forecast = variable_forecast + shared_forecast
        markup_actual = subtotal_actual * float(markup) / 100
        markup_forecast = subtotal_forecast * float(markup) / 100
        total_actual = subtotal_actual + markup_actual
        total_forecast = subtotal_forecast + markup_forecast
        row.update({
            "allocation_weight_percent": round(weight * 100, 4),
            "shared_cost_usd": round(shared_actual, 8),
            "forecast_shared_cost_usd": round(shared_forecast, 8),
            "markup_percent": float(markup),
            "markup_usd": round(markup_actual, 8),
            "forecast_markup_usd": round(markup_forecast, 8),
            "chargeback_usd": round(total_actual, 8),
            "forecast_chargeback_usd": round(total_forecast, 8),
            "budget_usd": budget,
            "forecast_budget_percent": (
                round(total_forecast * 100 / float(budget), 2) if budget not in (None, 0) else None
            ),
            "chargeback_thb": round(total_actual * fx_value, 2) if fx_value else None,
            "forecast_chargeback_thb": round(total_forecast * fx_value, 2) if fx_value else None,
        })

    rows.sort(key=lambda item: (-float(item["forecast_chargeback_usd"]), item["team_name"].lower()))
    total_actual = sum(float(row["chargeback_usd"]) for row in rows)
    total_forecast = sum(float(row["forecast_chargeback_usd"]) for row in rows)

    def supporting_breakdown(kind: str) -> list[dict[str, Any]]:
        return [
            {
                "key": str(row.get("key") or "unknown"),
                "label": str(row.get("label") or "Unknown / legacy"),
                "requests": int(row.get("requests") or 0),
                "model_calls": int(row.get("model_calls") or 0),
                "total_tokens": int(row.get("total_tokens") or 0),
                "estimated_variable_cost_usd": round(float(row.get("estimated_cost_usd") or 0), 8),
                "estimated_variable_cost_thb": (
                    round(float(row.get("estimated_cost_usd") or 0) * fx_value, 2)
                    if fx_value
                    else None
                ),
                "usage_coverage_percent": float(row.get("usage_coverage_percent") or 0),
                "pricing_coverage_percent": float(row.get("pricing_coverage_percent") or 0),
            }
            for row in (analytics.get("breakdowns") or {}).get(kind) or []
        ]

    return {
        "period": {
            "key": selected_month,
            "start": start,
            "end": end,
            "effective_end": effective_end,
            "days": days_in_month,
            "progress_percent": round(progress * 100, 2),
            "is_current": is_current,
            "is_complete": is_complete,
        },
        "overview": {
            "requests": int(overview.get("requests") or 0),
            "model_calls": int(overview.get("model_calls") or 0),
            "total_tokens": int(overview.get("total_tokens") or 0),
            "usage_coverage_percent": float(overview.get("usage_coverage_percent") or 0),
            "pricing_coverage_percent": float(overview.get("pricing_coverage_percent") or 0),
            "unpriced_model_calls": int(overview.get("unpriced_model_calls") or 0),
            "unpriced_audio_requests": int(overview.get("unpriced_audio_requests") or 0),
            "repriced_model_calls": int(overview.get("repriced_model_calls") or 0),
            "variable_cost_usd": round(
                float(overview.get("estimated_cost_usd") or 0)
                + float(overview.get("audio_estimated_cost_usd") or 0),
                8,
            ),
            "shared_cost_usd": round(shared_recognized, 8),
            "chargeback_usd": round(total_actual, 8),
            "forecast_chargeback_usd": round(total_forecast, 8),
            "chargeback_thb": round(total_actual * fx_value, 2) if fx_value else None,
            "forecast_chargeback_thb": round(total_forecast * fx_value, 2) if fx_value else None,
        },
        "fx_rate": (
            {
                "_id": str(fx.get("_id") or ""),
                "rate": fx_value,
                "effective_from": fx.get("effective_from"),
                "source_reference": fx.get("source_reference"),
            }
            if fx
            else None
        ),
        "settings_version": int(config.get("version") or 0),
        "allocation_method": config.get("allocation_method"),
        "teams": rows,
        "users": supporting_breakdown("users"),
        "agents": supporting_breakdown("agents"),
    }


def list_chargeback_periods() -> list[dict[str, Any]]:
    return list(period_collection.find({}).sort([("period_start", -1), ("revision", -1)]))


def close_chargeback_period(
    month: str,
    *,
    confirmation: str,
    actor_id: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    period_key = _month(month)
    if confirmation != f"CLOSE {period_key}":
        raise ValueError(f"Type CLOSE {period_key} to confirm")
    current_time = _date(
        now or datetime.now(timezone.utc), "now", required=True
    )
    settings = get_chargeback_settings()
    _start, end, _days = month_bounds(period_key, str(settings.get("timezone") or "UTC"))
    if end > current_time:
        raise ValueError("Only a completed month can be closed")
    if period_collection.find_one({"period_key": period_key, "status": "closed"}):
        raise ValueError("This month already has a closed chargeback period")
    summary = build_chargeback_summary(period_key, now=current_time, settings=settings)
    overview = summary["overview"]
    if overview["model_calls"] and float(overview["usage_coverage_percent"]) < 100:
        raise ValueError("Usage coverage must be 100% before closing the period")
    if overview["model_calls"] and float(overview["pricing_coverage_percent"]) < 100:
        raise ValueError("Pricing coverage must be 100% before closing the period")
    if int(overview["unpriced_audio_requests"] or 0):
        raise ValueError("All successful audio usage must be priced before closing the period")
    if settings.get("display_currency") == "THB" and not summary.get("fx_rate"):
        raise ValueError("A USD/THB rate covering the period is required before closing")
    latest = period_collection.find_one({"period_key": period_key}, sort=[("revision", -1)])
    revision = int((latest or {}).get("revision") or 0) + 1
    now_value = datetime.now(timezone.utc)
    hash_payload = {
        "period_key": period_key,
        "revision": revision,
        "settings": _serialize(settings),
        "summary": _serialize(summary),
    }
    digest = hashlib.sha256(
        json.dumps(hash_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    document = {
        "_id": str(uuid.uuid4()),
        "schema_version": 1,
        "period_key": period_key,
        "revision": revision,
        "status": "closed",
        "period_start": summary["period"]["start"],
        "period_end": summary["period"]["end"],
        "timezone": settings.get("timezone"),
        "display_currency": settings.get("display_currency"),
        "settings_snapshot": settings,
        "summary": summary,
        "snapshot_sha256": digest,
        "closed_at": now_value,
        "closed_by": actor_id,
        "voided_at": None,
    }
    period_collection.insert_one(document)
    _audit(
        "chargeback_period_closed",
        actor_id=actor_id,
        details={"period_id": document["_id"], "period_key": period_key, "revision": revision, "snapshot_sha256": digest},
    )
    return document


def void_chargeback_period(
    period_id: str,
    *,
    reason: str,
    confirmation: str,
    actor_id: str,
) -> bool:
    current = period_collection.find_one({"_id": period_id, "status": "closed"})
    if not current:
        return False
    period_key = str(current.get("period_key") or "")
    if confirmation != f"VOID {period_key}":
        raise ValueError(f"Type VOID {period_key} to confirm")
    normalized_reason = str(reason or "").strip()
    if len(normalized_reason) < 3 or len(normalized_reason) > 500:
        raise ValueError("reason must contain 3 to 500 characters")
    now = datetime.now(timezone.utc)
    result = period_collection.update_one(
        {"_id": period_id, "status": "closed"},
        {"$set": {
            "status": "voided",
            "voided_at": now,
            "voided_by": actor_id,
            "void_reason": normalized_reason,
        }},
    )
    if result.modified_count:
        _audit(
            "chargeback_period_voided",
            actor_id=actor_id,
            details={"period_id": period_id, "period_key": period_key, "reason": normalized_reason},
        )
    return result.modified_count == 1


def get_chargeback_period(period_id: str) -> dict[str, Any] | None:
    return period_collection.find_one({"_id": period_id})


def chargeback_finance_xlsx(period: dict[str, Any]) -> bytes:
    summary = period.get("summary") if isinstance(period.get("summary"), dict) else {}
    overview = summary.get("overview") if isinstance(summary.get("overview"), dict) else {}
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Summary"
    sheet.append(["InsightSphere Closed Chargeback Period"])
    sheet.append(["Period", period.get("period_key")])
    sheet.append(["Revision", period.get("revision")])
    sheet.append(["Status", period.get("status")])
    sheet.append(["Snapshot SHA-256", period.get("snapshot_sha256")])
    sheet.append(["Timezone", period.get("timezone")])
    sheet.append(["Display currency", period.get("display_currency")])
    sheet.append(["Model calls", overview.get("model_calls")])
    sheet.append(["Total tokens", overview.get("total_tokens")])
    sheet.append(["Usage coverage (%)", overview.get("usage_coverage_percent")])
    sheet.append(["Pricing coverage (%)", overview.get("pricing_coverage_percent")])
    sheet.append(["Variable cost (USD)", overview.get("variable_cost_usd")])
    sheet.append(["Shared cost (USD)", overview.get("shared_cost_usd")])
    sheet.append(["Closed chargeback (USD)", overview.get("chargeback_usd")])
    sheet.append(["Closed chargeback (THB)", overview.get("chargeback_thb")])

    teams = workbook.create_sheet("Team Chargeback")
    team_fields = [
        "Team ID", "Team", "Requests", "Model calls", "Tokens", "LLM cost USD",
        "Audio cost USD", "Shared cost USD", "Markup %", "Markup USD",
        "Chargeback USD", "Chargeback THB", "Budget USD", "Budget usage %",
    ]
    teams.append(team_fields)
    for row in summary.get("teams") or []:
        teams.append([_xlsx_value(value) for value in [
            row.get("team_id"), row.get("team_name"), row.get("requests"),
            row.get("model_calls"), row.get("total_tokens"), row.get("llm_cost_usd"),
            row.get("audio_cost_usd"), row.get("shared_cost_usd"), row.get("markup_percent"),
            row.get("markup_usd"), row.get("chargeback_usd"), row.get("chargeback_thb"),
            row.get("budget_usd"), row.get("forecast_budget_percent"),
        ]])

    for key, title in (("users", "User Usage Allocation"), ("agents", "Agent Usage Allocation")):
        allocation = workbook.create_sheet(title)
        allocation.append([
            "ID", "Name", "Requests", "Model calls", "Tokens",
            "Estimated variable cost USD", "Estimated variable cost THB",
            "Usage coverage %", "Pricing coverage %",
        ])
        for row in summary.get(key) or []:
            allocation.append([_xlsx_value(value) for value in [
                row.get("key"), row.get("label"), row.get("requests"),
                row.get("model_calls"), row.get("total_tokens"),
                row.get("estimated_variable_cost_usd"), row.get("estimated_variable_cost_thb"),
                row.get("usage_coverage_percent"), row.get("pricing_coverage_percent"),
            ]])

    evidence = workbook.create_sheet("Data Quality")
    evidence.append(["Metric", "Value"])
    for key in (
        "usage_coverage_percent",
        "pricing_coverage_percent",
        "unpriced_model_calls",
        "unpriced_audio_requests",
        "repriced_model_calls",
    ):
        evidence.append([key, overview.get(key)])
    evidence.append(["FX rate ID", (summary.get("fx_rate") or {}).get("_id")])
    evidence.append(["FX rate", (summary.get("fx_rate") or {}).get("rate")])
    evidence.append(["Settings version", summary.get("settings_version")])
    evidence.append(["Allocation method", summary.get("allocation_method")])

    for worksheet in workbook.worksheets:
        worksheet.freeze_panes = "A2"
        for cell in worksheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="4472C4")
        for index, column in enumerate(worksheet.columns, start=1):
            width = min(50, max(12, max(len(str(cell.value or "")) for cell in column) + 2))
            worksheet.column_dimensions[get_column_letter(index)].width = width
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def serialize_chargeback(document: dict[str, Any]) -> dict[str, Any]:
    hidden = {"created_by", "updated_by", "retired_by", "closed_by", "voided_by"}

    def clean(value: Any) -> Any:
        if isinstance(value, datetime):
            return value.isoformat()
        if isinstance(value, dict):
            return {key: clean(item) for key, item in value.items() if key not in hidden}
        if isinstance(value, list):
            return [clean(item) for item in value]
        return value

    return clean(document)


def _xlsx_value(value: Any) -> Any:
    if isinstance(value, str) and value[:1] in {"=", "+", "-", "@"}:
        return f"'{value}"
    return value
