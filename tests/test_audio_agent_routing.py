import pytest

import app as backend_app
from core.audio_service import AudioServiceError


def _profile(profile_id: str, *, default: bool = False):
    return {
        "_id": profile_id,
        "name": profile_id,
        "enabled": True,
        "is_default": default,
        "supports_input": True,
        "supports_output": True,
        "route_type": "direct",
    }


def test_agent_audio_profile_enforces_specific_assignment(monkeypatch):
    profiles = {"audio-1": _profile("audio-1"), "audio-2": _profile("audio-2")}
    monkeypatch.setattr(backend_app, "get_agent_by_id", lambda _agent_id: {"config": {"audio_profile_id": "audio-1"}})
    monkeypatch.setattr(backend_app, "get_audio_profile", profiles.get)
    monkeypatch.setattr(backend_app, "audio_profile_allowed", lambda _profile, *_args: True)

    assert backend_app._agent_audio_profile("audio-1", "agent-1", "supports_input")["_id"] == "audio-1"
    with pytest.raises(AudioServiceError, match="not assigned"):
        backend_app._agent_audio_profile("audio-2", "agent-1", "supports_input")


def test_system_audio_profile_enforces_eligible_default(monkeypatch):
    profiles = {"default": _profile("default", default=True), "other": _profile("other")}
    monkeypatch.setattr(backend_app, "get_agent_by_id", lambda _agent_id: {"config": {"audio_profile_id": "system"}})
    monkeypatch.setattr(backend_app, "list_audio_profiles", lambda: list(profiles.values()))
    monkeypatch.setattr(backend_app, "get_audio_profile", profiles.get)
    monkeypatch.setattr(backend_app, "audio_profile_allowed", lambda profile, *_args: profile["_id"] == "default")

    assert backend_app._agent_audio_profile("default", "agent-1", "supports_input")["_id"] == "default"
    with pytest.raises(AudioServiceError, match="system default"):
        backend_app._agent_audio_profile("other", "agent-1", "supports_input")


def test_disabled_agent_audio_profile_fails_closed(monkeypatch):
    monkeypatch.setattr(
        backend_app,
        "get_agent_by_id",
        lambda _agent_id: {"config": {"audio_profile_id": "disabled"}},
    )

    with pytest.raises(AudioServiceError, match="disabled for this Agent"):
        backend_app._agent_audio_profile("audio-1", "agent-1", "supports_input")
