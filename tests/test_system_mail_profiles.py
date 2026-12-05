import pytest

import app as app_module
from core.effective_access import AccessControlError


@pytest.mark.asyncio
async def test_system_mail_list_is_separate_from_unassigned_catalog(client, monkeypatch):
    checked = []
    captured = []
    monkeypatch.setattr(
        app_module,
        "_require_system_admin",
        lambda _claims: checked.append("system") or {"_id": "admin"},
    )
    monkeypatch.setattr(
        app_module,
        "list_mail_connections",
        lambda team_id, **kwargs: captured.append((team_id, kwargs)) or [],
    )

    response = await client.get("/mail_configs?scope=system")

    assert response.status_code == 200
    assert checked == ["system"]
    assert captured == [("", {"owner_scope": "system"})]


@pytest.mark.asyncio
async def test_unknown_mail_owner_scope_is_rejected(client):
    response = await client.get("/mail_configs?scope=unknown")

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_system_mail_create_requires_system_admin(client, monkeypatch):
    monkeypatch.setattr(
        app_module,
        "normalize_mail_connection",
        lambda _body: {
            "owner_scope": "system",
            "team_id": "",
            "account_mode": "shared",
            "name": "System notifications",
        },
    )
    monkeypatch.setattr(
        app_module,
        "_require_system_admin",
        lambda _claims: (_ for _ in ()).throw(
            AccessControlError("System administrator access is required", status_code=403)
        ),
    )

    response = await client.post("/insert_mail_config", json={"owner_scope": "system"})

    assert response.status_code == 403


def test_system_mail_cannot_be_used_as_an_agent_or_personal_profile():
    with pytest.raises(AccessControlError, match="Team Mail Profile"):
        app_module._require_team_mail_profile(
            {
                "_id": "system-mail",
                "owner_scope": "system",
                "team_id": "",
                "account_mode": "shared",
            }
        )


@pytest.mark.asyncio
async def test_mail_profile_in_use_by_report_policy_cannot_be_deleted(
    client, monkeypatch
):
    class CountCollection:
        def __init__(self, count):
            self.count = count

        def count_documents(self, _query):
            return self.count

    monkeypatch.setattr(
        app_module,
        "get_mail_connection",
        lambda _profile_id: {
            "_id": "system-mail",
            "owner_scope": "system",
            "team_id": "",
            "account_mode": "shared",
        },
    )
    monkeypatch.setattr(
        app_module, "_require_mail_profile_access", lambda _claims, _document: None
    )
    monkeypatch.setattr(
        app_module, "mail_bindings_collection", CountCollection(0)
    )
    monkeypatch.setattr(
        app_module,
        "get_database",
        lambda: {
            "usage_automation_policies": CountCollection(1),
            "operational_alert_policies": CountCollection(0),
        },
    )

    response = await client.post(
        "/delete_mail_config", json={"config_id": "system-mail"}
    )

    assert response.status_code == 409
    assert "Report or alert policy" in (await response.get_json())["error"]


@pytest.mark.asyncio
async def test_mail_profile_in_use_by_operational_alerts_cannot_be_deleted(
    client, monkeypatch
):
    class CountCollection:
        def __init__(self, count):
            self.count = count

        def count_documents(self, _query):
            return self.count

    monkeypatch.setattr(
        app_module,
        "get_mail_connection",
        lambda _profile_id: {
            "_id": "system-mail",
            "owner_scope": "system",
            "team_id": "",
            "account_mode": "shared",
        },
    )
    monkeypatch.setattr(
        app_module, "_require_mail_profile_access", lambda _claims, _document: None
    )
    monkeypatch.setattr(
        app_module, "mail_bindings_collection", CountCollection(0)
    )
    monkeypatch.setattr(
        app_module,
        "get_database",
        lambda: {
            "usage_automation_policies": CountCollection(0),
            "operational_alert_policies": CountCollection(1),
        },
    )

    response = await client.post(
        "/delete_mail_config", json={"config_id": "system-mail"}
    )

    assert response.status_code == 409
    assert "Operational alert policy" in (await response.get_json())["error"]
