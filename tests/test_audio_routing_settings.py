import pytest

from mongo_table_connecters.audio_routing_settings import (
    audio_profile_allowed,
    normalize_audio_routing_settings,
)


@pytest.mark.parametrize("mode", ["allow_direct", "gateway_required", "direct_only"])
def test_audio_routing_modes_are_normalized(mode):
    assert normalize_audio_routing_settings({"mode": mode})["mode"] == mode


def test_audio_routing_rejects_unknown_mode():
    with pytest.raises(ValueError, match="routing mode"):
        normalize_audio_routing_settings({"mode": "automatic_cloud_fallback"})


def test_gateway_required_blocks_direct_profile():
    settings = {"mode": "gateway_required"}

    assert audio_profile_allowed({"route_type": "enterprise_gateway"}, settings) is True
    assert audio_profile_allowed({"route_type": "direct"}, settings) is False


def test_allow_direct_keeps_legacy_profiles_eligible():
    assert audio_profile_allowed({}, {"mode": "allow_direct"}) is True
