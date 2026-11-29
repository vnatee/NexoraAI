from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from core.provider_secrets import decrypt_provider_secret, encrypt_provider_secret
from mongo_table_connecters.mongo_connector import get_database

collection = get_database()["audio_profiles"]


def _non_negative_price(value: object, label: str) -> float | None:
    if value in (None, ""):
        return None
    try:
        price = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{label} must be a number") from error
    if price < 0:
        raise ValueError(f"{label} must be zero or greater")
    return round(price, 8)


def _safe_base_url(value: object) -> str:
    base_url = str(value or "").strip().rstrip("/")
    parsed = urlparse(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Audio provider requires an HTTP(S) base URL")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Audio base URL must not contain credentials, query parameters, or fragments")
    return base_url


def _safe_path(value: object, default: str) -> str:
    path = str(value or default).strip()
    if not path.startswith("/") or "://" in path or "?" in path or "#" in path:
        raise ValueError("Audio API paths must be absolute paths without URLs, queries, or fragments")
    if any(part == ".." for part in path.split("/")):
        raise ValueError("Audio API paths must not contain parent traversal")
    return path


def normalize_audio_profile(payload: object, existing: dict[str, Any] | None = None) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("Audio profile payload must be an object")
    current = existing or {}
    name = str(payload.get("name") or current.get("name") or "").strip()
    if not name or len(name) > 120:
        raise ValueError("Audio profile name must contain 1 to 120 characters")
    provider_type = str(payload.get("provider_type") or current.get("provider_type") or "").strip().lower()
    if provider_type != "openai_compatible":
        raise ValueError("Audio provider type must be openai_compatible")
    supports_input = payload.get("supports_input", current.get("supports_input", True)) is not False
    supports_output = payload.get("supports_output", current.get("supports_output", True)) is not False
    if not supports_input and not supports_output:
        raise ValueError("Audio profile must support input, output, or both")

    transcription_model = str(
        payload.get("transcription_model") or current.get("transcription_model") or ""
    ).strip()
    speech_model = str(payload.get("speech_model") or current.get("speech_model") or "").strip()
    if supports_input and not transcription_model:
        raise ValueError("Transcription model is required when audio input is enabled")
    if supports_output and not speech_model:
        raise ValueError("Speech model is required when audio output is enabled")

    api_key_ciphertext = current.get("api_key_ciphertext")
    if payload.get("clear_api_key") is True:
        api_key_ciphertext = None
    elif str(payload.get("api_key") or "").strip():
        api_key_ciphertext = encrypt_provider_secret(str(payload["api_key"]).strip())

    return {
        "name": name,
        "provider_type": provider_type,
        "base_url": _safe_base_url(payload.get("base_url") or current.get("base_url")),
        "transcription_path": _safe_path(
            payload.get("transcription_path") or current.get("transcription_path"),
            "/audio/transcriptions",
        ),
        "speech_path": _safe_path(
            payload.get("speech_path") or current.get("speech_path"),
            "/audio/speech",
        ),
        "transcription_model": transcription_model,
        "speech_model": speech_model,
        "voice": str(payload.get("voice") or current.get("voice") or "alloy").strip()[:100],
        "transcription_price_per_minute_usd": _non_negative_price(
            payload.get(
                "transcription_price_per_minute_usd",
                current.get("transcription_price_per_minute_usd"),
            ),
            "Transcription price per minute",
        ),
        "speech_price_per_1m_characters_usd": _non_negative_price(
            payload.get(
                "speech_price_per_1m_characters_usd",
                current.get("speech_price_per_1m_characters_usd"),
            ),
            "Speech price per 1M characters",
        ),
        "supports_input": supports_input,
        "supports_output": supports_output,
        "enabled": payload.get("enabled", current.get("enabled", True)) is not False,
        "is_default": payload.get("is_default", current.get("is_default", False)) is True,
        "api_key_ciphertext": api_key_ciphertext,
    }


def serialize_audio_profile(profile: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value.isoformat() if isinstance(value, datetime) else value
        for key, value in profile.items()
        if key != "api_key_ciphertext"
    } | {"has_api_key": bool(profile.get("api_key_ciphertext"))}


def decrypt_audio_api_key(profile: dict[str, Any]) -> str:
    return decrypt_provider_secret(profile.get("api_key_ciphertext")) or ""


def list_audio_profiles() -> list[dict[str, Any]]:
    return list(collection.find({"delete_at": None}).sort("name", 1))


def get_audio_profile(profile_id: str) -> dict[str, Any] | None:
    return collection.find_one({"_id": profile_id, "delete_at": None})


def save_audio_profile(data: dict[str, Any], profile_id: str = "") -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    resolved_id = profile_id or str(uuid.uuid4())
    if data.get("is_default") is True:
        collection.update_many(
            {"_id": {"$ne": resolved_id}, "delete_at": None},
            {"$set": {"is_default": False, "updated_at": now}},
        )
    if profile_id:
        collection.update_one(
            {"_id": profile_id, "delete_at": None},
            {"$set": {**data, "updated_at": now}},
        )
        return get_audio_profile(profile_id) or {"_id": profile_id, **data}
    item = {
        "_id": resolved_id,
        **data,
        "created_at": now,
        "updated_at": now,
        "delete_at": None,
    }
    collection.insert_one(item)
    return item


def delete_audio_profile(profile_id: str) -> bool:
    result = collection.update_one(
        {"_id": profile_id, "delete_at": None},
        {"$set": {"enabled": False, "delete_at": datetime.now(timezone.utc)}},
    )
    return result.modified_count == 1


def ensure_audio_profile_indexes() -> None:
    collection.create_index([("delete_at", 1), ("name", 1)], name="audio_profiles_active_name")
