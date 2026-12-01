from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from core.provider_secrets import decrypt_provider_secret, encrypt_provider_secret
from mongo_table_connecters.audio_routing_settings import (
    normalize_gateway_adapter,
    normalize_route_type,
)
from mongo_table_connecters.mongo_connector import get_database

collection = get_database()["audio_profiles"]
AUTH_TYPES = {"none", "bearer", "api_key_header", "client_credentials_headers"}
AUDIO_API_STYLES = {"openai_v1", "azure_deployment"}
HEADER_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$")
AZURE_DEPLOYMENT_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
AZURE_API_VERSION = re.compile(r"^\d{4}-\d{2}-\d{2}(?:-preview)?$")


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


def _bounded_integer(
    value: object, *, default: int, minimum: int, maximum: int, label: str
) -> int:
    try:
        result = int(value if value not in (None, "") else default)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{label} must be a whole number") from error
    if result < minimum or result > maximum:
        raise ValueError(f"{label} must be between {minimum} and {maximum}")
    return result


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


def _safe_header_name(value: object, default: str) -> str:
    header = str(value or default).strip()
    if not HEADER_NAME.fullmatch(header):
        raise ValueError("Audio authentication header names may contain only letters, numbers, hyphens, and underscores")
    return header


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
    api_style = str(payload.get("api_style") or current.get("api_style") or "openai_v1").strip().lower()
    if api_style not in AUDIO_API_STYLES:
        raise ValueError("Audio API style must be openai_v1 or azure_deployment")
    supports_input = payload.get("supports_input", current.get("supports_input", True)) is not False
    supports_output = payload.get("supports_output", current.get("supports_output", True)) is not False
    if not supports_input and not supports_output:
        raise ValueError("Audio profile must support input, output, or both")
    route_type = normalize_route_type(payload.get("route_type", current.get("route_type")))
    gateway_adapter = normalize_gateway_adapter(
        payload.get("gateway_adapter", current.get("gateway_adapter")), route_type
    )

    transcription_model = str(
        payload.get("transcription_model") or current.get("transcription_model") or ""
    ).strip()
    speech_model = str(payload.get("speech_model") or current.get("speech_model") or "").strip()
    if supports_input and not transcription_model:
        raise ValueError("Transcription model is required when audio input is enabled")
    if supports_output and not speech_model:
        raise ValueError("Speech model is required when audio output is enabled")
    azure_api_version = str(
        payload.get("azure_api_version") or current.get("azure_api_version") or ""
    ).strip()
    if api_style == "azure_deployment":
        if not AZURE_API_VERSION.fullmatch(azure_api_version):
            raise ValueError("Azure API version must use YYYY-MM-DD or YYYY-MM-DD-preview")
        for deployment in (transcription_model if supports_input else "", speech_model if supports_output else ""):
            if deployment and not AZURE_DEPLOYMENT_NAME.fullmatch(deployment):
                raise ValueError("Azure Audio deployment names may contain only letters, numbers, dots, hyphens, and underscores")

    api_key_ciphertext = current.get("api_key_ciphertext")
    if payload.get("clear_api_key") is True:
        api_key_ciphertext = None
    elif str(payload.get("api_key") or "").strip():
        api_key_ciphertext = encrypt_provider_secret(str(payload["api_key"]).strip())
    auth_type = str(
        payload.get("auth_type")
        or current.get("auth_type")
        or ("bearer" if api_key_ciphertext else "none")
    ).strip().lower()
    if auth_type not in AUTH_TYPES:
        raise ValueError("Audio authentication must be none, bearer, api_key_header, or client_credentials_headers")
    if api_style == "azure_deployment" and auth_type == "none":
        raise ValueError("Azure deployment API requires API key or Bearer authentication")
    credential_id = str(payload.get("credential_id", current.get("credential_id") or "")).strip()[:500]
    if auth_type == "client_credentials_headers" and not credential_id:
        raise ValueError("Client ID is required for client credential headers")
    api_key_header = _safe_header_name(
        payload.get("api_key_header", current.get("api_key_header")), "X-API-Key"
    )
    client_id_header = _safe_header_name(
        payload.get("client_id_header", current.get("client_id_header")), "client_id"
    )
    client_secret_header = _safe_header_name(
        payload.get("client_secret_header", current.get("client_secret_header")), "client_secret"
    )
    if auth_type != "none" and not api_key_ciphertext:
        raise ValueError("A secret is required for the selected Audio authentication")
    base_url = _safe_base_url(payload.get("base_url") or current.get("base_url"))
    parsed_base_url = urlparse(base_url)
    if api_style == "azure_deployment" and (
        parsed_base_url.scheme != "https" or parsed_base_url.path not in {"", "/"}
    ):
        raise ValueError("Azure deployment API requires an HTTPS resource endpoint without a path")

    return {
        "name": name,
        "provider_type": provider_type,
        "api_style": api_style,
        "azure_api_version": azure_api_version if api_style == "azure_deployment" else "",
        "route_type": route_type,
        "gateway_adapter": gateway_adapter,
        "base_url": base_url,
        "transcription_path": _safe_path(
            payload.get("transcription_path") or current.get("transcription_path"),
            "/audio/transcriptions",
        ),
        "speech_path": _safe_path(
            payload.get("speech_path") or current.get("speech_path"),
            "/audio/speech",
        ),
        "transcription_model": transcription_model,
        "max_transcription_seconds": _bounded_integer(
            payload.get(
                "max_transcription_seconds",
                current.get("max_transcription_seconds"),
            ),
            default=600,
            minimum=10,
            maximum=3600,
            label="Maximum transcription duration",
        ),
        "transcription_timeout_seconds": _bounded_integer(
            payload.get(
                "transcription_timeout_seconds",
                current.get("transcription_timeout_seconds"),
            ),
            default=120,
            minimum=10,
            maximum=900,
            label="Transcription timeout",
        ),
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
        "auth_type": auth_type,
        "credential_id": credential_id if auth_type == "client_credentials_headers" else "",
        "api_key_header": api_key_header,
        "client_id_header": client_id_header,
        "client_secret_header": client_secret_header,
        "api_key_ciphertext": api_key_ciphertext,
    }


def serialize_audio_profile(profile: dict[str, Any]) -> dict[str, Any]:
    public = {
        key: value.isoformat() if isinstance(value, datetime) else value
        for key, value in profile.items()
        if key != "api_key_ciphertext"
    }
    public.setdefault("route_type", "direct")
    public.setdefault("gateway_adapter", "generic_openai")
    public.setdefault("api_style", "openai_v1")
    public.setdefault("auth_type", "bearer" if profile.get("api_key_ciphertext") else "none")
    public.setdefault("max_transcription_seconds", 600)
    public.setdefault("transcription_timeout_seconds", 120)
    return public | {"has_api_key": bool(profile.get("api_key_ciphertext"))}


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
