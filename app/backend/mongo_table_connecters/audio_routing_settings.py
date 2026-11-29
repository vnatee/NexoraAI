from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from mongo_table_connecters.mongo_connector import get_database

SETTINGS_ID = "audio_routing"
ROUTING_MODES = {"allow_direct", "gateway_required", "direct_only"}
ROUTE_TYPES = {"direct", "enterprise_gateway"}
GATEWAY_ADAPTERS = {"generic_openai", "mulesoft", "litellm"}

collection = get_database()["application_settings"]


def normalize_audio_routing_settings(payload: object) -> dict[str, str]:
    if not isinstance(payload, dict):
        raise ValueError("Audio routing settings must be an object")
    mode = str(payload.get("mode") or "allow_direct").strip().lower()
    if mode not in ROUTING_MODES:
        raise ValueError("Audio routing mode must allow direct, require a gateway, or allow direct only")
    return {"mode": mode}


def get_audio_routing_settings() -> dict[str, Any]:
    stored = collection.find_one({"_id": SETTINGS_ID}) or {}
    return {"_id": SETTINGS_ID, **normalize_audio_routing_settings(stored)}


def save_audio_routing_settings(payload: object, *, actor_id: str) -> dict[str, Any]:
    normalized = normalize_audio_routing_settings(payload)
    document = {
        "_id": SETTINGS_ID,
        **normalized,
        "updated_at": datetime.now(timezone.utc),
        "updated_by": str(actor_id or ""),
    }
    collection.replace_one({"_id": SETTINGS_ID}, document, upsert=True)
    return document


def normalize_route_type(value: object) -> str:
    route_type = str(value or "direct").strip().lower()
    if route_type not in ROUTE_TYPES:
        raise ValueError("Audio route must be direct or enterprise_gateway")
    return route_type


def normalize_gateway_adapter(value: object, route_type: str) -> str:
    adapter = str(value or "generic_openai").strip().lower()
    if adapter not in GATEWAY_ADAPTERS:
        raise ValueError("Audio gateway adapter must be generic_openai, mulesoft, or litellm")
    return adapter if route_type == "enterprise_gateway" else "generic_openai"


def audio_profile_allowed(profile: dict[str, Any], settings: dict[str, Any] | None = None) -> bool:
    mode = str((settings or get_audio_routing_settings()).get("mode") or "allow_direct")
    route_type = normalize_route_type(profile.get("route_type"))
    if mode == "gateway_required":
        return route_type == "enterprise_gateway"
    if mode == "direct_only":
        return route_type == "direct"
    return True
