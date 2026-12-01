from datetime import timedelta

import pytest
from cryptography.fernet import Fernet

import app
from mongo_table_connecters import chat_audio_attachments


CONVERSATION_ID = "11111111-1111-4111-8111-111111111111"
ATTACHMENT_ID = "22222222-2222-4222-8222-222222222222"


class _Collection:
    def __init__(self):
        self.items = []

    def count_documents(self, _query, **_kwargs):
        return len(self.items)

    def insert_one(self, item):
        self.items.append(item)


def test_audio_transcript_is_encrypted_and_uses_chat_retention(monkeypatch):
    collection = _Collection()
    monkeypatch.setattr(chat_audio_attachments, "collection", collection)
    monkeypatch.setenv("APP_DATA_ENCRYPTION_KEY", Fernet.generate_key().decode())

    item = chat_audio_attachments.create_audio_attachment(
        owner_id="user-1",
        conversation_id=CONVERSATION_ID,
        filename="meeting.mp3",
        content_type="audio/mpeg",
        input_bytes=1234,
        transcript="private meeting transcript",
        retention_days=90,
    )

    assert "private meeting transcript" not in item["transcript_ciphertext"]
    assert item["expires_at"] - item["created_at"] == timedelta(days=90)
    public = chat_audio_attachments.serialize_audio_attachment(item)
    assert public["filename"] == "meeting.mp3"
    assert "transcript" not in public
    assert "transcript_ciphertext" not in public


def test_playground_audio_expires_after_24_hours(monkeypatch):
    collection = _Collection()
    monkeypatch.setattr(chat_audio_attachments, "collection", collection)
    monkeypatch.setenv("APP_DATA_ENCRYPTION_KEY", Fernet.generate_key().decode())

    item = chat_audio_attachments.create_audio_attachment(
        owner_id="user-1",
        conversation_id=CONVERSATION_ID,
        filename="test.wav",
        content_type="audio/wav",
        input_bytes=100,
        transcript="test transcript",
        retention_days=365,
        playground=True,
    )

    assert item["expires_at"] - item["created_at"] == timedelta(hours=24)


@pytest.mark.asyncio
async def test_audio_context_uses_authorized_ids_and_preserves_filenames(monkeypatch):
    async def direct(function, *args, **kwargs):
        return function(*args, **kwargs)

    monkeypatch.setattr(app.asyncio, "to_thread", direct)
    monkeypatch.setattr(
        app,
        "get_audio_attachments",
        lambda ids, **_kwargs: [
            {
                "_id": ids[0],
                "filename": "meeting.mp3",
                "transcript": "Budget is 42 million baht.",
            }
        ],
    )
    request_json = {
        "messages": [{"role": "user", "content": "Summarize meeting.mp3"}],
        "audio_attachment_ids": [ATTACHMENT_ID],
    }
    context = {"conversation_id": CONVERSATION_ID, "overrides": {}}

    await app._apply_audio_attachment_context(request_json, context, {"oid": "user-1"})

    content = request_json["messages"][0]["content"]
    assert "Summarize meeting.mp3" in content
    assert "meeting.mp3" in content
    assert "Budget is 42 million baht." in content
    assert context["overrides"]["_audio_attachment_ids"] == [ATTACHMENT_ID]
