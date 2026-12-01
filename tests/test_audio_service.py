import json

import httpx
import pytest
from cryptography.fernet import Fernet

from core.audio_service import (
    AudioServiceError,
    synthesize_speech,
    transcribe_audio,
    validate_audio_input,
)
from mongo_table_connecters.audio_profiles import normalize_audio_profile


def wav_bytes() -> bytes:
    return b"RIFF" + (36).to_bytes(4, "little") + b"WAVEfmt " + b"\x00" * 32


def audio_profile(monkeypatch, **overrides):
    monkeypatch.setenv("APP_DATA_ENCRYPTION_KEY", Fernet.generate_key().decode())
    return normalize_audio_profile(
        {
            "name": "Audio",
            "provider_type": "openai_compatible",
            "base_url": "https://audio.example/v1",
            "transcription_model": "whisper-large-v3",
            "speech_model": "kokoro",
            "voice": "af_heart",
            "api_key": "private-key",
            **overrides,
        }
    )


def test_audio_input_validates_declared_type_extension_and_signature():
    assert validate_audio_input("voice.wav", "audio/wav", wav_bytes()) == (
        "voice.wav",
        "audio/wav",
    )
    with pytest.raises(AudioServiceError, match="does not match"):
        validate_audio_input("voice.wav", "audio/wav", b"not-wave")
    with pytest.raises(AudioServiceError, match="Supported audio"):
        validate_audio_input("voice.exe", "application/octet-stream", b"MZ")


@pytest.mark.parametrize("declared_type", ["audio/x-wav", "audio/vnd.wave", "application/octet-stream"])
def test_audio_input_accepts_browser_wav_aliases_and_returns_canonical_type(declared_type):
    assert validate_audio_input("voice.wav", declared_type, wav_bytes()) == (
        "voice.wav",
        "audio/wav",
    )


def test_audio_input_accepts_browser_mp4_video_alias_and_returns_audio_type():
    mp4_bytes = b"\x00\x00\x00\x18ftypM4A " + b"\x00" * 16
    assert validate_audio_input("voice.mp4", "video/mp4", mp4_bytes) == (
        "voice.mp4",
        "audio/mp4",
    )


@pytest.mark.asyncio
async def test_transcription_uses_openai_compatible_contract_and_reports_usage(monkeypatch):
    captured = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["authorization"] = request.headers.get("authorization")
        captured["body"] = await request.aread()
        return httpx.Response(
            200,
            json={"text": "hello", "model": "whisper-large-v3", "usage": {"seconds": 1.25}},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await transcribe_audio(
            audio_profile(monkeypatch),
            filename="voice.wav",
            content_type="audio/wav",
            content=wav_bytes(),
            language="en",
            client=client,
        )

    assert captured["url"] == "https://audio.example/v1/audio/transcriptions"
    assert captured["authorization"] == "Bearer private-key"
    assert b"whisper-large-v3" in captured["body"]
    assert result["text"] == "hello"
    assert result["audio_seconds"] == 1.25
    assert result["input_bytes"] == len(wav_bytes())


@pytest.mark.asyncio
async def test_transcription_measures_duration_and_uses_it_when_provider_omits_usage(
    monkeypatch,
):
    monkeypatch.setattr(
        "core.audio_service._probe_audio_duration", lambda _content, _extension: (12.5, "ffprobe")
    )

    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"text": "hello"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await transcribe_audio(
            audio_profile(monkeypatch),
            filename="voice.wav",
            content_type="audio/wav",
            content=wav_bytes(),
            client=client,
        )

    assert result["measured_seconds"] == 12.5
    assert result["billed_seconds"] == 12.5
    assert result["duration_source"] == "ffprobe"
    assert result["billing_duration_source"] == "measured_fallback"


@pytest.mark.asyncio
async def test_transcription_rejects_audio_longer_than_profile_limit(monkeypatch):
    monkeypatch.setattr(
        "core.audio_service._probe_audio_duration", lambda _content, _extension: (61, "ffprobe")
    )
    profile = audio_profile(monkeypatch, max_transcription_seconds=60)

    with pytest.raises(AudioServiceError, match="60 seconds") as raised:
        await transcribe_audio(
            profile,
            filename="voice.wav",
            content_type="audio/wav",
            content=wav_bytes(),
        )

    assert raised.value.error_code == "duration_limit_exceeded"
    assert raised.value.measured_seconds == 61


@pytest.mark.asyncio
async def test_transcription_error_does_not_expose_provider_body(monkeypatch):
    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"prompt": "private transcript", "api_key": "secret"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(AudioServiceError, match="HTTP 500") as raised:
            await transcribe_audio(
                audio_profile(monkeypatch),
                filename="voice.wav",
                content_type="audio/wav",
                content=wav_bytes(),
                client=client,
            )

    assert "private transcript" not in str(raised.value)
    assert "secret" not in str(raised.value)


@pytest.mark.asyncio
async def test_transcription_supports_client_credential_headers(monkeypatch):
    captured = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["client_id"] = request.headers.get("x-client-id")
        captured["client_secret"] = request.headers.get("x-client-secret")
        return httpx.Response(200, json={"text": "hello"})

    profile = audio_profile(
        monkeypatch,
        auth_type="client_credentials_headers",
        credential_id="client-1",
        client_id_header="x-client-id",
        client_secret_header="x-client-secret",
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        await transcribe_audio(
            profile,
            filename="voice.wav",
            content_type="audio/wav",
            content=wav_bytes(),
            client=client,
        )

    assert captured == {"client_id": "client-1", "client_secret": "private-key"}


@pytest.mark.asyncio
async def test_transcription_uses_azure_deployment_route_and_api_version(monkeypatch):
    captured = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["api_key"] = request.headers.get("api-key")
        captured["body"] = await request.aread()
        return httpx.Response(200, json={"text": "hello"})

    profile = audio_profile(
        monkeypatch,
        api_style="azure_deployment",
        azure_api_version="2025-03-01-preview",
        base_url="https://resource.cognitiveservices.azure.com",
        supports_output=False,
        speech_model="",
        auth_type="api_key_header",
        api_key_header="api-key",
        transcription_model="gpt-4o-transcribe",
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        await transcribe_audio(
            profile,
            filename="voice.wav",
            content_type="audio/wav",
            content=wav_bytes(),
            client=client,
        )

    assert captured["url"] == (
        "https://resource.cognitiveservices.azure.com/openai/deployments/"
        "gpt-4o-transcribe/audio/transcriptions?api-version=2025-03-01-preview"
    )
    assert captured["api_key"] == "private-key"
    assert b'gpt-4o-transcribe' in captured["body"]


@pytest.mark.asyncio
async def test_speech_uses_openai_compatible_contract(monkeypatch):
    captured = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["body"] = await request.aread()
        return httpx.Response(200, content=b"ID3audio", headers={"Content-Type": "audio/mpeg"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await synthesize_speech(
            audio_profile(monkeypatch),
            text="Hello",
            client=client,
        )

    assert captured["url"] == "https://audio.example/v1/audio/speech"
    assert json.loads(captured["body"])["voice"] == "af_heart"
    assert result["content"] == b"ID3audio"
    assert result["content_type"] == "audio/mpeg"
    assert result["characters"] == 5
