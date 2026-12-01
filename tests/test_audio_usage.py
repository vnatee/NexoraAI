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
        measured_seconds=88,
        provider_reported_seconds=90,
        billed_seconds=90,
        duration_source="ffprobe",
        billing_duration_source="provider",
        input_bytes=1234,
        latency_ms=500,
    )
    assert item["pricing"]["estimated_cost_usd"] == 0.009
    assert item["user"] == {"_id": "user-1", "name": "user@example.test"}
    assert item["route_type"] == "enterprise_gateway"
    assert item["gateway_adapter"] == "mulesoft"
    assert item["measured_seconds"] == 88
    assert item["billed_seconds"] == 90
    assert "text" not in item
    assert "content" not in item


def test_failed_audio_usage_is_counted_without_estimated_cost(monkeypatch):
    fake = FakeCollection()
    monkeypatch.setattr(audio_usage, "collection", fake)

    item = audio_usage.record_audio_usage(
        operation="transcription",
        profile={
            "_id": "audio-1",
            "transcription_price_per_minute_usd": 0.006,
        },
        user={"_id": "user-1"},
        measured_seconds=30,
        status="failed",
        error_code="provider_timeout",
    )

    assert item["status"] == "failed"
    assert item["error_code"] == "provider_timeout"
    assert item["pricing"]["estimated_cost_usd"] is None


def test_provider_duration_does_not_masquerade_as_server_measurement(monkeypatch):
    fake = FakeCollection()
    monkeypatch.setattr(audio_usage, "collection", fake)

    item = audio_usage.record_audio_usage(
        operation="transcription",
        profile={"_id": "audio-1"},
        user={"_id": "user-1"},
        audio_seconds=20,
        measured_seconds=0,
        provider_reported_seconds=20,
        billed_seconds=20,
        duration_source="provider",
        billing_duration_source="provider",
    )

    assert item["measured_seconds"] == 0
    assert item["provider_reported_seconds"] == 20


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
