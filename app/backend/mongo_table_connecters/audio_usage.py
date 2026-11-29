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
    characters: int = 0,
    input_bytes: int = 0,
    output_bytes: int = 0,
    latency_ms: int = 0,
) -> dict[str, Any]:
    if operation not in {"transcription", "speech"}:
        raise ValueError("Audio operation must be transcription or speech")
    seconds = max(0.0, float(audio_seconds or 0))
    character_count = max(0, int(characters or 0))
    price = (
        profile.get("transcription_price_per_minute_usd")
        if operation == "transcription"
        else profile.get("speech_price_per_1m_characters_usd")
    )
    estimated_cost_usd = None
    if price is not None and (seconds > 0 if operation == "transcription" else character_count > 0):
        units = seconds / 60 if operation == "transcription" else character_count / 1_000_000
        estimated_cost_usd = round(float(price) * units, 8)
    item = {
        "_id": str(uuid.uuid4()),
        "operation": operation,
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
