from __future__ import annotations

import base64
import hashlib
import io
from datetime import datetime, timezone
from typing import Any

from PIL import Image, ImageOps, UnidentifiedImageError

from mongo_table_connecters.mongo_connector import get_database

collection = get_database()["ui_branding"]
audit_collection = get_database()["ui_branding_audit_events"]
SYSTEM_BRANDING_ID = "system"
MAX_UPLOAD_BYTES = 2 * 1024 * 1024
MAX_SOURCE_PIXELS = 16_000_000
SUPPORTED_FORMATS = {"PNG", "JPEG", "WEBP"}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def normalize_image(raw: bytes, *, purpose: str) -> tuple[bytes, str, int, int]:
    if not raw:
        raise ValueError("Select an image file")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("Image must be 2 MB or smaller")
    if purpose not in {"logo", "agent_icon"}:
        raise ValueError("Unknown image purpose")
    try:
        with Image.open(io.BytesIO(raw)) as source:
            if str(source.format or "").upper() not in SUPPORTED_FORMATS:
                raise ValueError("Image must be PNG, JPEG, or WebP")
            width, height = source.size
            if width < 1 or height < 1 or width * height > MAX_SOURCE_PIXELS:
                raise ValueError("Image dimensions are not supported")
            source.load()
            normalized = ImageOps.exif_transpose(source).convert("RGBA")
    except (UnidentifiedImageError, OSError) as error:
        raise ValueError("The uploaded file is not a valid image") from error

    if purpose == "logo":
        alpha_bounds = normalized.getchannel("A").getbbox()
        full_bounds = (0, 0, normalized.width, normalized.height)
        if alpha_bounds and alpha_bounds != full_bounds:
            normalized = normalized.crop(alpha_bounds)

    maximum = (1200, 320) if purpose == "logo" else (256, 256)
    normalized.thumbnail(maximum, Image.Resampling.LANCZOS)
    output = io.BytesIO()
    normalized.save(output, format="PNG", optimize=True)
    result = output.getvalue()
    return result, "image/png", normalized.width, normalized.height


def normalize_agent_icon_data_url(value: object) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if not text.startswith("data:image/") or ";base64," not in text:
        raise ValueError("Agent icon must be an uploaded image")
    header, encoded = text.split(",", 1)
    media_type = header[5:].split(";", 1)[0].lower()
    if media_type not in {"image/png", "image/jpeg", "image/webp"}:
        raise ValueError("Agent icon must be PNG, JPEG, or WebP")
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (ValueError, TypeError) as error:
        raise ValueError("Agent icon contains invalid image data") from error
    normalized, content_type, _width, _height = normalize_image(raw, purpose="agent_icon")
    return f"data:{content_type};base64,{base64.b64encode(normalized).decode('ascii')}"


def get_system_branding() -> dict[str, Any] | None:
    return collection.find_one({"_id": SYSTEM_BRANDING_ID})


def save_system_logo(raw: bytes, *, actor_id: str) -> dict[str, Any]:
    normalized, content_type, width, height = normalize_image(raw, purpose="logo")
    now = _utcnow()
    digest = hashlib.sha256(normalized).hexdigest()
    collection.update_one(
        {"_id": SYSTEM_BRANDING_ID},
        {
            "$set": {
                "logo": normalized,
                "logo_content_type": content_type,
                "logo_width": width,
                "logo_height": height,
                "logo_sha256": digest,
                "updated_at": now,
                "updated_by": actor_id,
            },
            "$setOnInsert": {"created_at": now},
        },
        upsert=True,
    )
    audit_collection.insert_one({
        "event": "system_logo_updated",
        "actor_id": actor_id,
        "logo_sha256": digest,
        "logo_bytes": len(normalized),
        "created_at": now,
    })
    return get_system_branding() or {}


def delete_system_logo(*, actor_id: str) -> None:
    now = _utcnow()
    collection.update_one(
        {"_id": SYSTEM_BRANDING_ID},
        {
            "$unset": {
                "logo": "",
                "logo_content_type": "",
                "logo_width": "",
                "logo_height": "",
                "logo_sha256": "",
            },
            "$set": {"updated_at": now, "updated_by": actor_id},
        },
        upsert=True,
    )
    audit_collection.insert_one({
        "event": "system_logo_reset",
        "actor_id": actor_id,
        "created_at": now,
    })


def serialize_system_branding(document: dict[str, Any] | None) -> dict[str, Any]:
    document = document or {}
    has_logo = bool(document.get("logo"))
    version = str(document.get("logo_sha256") or "default")[:16]
    return {
        "has_logo": has_logo,
        "logo_url": f"/ui/branding/logo?v={version}" if has_logo else None,
        "version": version,
        "logo_width": document.get("logo_width") if has_logo else None,
        "logo_height": document.get("logo_height") if has_logo else None,
        "updated_at": document.get("updated_at").isoformat()
        if document.get("updated_at")
        else None,
    }
