from datetime import datetime, timezone

import pytest

import app as app_module
from core.effective_access import AccessControlError


def _result():
    return {
        "overview": {},
        "timeline": [],
        "breakdowns": {},
        "document_providers": [],
        "filter_options": {},
    }


@pytest.mark.asyncio
async def test_usage_analytics_system_scope_requires_permission_and_applies_filters(client, monkeypatch):
    monkeypatch.setattr(app_module, "_application_user_for_claims", lambda _claims: {"_id": "admin", "active": True})
    checked = []
    monkeypatch.setattr(app_module, "_require_system_permission", lambda _claims, permission: checked.append(permission))
    captured = {}

    def get_analytics(query, **kwargs):
        captured["query"] = query
        captured.update(kwargs)
        return _result()

    monkeypatch.setattr(app_module, "get_usage_analytics", get_analytics)
    response = await client.get(
        "/usage-analytics?scope=system&team_id=team-1&user_id=user-1&agent_mode=agentic&bucket=week&from=2026-08-01&to=2026-08-31"
    )

    assert response.status_code == 200
    assert checked == ["View system dashboard"]
    assert captured["query"]["group._id"] == "team-1"
    assert captured["query"]["user._id"] == "user-1"
    assert captured["bucket"] == "week"
    assert captured["agent_mode"] == "agentic"
    assert captured["query"]["create_at"]["$gte"] == datetime(2026, 8, 1, tzinfo=timezone.utc)


@pytest.mark.asyncio
async def test_usage_analytics_forwards_document_filters(client, monkeypatch):
    monkeypatch.setattr(app_module, "_application_user_for_claims", lambda _claims: {"_id": "admin", "active": True})
    monkeypatch.setattr(app_module, "_require_system_permission", lambda *_args, **_kwargs: None)
    captured = {}

    def get_analytics(_query, **kwargs):
        captured.update(kwargs)
        return _result()

    monkeypatch.setattr(app_module, "get_usage_analytics", get_analytics)
    response = await client.get(
        "/usage-analytics?scope=system&profile_id=profile-1&file_type=.pdf&document_scope=team"
    )

    assert response.status_code == 200
    assert captured["profile_id"] == "profile-1"
    assert captured["file_type"] == ".pdf"
    assert captured["document_scope"] == "team"


@pytest.mark.asyncio
async def test_usage_analytics_team_scope_does_not_fall_back_to_system_access(client, monkeypatch):
    monkeypatch.setattr(app_module, "_application_user_for_claims", lambda _claims: {"_id": "user-1", "active": True})
    monkeypatch.setattr(
        app_module,
        "_require_team_access",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AccessControlError("View team dashboard permission is required")),
    )

    response = await client.get("/usage-analytics?scope=team&team_id=team-1")

    assert response.status_code == 403
    assert (await response.get_json())["error"] == "View team dashboard permission is required"


@pytest.mark.asyncio
async def test_usage_analytics_personal_scope_forces_signed_in_user(client, monkeypatch):
    monkeypatch.setattr(app_module, "_application_user_for_claims", lambda _claims: {"_id": "user-1", "active": True})
    captured = {}

    def get_analytics(query, **kwargs):
        captured.update(query)
        return _result()

    monkeypatch.setattr(app_module, "get_usage_analytics", get_analytics)
    response = await client.get("/usage-analytics?scope=personal&user_id=another-user")

    assert response.status_code == 200
    assert captured["user._id"] == "user-1"


@pytest.mark.asyncio
async def test_usage_csv_export_reuses_personal_scope_and_filters(client, monkeypatch):
    monkeypatch.setattr(app_module, "_application_user_for_claims", lambda _claims: {"_id": "user-1", "active": True})
    captured = {}

    def export_csv(query, **kwargs):
        captured["query"] = query
        captured.update(kwargs)
        return "timestamp,estimated_cost_usd\n"

    monkeypatch.setattr(app_module, "usage_cost_csv", export_csv)
    response = await client.get(
        "/usage-analytics/export.csv?scope=personal&user_id=another-user&provider=openai&model=gpt-test"
    )

    assert response.status_code == 200
    assert captured["query"]["user._id"] == "user-1"
    assert captured["provider"] == "openai"
    assert captured["model"] == "gpt-test"
    assert response.headers["Cache-Control"] == "no-store"
    assert "attachment" in response.headers["Content-Disposition"]


