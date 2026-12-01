from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from mongo_table_connecters.mongo_connector import get_database

collection = get_database()["audio_usage"]


def _identity(value: object) -> dict[str, str]:
    if not isinstance(value, dict):
        return {"_id": "", "name": ""}
    return {
        "_id": str(value.get("_id") or ""),
        "name": str(value.get("name") or value.get("email") or "")[:200],
    }


def record_audio_usage(
    *,
    operation: str,
    profile: dict[str, Any],
    user: dict[str, Any],
    team: dict[str, Any] | None = None,
    agent_id: str = "",
    agent_name: str = "",
    audio_seconds: float = 0,
    measured_seconds: float | None = None,
    provider_reported_seconds: float | None = None,
    billed_seconds: float | None = None,
    duration_source: str = "unknown",
    billing_duration_source: str = "unknown",
    characters: int = 0,
    input_bytes: int = 0,
    output_bytes: int = 0,
    latency_ms: int = 0,
    status: str = "success",
    error_code: str = "",
) -> dict[str, Any]:
    if operation not in {"transcription", "speech"}:
        raise ValueError("Audio operation must be transcription or speech")
    normalized_status = str(status or "success").strip().lower()
    if normalized_status not in {"success", "failed"}:
        raise ValueError("Audio usage status must be success or failed")
    measured = max(
        0.0,
        float(audio_seconds if measured_seconds is None else measured_seconds),
    )
    provider_seconds = max(0.0, float(provider_reported_seconds or 0))
    billable = max(
        0.0,
        float(
            provider_seconds or measured
            if billed_seconds is None
            else billed_seconds
        ),
    )
    seconds = max(0.0, float(audio_seconds or measured or provider_seconds or 0))
    character_count = max(0, int(characters or 0))
    price = (
        profile.get("transcription_price_per_minute_usd")
        if operation == "transcription"
        else profile.get("speech_price_per_1m_characters_usd")
    )
    estimated_cost_usd = None
    if normalized_status == "success" and price is not None and (
        billable > 0 if operation == "transcription" else character_count > 0
    ):
        units = billable / 60 if operation == "transcription" else character_count / 1_000_000
        estimated_cost_usd = round(float(price) * units, 8)
    item = {
        "_id": str(uuid.uuid4()),
        "operation": operation,
        "status": normalized_status,
        "error_code": str(error_code or "")[:100],
        "profile": {"_id": str(profile.get("_id") or ""), "name": str(profile.get("name") or "")},
        "provider": str(profile.get("provider_type") or ""),
        "route_type": str(profile.get("route_type") or "direct"),
        "gateway_adapter": str(profile.get("gateway_adapter") or "generic_openai"),
        "model": str(
            profile.get("transcription_model") if operation == "transcription" else profile.get("speech_model")
        ),
        "user": _identity(user),
        "team": _identity(team),
        "agent": {"_id": str(agent_id or ""), "name": str(agent_name or "")[:200]},
        "audio_seconds": seconds,
        "measured_seconds": measured,
        "provider_reported_seconds": provider_seconds,
        "billed_seconds": billable,
        "duration_source": str(duration_source or "unknown")[:50],
        "billing_duration_source": str(billing_duration_source or "unknown")[:50],
        "characters": character_count,
        "input_bytes": max(0, int(input_bytes or 0)),
        "output_bytes": max(0, int(output_bytes or 0)),
        "latency_ms": max(0, int(latency_ms or 0)),
        "pricing": {
            "currency": "USD",
            "unit_price": price,
            "basis": "minute" if operation == "transcription" else "1m_characters",
            "estimated_cost_usd": estimated_cost_usd,
        },
        "create_at": datetime.now(timezone.utc),
    }
    collection.insert_one(item)
    return item


def ensure_audio_usage_indexes() -> None:
    collection.create_index("create_at", name="audio_usage_created")
    collection.create_index([("user._id", 1), ("create_at", -1)], name="audio_usage_user_created")
    collection.create_index([("team._id", 1), ("create_at", -1)], name="audio_usage_team_created")
