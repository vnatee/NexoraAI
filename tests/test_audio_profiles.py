import pytest
from cryptography.fernet import Fernet

from mongo_table_connecters import audio_profiles


def profile_payload(**overrides):
    return {
        "name": "Private Audio",
        "provider_type": "openai_compatible",
        "base_url": "http://speech-api:8000/v1/",
        "transcription_model": "whisper-large-v3",
        "speech_model": "kokoro",
        "voice": "af_heart",
        "supports_input": True,
        "supports_output": True,
        **overrides,
    }


def test_audio_profile_normalizes_openai_compatible_routes():
    profile = audio_profiles.normalize_audio_profile(profile_payload())

    assert profile["base_url"] == "http://speech-api:8000/v1"
    assert profile["transcription_path"] == "/audio/transcriptions"
    assert profile["speech_path"] == "/audio/speech"
    assert profile["route_type"] == "direct"
    assert profile["gateway_adapter"] == "generic_openai"
    assert profile["max_transcription_seconds"] == 600
    assert profile["transcription_timeout_seconds"] == 120


def test_audio_profile_accepts_mulesoft_and_litellm_gateway_adapters():
    mulesoft = audio_profiles.normalize_audio_profile(
        profile_payload(route_type="enterprise_gateway", gateway_adapter="mulesoft")
    )
    litellm = audio_profiles.normalize_audio_profile(
        profile_payload(route_type="enterprise_gateway", gateway_adapter="litellm")
    )

    assert mulesoft["gateway_adapter"] == "mulesoft"
    assert litellm["gateway_adapter"] == "litellm"


def test_audio_profile_normalizes_azure_deployment_api(monkeypatch):
    monkeypatch.setenv("APP_DATA_ENCRYPTION_KEY", Fernet.generate_key().decode())
    profile = audio_profiles.normalize_audio_profile(profile_payload(
        api_style="azure_deployment",
        azure_api_version="2025-03-01-preview",
        base_url="https://resource.cognitiveservices.azure.com/",
        supports_output=False,
        speech_model="",
        auth_type="api_key_header",
        api_key_header="api-key",
        api_key="azure-key",
        transcription_model="gpt-4o-transcribe",
    ))

    assert profile["base_url"] == "https://resource.cognitiveservices.azure.com"
    assert profile["azure_api_version"] == "2025-03-01-preview"
    assert profile["transcription_model"] == "gpt-4o-transcribe"


def test_audio_profile_encrypts_api_key_and_never_serializes_ciphertext(monkeypatch):
    monkeypatch.setenv("APP_DATA_ENCRYPTION_KEY", Fernet.generate_key().decode())
    profile = audio_profiles.normalize_audio_profile(profile_payload(api_key="private-key"))

    assert profile["api_key_ciphertext"] != "private-key"
    assert audio_profiles.decrypt_audio_api_key(profile) == "private-key"
    public = audio_profiles.serialize_audio_profile(profile)
    assert public["has_api_key"] is True
    assert "api_key_ciphertext" not in public
    assert "api_key" not in public
    assert public["auth_type"] == "bearer"


def test_audio_profile_normalizes_mulesoft_client_headers(monkeypatch):
    monkeypatch.setenv("APP_DATA_ENCRYPTION_KEY", Fernet.generate_key().decode())
    profile = audio_profiles.normalize_audio_profile(profile_payload(
        route_type="enterprise_gateway",
        gateway_adapter="mulesoft",
        auth_type="client_credentials_headers",
        credential_id="client-1",
        client_id_header="x-client-id",
        client_secret_header="x-client-secret",
        api_key="secret-1",
    ))

    assert profile["credential_id"] == "client-1"
    assert profile["client_id_header"] == "x-client-id"
    assert audio_profiles.decrypt_audio_api_key(profile) == "secret-1"


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"base_url": "file:///etc/passwd"}, "HTTP"),
        ({"base_url": "https://user:secret@example.com/v1"}, "credentials"),
        ({"transcription_path": "https://evil.example/audio"}, "paths"),
        ({"transcription_path": "/../admin"}, "parent traversal"),
        ({"supports_input": False, "supports_output": False}, "input, output"),
        ({"transcription_model": ""}, "Transcription model"),
        ({"route_type": "fallback"}, "route"),
        ({"route_type": "enterprise_gateway", "gateway_adapter": "unknown"}, "adapter"),
        ({"auth_type": "client_credentials_headers"}, "Client ID"),
        ({"auth_type": "api_key_header", "api_key_header": "bad header"}, "header names"),
        ({"api_style": "azure_deployment", "azure_api_version": "latest"}, "Azure API version"),
        ({"max_transcription_seconds": 9}, "Maximum transcription duration"),
        ({"transcription_timeout_seconds": 901}, "Transcription timeout"),
    ],
)
def test_audio_profile_rejects_unsafe_or_incomplete_configuration(changes, message):
    with pytest.raises(ValueError, match=message):
        audio_profiles.normalize_audio_profile(profile_payload(**changes))


def test_audio_profile_can_be_input_only():
    profile = audio_profiles.normalize_audio_profile(
        profile_payload(supports_output=False, speech_model="")
    )

    assert profile["supports_input"] is True
    assert profile["supports_output"] is False


def test_saving_default_profile_clears_previous_default(monkeypatch):
    calls = []

    class Collection:
        def update_many(self, query, update):
            calls.append((query, update))

        def insert_one(self, _item):
            return None

    monkeypatch.setattr(audio_profiles, "collection", Collection())
    saved = audio_profiles.save_audio_profile(
        audio_profiles.normalize_audio_profile(profile_payload(is_default=True))
    )

    assert saved["is_default"] is True
    assert calls[0][0]["_id"]["$ne"] == saved["_id"]
    assert calls[0][1]["$set"]["is_default"] is False