@pytest.mark.asyncio
async def test_usage_xlsx_export_reuses_scope_and_filters(client, monkeypatch):
    monkeypatch.setattr(
        app_module,
        "_application_user_for_claims",
        lambda _claims: {"_id": "user-1", "active": True},
    )
    captured = {}

    def export_xlsx(query, **kwargs):
        captured["query"] = query
        captured.update(kwargs)
        return b"xlsx"

    monkeypatch.setattr(app_module, "usage_cost_xlsx", export_xlsx)
    response = await client.get(
        "/usage-analytics/export.xlsx?scope=personal&agent_mode=knowledge&route_type=built_in"
    )

    assert response.status_code == 200
    assert captured["query"]["user._id"] == "user-1"
    assert captured["agent_mode"] == "knowledge"
    assert captured["route_type"] == "built_in"
    assert response.headers["Content-Type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )


@pytest.mark.asyncio
async def test_price_catalog_requires_system_admin(client, monkeypatch):
    monkeypatch.setattr(app_module, "_is_system_admin", lambda _claims: False)

    response = await client.get("/usage-price-catalog")

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_system_admin_can_create_price_version(client, monkeypatch):
    monkeypatch.setattr(
        app_module,
        "_application_user_for_claims",
        lambda _claims: {"_id": "admin-1", "active": True, "is_sys_admin": True},
    )
    captured = {}

    def create_profile(payload, *, actor_id):
        captured.update(payload)
        captured["actor_id"] = actor_id
        return {"_id": "price-1", **payload, "enabled": True}

    monkeypatch.setattr(app_module, "create_price_profile", create_profile)
    response = await client.post("/usage-price-catalog", json={
        "name": "Contract v1", "pricing_type": "token", "provider": "openai",
        "effective_from": "2026-01-01", "input_usd_per_million": 1,
        "cached_input_usd_per_million": 0.25, "output_usd_per_million": 4,
    })

    assert response.status_code == 201
    assert captured["actor_id"] == "admin-1"
    assert captured["name"] == "Contract v1"


@pytest.mark.asyncio
async def test_usage_automation_run_targets_only_selected_policy(client, monkeypatch):
    policy = {"_id": "policy-1", "name": "Weekly", "enabled": True}
    monkeypatch.setattr(
        app_module,
        "_require_system_admin",
        lambda _claims: {"_id": "admin-1", "is_sys_admin": True},
    )
    monkeypatch.setattr(app_module, "get_usage_automation_policy", lambda policy_id: policy if policy_id == "policy-1" else None)
    captured = []

    async def run_now(selected):
        captured.append(selected["_id"])
        return True

    monkeypatch.setattr(app_module, "run_usage_automation_policy_now", run_now)

    response = await client.post("/usage-automation/policies/policy-1/run")

    assert response.status_code == 200
    assert captured == ["policy-1"]
    assert (await response.get_json())["sent"] is True


@pytest.mark.asyncio
async def test_usage_automation_requires_system_admin(client, monkeypatch):
    monkeypatch.setattr(
        app_module,
        "_require_system_admin",
        lambda _claims: (_ for _ in ()).throw(
            AccessControlError("System administrator access is required", status_code=403)
        ),
    )

    response = await client.get("/usage-automation/policies")

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_chargeback_requires_system_admin(client, monkeypatch):
    monkeypatch.setattr(
        app_module,
        "_require_system_admin",
        lambda _claims: (_ for _ in ()).throw(
            AccessControlError("System administrator access is required", status_code=403)
        ),
    )

    response = await client.get("/usage-chargeback")

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_chargeback_returns_safe_control_plane(client, monkeypatch):
    monkeypatch.setattr(
        app_module,
        "_require_system_admin",
        lambda _claims: {"_id": "admin-1", "is_sys_admin": True},
    )
    monkeypatch.setattr(app_module, "get_chargeback_settings", lambda: {
        "_id": "system", "version": 1, "timezone": "UTC", "display_currency": "USD",
    })
    monkeypatch.setattr(app_module, "build_chargeback_summary", lambda *_args, **_kwargs: {
        "period": {"key": "2026-11"}, "overview": {}, "teams": [],
    })
    monkeypatch.setattr(app_module, "list_fx_rates", lambda: [])
    monkeypatch.setattr(app_module, "list_chargeback_periods", lambda: [])
    monkeypatch.setattr(app_module, "list_missing_price_mappings", lambda **_kwargs: [{
        "provider": "openai", "model": "gpt-test", "calls": 2, "tokens": 10,
    }])
    monkeypatch.setattr(app_module, "get_all_teams", lambda: [{"_id": "team-1", "name": "Team", "delete_at": None}])
    monkeypatch.setattr(app_module, "list_chargeback_timezones", lambda: ["UTC", "Asia/Bangkok"])

    response = await client.get("/usage-chargeback?month=2026-11")
    payload = await response.get_json()

    assert response.status_code == 200
    assert payload["summary"]["period"]["key"] == "2026-11"
    assert payload["missing_price_mappings"][0]["model"] == "gpt-test"
    assert payload["teams"] == [{"_id": "team-1", "name": "Team"}]
    assert payload["timezone_options"] == ["UTC", "Asia/Bangkok"]


@pytest.mark.asyncio
async def test_chargeback_close_forwards_explicit_confirmation(client, monkeypatch):
    monkeypatch.setattr(
        app_module,
        "_require_system_admin",
        lambda _claims: {"_id": "admin-1", "is_sys_admin": True},
    )
    captured = {}

    def close(month, *, confirmation, actor_id):
        captured.update({"month": month, "confirmation": confirmation, "actor_id": actor_id})
        return {"_id": "period-1", "period_key": month, "revision": 1, "status": "closed"}

    monkeypatch.setattr(app_module, "close_chargeback_period", close)
    response = await client.post("/usage-chargeback/periods/close", json={
        "month": "2026-10", "confirmation": "CLOSE 2026-10",
    })

    assert response.status_code == 201
    assert captured == {
        "month": "2026-10", "confirmation": "CLOSE 2026-10", "actor_id": "admin-1",
    }
