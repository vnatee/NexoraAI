import base64
from io import BytesIO

import pytest
from PIL import Image
from quart.datastructures import FileStorage

import app as backend_app
from mongo_table_connecters.agent_catalog import catalog_upgrade_diff
from mongo_table_connecters.ui_branding import (
    normalize_agent_icon_data_url,
    normalize_image,
)


def _image_bytes(image_format="PNG", size=(640, 180)):
    output = BytesIO()
    Image.new("RGB", size, (15, 116, 201)).save(output, format=image_format)
    return output.getvalue()


def test_branding_image_is_bounded_and_reencoded_without_metadata():
    raw = _image_bytes("JPEG", (2400, 640))
    normalized, content_type, width, height = normalize_image(raw, purpose="logo")
    with Image.open(BytesIO(normalized)) as result:
        assert result.format == "PNG"
        assert result.info == {}
    assert content_type == "image/png"
    assert width <= 1200
    assert height <= 320


def test_branding_logo_trims_transparent_padding_before_scaling():
    source = Image.new("RGBA", (1000, 400), (0, 0, 0, 0))
    source.paste((15, 116, 201, 255), (300, 150, 700, 250))
    output = BytesIO()
    source.save(output, format="PNG")

    normalized, _content_type, width, height = normalize_image(
        output.getvalue(), purpose="logo"
    )

    assert (width, height) == (400, 100)
    with Image.open(BytesIO(normalized)) as result:
        assert result.getchannel("A").getbbox() == (0, 0, 400, 100)


@pytest.mark.parametrize("value", [
    "https://example.test/icon.png",
    "data:image/svg+xml;base64,PHN2Zz4=",
    "data:image/png;base64,not-base64",
])
def test_agent_icon_rejects_remote_unsupported_or_invalid_data(value):
    with pytest.raises(ValueError):
        normalize_agent_icon_data_url(value)


def test_agent_icon_is_canonical_safe_png():
    raw = _image_bytes("WEBP", (512, 512))
    value = f"data:image/webp;base64,{base64.b64encode(raw).decode()}"
    result = normalize_agent_icon_data_url(value)
    assert result.startswith("data:image/png;base64,")
    with Image.open(BytesIO(base64.b64decode(result.split(",", 1)[1]))) as image:
        assert image.size == (256, 256)


def test_catalog_diff_does_not_return_agent_icon_base64():
    base = {"agent_name": "Agent", "prompt": {}, "config": {"appearance": {"icon_data_url": "data:image/png;base64,old-secret"}}}
    target = {"agent_name": "Agent", "prompt": {}, "config": {"appearance": {"icon_data_url": "data:image/png;base64,new-secret"}}}
    rows = catalog_upgrade_diff(base_snapshot=base, current_agent=base, target_snapshot=target)
    icon = next(row for row in rows if row["path"] == "config.appearance.icon_data_url")
    assert icon["base"] == "Custom icon"
    assert icon["target"] == "Custom icon"
    assert "base64" not in str(icon)


@pytest.mark.asyncio
async def test_system_branding_logo_upload_requires_system_admin(client, monkeypatch):
    monkeypatch.setattr(backend_app, "_require_system_admin", lambda _claims: (_ for _ in ()).throw(backend_app.AccessControlError("System administrator access is required", status_code=403)))
    response = await client.put(
        "/admin/ui/branding/logo",
        files={"file": FileStorage(BytesIO(_image_bytes()), filename="logo.png", content_type="image/png")},
    )
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_public_branding_settings_do_not_require_authentication(client, monkeypatch):
    monkeypatch.setattr(backend_app, "get_system_branding", lambda: {"logo_sha256": "abc123", "logo": b"image", "logo_width": 100, "logo_height": 50})
    response = await client.get("/ui/branding")
    assert response.status_code == 200
    payload = await response.get_json()
    assert payload["has_logo"] is True
    assert payload["logo_url"].startswith("/ui/branding/logo?v=abc123")


@pytest.mark.asyncio
async def test_system_admin_can_upload_valid_logo(client, monkeypatch):
    saved = {}
    monkeypatch.setattr(backend_app, "_require_system_admin", lambda _claims: {"_id": "admin-1", "is_sys_admin": True})
    monkeypatch.setattr(
        backend_app,
        "save_system_logo",
        lambda raw, actor_id: saved.update({"raw": raw, "actor_id": actor_id}) or {"logo": b"safe", "logo_sha256": "hash", "logo_width": 100, "logo_height": 50},
    )
    response = await client.put(
        "/admin/ui/branding/logo",
        files={"file": FileStorage(BytesIO(_image_bytes()), filename="logo.png", content_type="image/png")},
    )
    assert response.status_code == 200
    assert saved["actor_id"] == "admin-1"
    assert saved["raw"].startswith(b"\x89PNG")
