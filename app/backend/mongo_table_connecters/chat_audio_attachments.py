from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import PurePath
from typing import Any

from core.provider_secrets import decrypt_secret, encrypt_secret
from mongo_table_connecters.mongo_connector import get_database


collection = get_database()["chat_audio_attachments"]

MAX_AUDIO_ATTACHMENTS_PER_CONVERSATION = 10
MAX_TRANSCRIPT_CHARACTERS = 500_000


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _safe_filename(value: object) -> str:
    filename = PurePath(str(value or "audio").replace("\\", "/")).name.strip()
    if not filename or len(filename) > 255 or any(ord(character) < 32 for character in filename):
        raise ValueError("Audio filename is invalid")
    return filename


def ensure_audio_attachment_indexes() -> None:
    collection.create_index(
        [("owner_id", 1), ("conversation_id", 1), ("created_at", 1)],
        name="audio_attachment_owner_conversation",
    )
    collection.create_index("expires_at", expireAfterSeconds=0, name="audio_attachment_expiry")


def create_audio_attachment(
    *,
    owner_id: str,
    conversation_id: str,
    filename: str,
    content_type: str,
    input_bytes: int,
    transcript: str,
    retention_days: int,
    team_id: str | None = None,
    agent_id: str | None = None,
    playground: bool = False,
) -> dict[str, Any]:
    normalized_owner = str(owner_id or "").strip()
    normalized_conversation = str(uuid.UUID(str(conversation_id or "")))
    normalized_transcript = str(transcript or "").strip()
    if not normalized_owner:
        raise ValueError("Audio attachment owner is required")
    if not normalized_transcript:
        raise ValueError("No speech was detected in the audio file")
    if len(normalized_transcript) > MAX_TRANSCRIPT_CHARACTERS:
        raise ValueError("Audio transcript is too long for a conversation attachment")
    if collection.count_documents(
        {
            "owner_id": normalized_owner,
            "conversation_id": normalized_conversation,
            "deleted_at": None,
        },
        limit=MAX_AUDIO_ATTACHMENTS_PER_CONVERSATION,
    ) >= MAX_AUDIO_ATTACHMENTS_PER_CONVERSATION:
        raise ValueError(
            f"A conversation can contain at most {MAX_AUDIO_ATTACHMENTS_PER_CONVERSATION} audio files"
        )
    source_filename = _safe_filename(filename)
    duplicate_count = collection.count_documents(
        {
            "owner_id": normalized_owner,
            "conversation_id": normalized_conversation,
            "source_filename": source_filename,
            "deleted_at": None,
        }
    )
    path = PurePath(source_filename)
    display_filename = source_filename if duplicate_count == 0 else (
        f"{path.stem} ({duplicate_count + 1}){path.suffix}"
    )
    days = max(0, min(int(retention_days), 3650))
    created_at = _now()
    expires_at = created_at + timedelta(hours=24) if playground else (
        created_at + timedelta(days=days) if days else None
    )
    item = {
        "_id": str(uuid.uuid4()),
        "owner_id": normalized_owner,
        "conversation_id": normalized_conversation,
        "team_id": str(team_id or "") or None,
        "agent_id": str(agent_id or "") or None,
        "filename": display_filename,
        "source_filename": source_filename,
        "content_type": str(content_type or "application/octet-stream")[:255],
        "input_bytes": max(0, int(input_bytes)),
        "transcript_characters": len(normalized_transcript),
        "transcript_ciphertext": encrypt_secret(normalized_transcript),
        "scope": "playground" if playground else "chat",
        "created_at": created_at,
        "updated_at": created_at,
        "expires_at": expires_at,
        "deleted_at": None,
    }
    collection.insert_one(item)
    return item


def list_audio_attachments(*, owner_id: str, conversation_id: str) -> list[dict[str, Any]]:
    now = _now()
    return list(
        collection.find(
            {
                "owner_id": owner_id,
                "conversation_id": str(uuid.UUID(str(conversation_id))),
                "deleted_at": None,
                "$or": [
                    {"expires_at": {"$gt": now}},
                    {"expires_at": None},
                    {"expires_at": {"$exists": False}},
                ],
            }
        ).sort("created_at", 1)
    )


def get_audio_attachments(
    attachment_ids: list[str], *, owner_id: str, conversation_id: str
) -> list[dict[str, Any]]:
    normalized_ids = [str(uuid.UUID(str(value))) for value in attachment_ids]
    available = {
        str(item["_id"]): item
        for item in list_audio_attachments(owner_id=owner_id, conversation_id=conversation_id)
        if str(item.get("_id")) in normalized_ids
    }
    if len(available) != len(set(normalized_ids)):
        raise ValueError("One or more audio attachments are unavailable for this conversation")
    result: list[dict[str, Any]] = []
    for attachment_id in normalized_ids:
        item = dict(available[attachment_id])
        item["transcript"] = decrypt_secret(item.get("transcript_ciphertext")) or ""
        result.append(item)
    return result


def delete_audio_attachment(
    attachment_id: str, *, owner_id: str, conversation_id: str
) -> bool:
    result = collection.delete_one(
        {
            "_id": str(uuid.UUID(str(attachment_id))),
            "owner_id": owner_id,
            "conversation_id": str(uuid.UUID(str(conversation_id))),
        }
    )
    return result.deleted_count == 1


def delete_conversation_audio_attachments(*, owner_id: str, conversation_id: str) -> int:
    result = collection.delete_many(
        {
            "owner_id": owner_id,
            "conversation_id": str(uuid.UUID(str(conversation_id))),
        }
    )
    return int(result.deleted_count)


def update_conversation_audio_expiry(
    *, owner_id: str, conversation_id: str, expires_at: datetime | None
) -> int:
    result = collection.update_many(
        {
            "owner_id": owner_id,
            "conversation_id": str(uuid.UUID(str(conversation_id))),
            "scope": "chat",
        },
        {"$set": {"expires_at": expires_at, "updated_at": _now()}},
    )
    return int(result.modified_count)


def update_audio_retention_policy(retention_days: int, team_id: str | None = None) -> int:
    days = max(0, min(int(retention_days), 3650))
    query: dict[str, Any] = {"scope": "chat"}
    if team_id:
        query["team_id"] = team_id
    else:
        query["$or"] = [
            {"team_id": None},
            {"team_id": ""},
            {"team_id": {"$exists": False}},
        ]
    update: Any = (
        {"$set": {"expires_at": None, "updated_at": _now()}}
        if days == 0
        else [
            {
                "$set": {
                    "expires_at": {
                        "$dateAdd": {
                            "startDate": "$updated_at",
                            "unit": "day",
                            "amount": days,
                        }
                    }
                }
            }
        ]
    )
    result = collection.update_many(query, update)
    return int(result.modified_count)


def serialize_audio_attachment(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(item.get("_id") or ""),
        "filename": str(item.get("filename") or "audio"),
        "content_type": str(item.get("content_type") or "application/octet-stream"),
        "size": int(item.get("input_bytes") or 0),
        "transcript_characters": int(item.get("transcript_characters") or 0),
        "scope": str(item.get("scope") or "chat"),
        "created_at": item.get("created_at").isoformat() if item.get("created_at") else None,
        "expires_at": item.get("expires_at").isoformat() if item.get("expires_at") else None,
    }
