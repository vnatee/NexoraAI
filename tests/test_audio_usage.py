from mongo_table_connecters import audio_usage


class FakeCollection:
    def __init__(self):
        self.items = []

    def insert_one(self, item):
        self.items.append(item)


def test_transcription_usage_cost_is_snapshotted_without_content(monkeypatch):
    fake = FakeCollection()
    monkeypatch.setattr(audio_usage, "collection", fake)
    item = audio_usage.record_audio_usage(
        operation="transcription",
        profile={
            "_id": "audio-1",
            "name": "Local speech",
            "provider_type": "openai_compatible",
            "transcription_model": "whisper-large-v3",
            "transcription_price_per_minute_usd": 0.006,
            "route_type": "enterprise_gateway",
            "gateway_adapter": "mulesoft",
        },
        user={"_id": "user-1", "email": "user@example.test"},
        audio_seconds=90,
        input_bytes=1234,
        latency_ms=500,
    )
    assert item["pricing"]["estimated_cost_usd"] == 0.009
    assert item["user"] == {"_id": "user-1", "name": "user@example.test"}
    assert item["route_type"] == "enterprise_gateway"
    assert item["gateway_adapter"] == "mulesoft"
    assert "text" not in item
    assert "content" not in item


def test_speech_usage_cost_uses_character_basis(monkeypatch):
    fake = FakeCollection()
    monkeypatch.setattr(audio_usage, "collection", fake)
    item = audio_usage.record_audio_usage(
        operation="speech",
        profile={
            "_id": "audio-1",
            "name": "Speech",
            "provider_type": "openai_compatible",
            "speech_model": "tts-1",
            "speech_price_per_1m_characters_usd": 15,
        },
        user={"_id": "user-1", "name": "User"},
        characters=2_000,
        output_bytes=500,
    )
    assert item["pricing"]["estimated_cost_usd"] == 0.03
    assert item["model"] == "tts-1"
