from types import SimpleNamespace

import pytest

import app as backend_app
from mongo_table_connecters.agent_catalog import (
    catalog_upgrade_diff,
    merge_catalog_upgrade,
    sanitized_agent_snapshot,
)


def test_catalog_snapshot_removes_team_bound_agent_references():
    original = {
        "agent_name": "Operations Assistant",
        "prompt": {"role": "helpful"},
        "config": {
            "llm_profile_id": "system",
            "knowledge_scope_mode": "agent_managed",
            "knowledge_data_group_ids": ["team-private-knowledge"],
            "tool_settings": {
                "mcp": True,
                "mcp_server_ids": ["secret-team-connection"],
                "mcp_tool_allowlists": {"secret-team-connection": ["read"]},
                "subagents": True,
                "subagent_ids": ["private-agent"],
            },
        },
    }

    snapshot = sanitized_agent_snapshot(original)

    assert snapshot["config"]["tool_settings"]["mcp_server_ids"] == []
    assert snapshot["config"]["tool_settings"]["mcp_tool_allowlists"] == {}
    assert snapshot["config"]["tool_settings"]["subagent_ids"] == []
    assert snapshot["config"]["knowledge_scope_mode"] == "user_selectable"
    assert snapshot["config"]["knowledge_data_group_ids"] == []
    assert snapshot["config"]["knowledge_data_group_setup_required"] is True
    assert original["config"]["tool_settings"]["mcp_server_ids"] == ["secret-team-connection"]
    assert original["config"]["knowledge_data_group_ids"] == ["team-private-knowledge"]


def test_catalog_upgrade_three_way_merge_preserves_team_binding_and_reports_conflict():
    base = {
        "agent_name": "Advisor",
        "prompt": {"instruction": "Version one"},
        "config": {"temperature": 0.2, "tool_settings": {"mcp_server_ids": []}},
    }
    current = {
        "agent_name": "Advisor",
        "prompt": {"instruction": "Team customization"},
        "config": {
            "temperature": 0.2,
            "tool_settings": {"mcp_server_ids": ["team-connection"]},
        },
    }
    target = {
        "agent_name": "Advisor v2",
        "prompt": {"instruction": "Catalog version two"},
        "config": {"temperature": 0.4, "tool_settings": {"mcp_server_ids": []}},
    }

    rows = catalog_upgrade_diff(
        base_snapshot=base, current_agent=current, target_snapshot=target
    )
    merged = merge_catalog_upgrade(
        base_snapshot=base,
        current_agent=current,
        target_snapshot=target,
        conflict_resolution="preserve_team",
    )

    assert any(row["path"] == "prompt.instruction" and row["status"] == "conflict" for row in rows)
    binding = next(row for row in rows if row["path"] == "config.tool_settings.mcp_server_ids")
    assert binding["status"] == "preserved_team_binding"
    assert "team-connection" not in str(binding)
    assert merged["prompt"]["instruction"] == "Team customization"
    assert merged["agent_name"] == "Advisor v2"
    assert merged["config"]["temperature"] == 0.4
    assert merged["config"]["tool_settings"]["mcp_server_ids"] == ["team-connection"]


@pytest.mark.asyncio
async def test_team_catalog_list_never_returns_prompt_or_config(client, monkeypatch):
    monkeypatch.setattr(
        backend_app,
        "_require_team_access",
        lambda *args, **kwargs: ({"_id": "user-1"}, {"_id": "team-1"}),
    )
    monkeypatch.setattr(
        backend_app,
        "list_catalog_items",
        lambda **kwargs: [{
            "_id": "catalog-1",
            "name": "Safe Agent",
            "summary": "Reusable workflow",
            "category": "Operations",
            "publisher_team_id": "team-1",
            "visibility": "team",
            "status": "published",
            "latest_version": 1,
        }],
    )
    monkeypatch.setattr(backend_app, "get_team_by_id", lambda _id: {"_id": "team-1", "name": "Alpha"})
    monkeypatch.setattr(backend_app, "get_user_by_id", lambda _id: {"_id": "user-1", "first_name": "Ada", "last_name": "Admin"})
    monkeypatch.setattr(
        backend_app,
        "get_catalog_version",
        lambda *_args: {
            "requirements": {"agent_mode": "knowledge"},
            "snapshot": {"prompt": {"role": "private"}, "config": {"secret": "private"}},
        },
    )
    monkeypatch.setattr(backend_app, "get_active_installation", lambda *_args: None)

    response = await client.get("/agent-catalog?team_id=team-1")

    assert response.status_code == 200
    item = (await response.get_json())["result"][0]
    assert item["publisher_team"]["name"] == "Alpha"
    assert item["created_by"]["name"] == "Ada Admin"
    assert "prompt" not in item
    assert "config" not in item
    assert "snapshot" not in item


@pytest.mark.asyncio
async def test_team_manager_publish_is_forced_to_own_team_visibility(client, monkeypatch):
    published = {}
    monkeypatch.setattr(
        backend_app,
        "_require_team_access",
        lambda *args, **kwargs: (
            {"_id": "manager-1", "is_sys_admin": False},
            {"_id": "team-1", "agent_id": ["agent-1"]},
        ),
    )
    monkeypatch.setattr(
        backend_app,
        "get_agent_by_id",
        lambda _id: {"_id": "agent-1", "agent_name": "Agent", "prompt": {}, "config": {}},
    )

    def publish(**kwargs):
        published.update(kwargs)
        return {
            "_id": "catalog-1",
            "name": "Agent",
            "publisher_team_id": "team-1",
            "status": "published",
            "visibility": kwargs["visibility"],
            "allowed_team_ids": kwargs["allowed_team_ids"],
            "latest_version": 1,
        }, 1

    monkeypatch.setattr(backend_app, "publish_agent", publish)
    monkeypatch.setattr(backend_app, "insert_catalog_audit_event", lambda *args, **kwargs: None)
    monkeypatch.setattr(backend_app, "get_catalog_version", lambda *_args: {"requirements": {}})
    monkeypatch.setattr(backend_app, "get_team_by_id", lambda _id: {"name": "Alpha"})
    monkeypatch.setattr(backend_app, "get_user_by_id", lambda _id: {"_id": "manager-1", "first_name": "Team", "last_name": "Manager"})
    monkeypatch.setattr(backend_app, "get_active_installation", lambda *_args: None)

    response = await client.post(
        "/agent-catalog/publish",
        json={
            "team_id": "team-1",
            "agent_id": "agent-1",
            "summary": "Safe summary",
            "usage_instructions": "Ask for an operations summary.",
            "tags": ["operations"],
            "category": "Operations",
            "visibility": "all_teams",
            "allowed_team_ids": ["team-2"],
        },
    )

    assert response.status_code == 200
    assert published["visibility"] == "team"
    assert published["allowed_team_ids"] == []


@pytest.mark.asyncio
async def test_system_admin_can_publish_team_agent_for_all_teams(client, monkeypatch):
    published = {}
    monkeypatch.setattr(
        backend_app,
        "_require_team_access",
        lambda *args, **kwargs: (
            {"_id": "admin-1", "is_sys_admin": True},
            {"_id": "team-1", "agent_id": ["agent-1"]},
        ),
    )
    monkeypatch.setattr(
        backend_app,
        "get_agent_by_id",
        lambda _id: {"_id": "agent-1", "agent_name": "Agent", "prompt": {}, "config": {}},
    )

    def publish(**kwargs):
        published.update(kwargs)
        return {
            "_id": "catalog-1",
            "name": "Agent",
            "publisher_team_id": "team-1",
            "status": "published",
            "visibility": kwargs["visibility"],
            "allowed_team_ids": kwargs["allowed_team_ids"],
            "latest_version": 1,
        }, 1

    monkeypatch.setattr(backend_app, "publish_agent", publish)
    monkeypatch.setattr(backend_app, "insert_catalog_audit_event", lambda *args, **kwargs: None)
    monkeypatch.setattr(backend_app, "get_catalog_version", lambda *_args: {"requirements": {}})
    monkeypatch.setattr(backend_app, "get_team_by_id", lambda _id: {"name": "Publisher"})
    monkeypatch.setattr(
        backend_app,
        "get_user_by_id",
        lambda _id: {"_id": "admin-1", "first_name": "System", "last_name": "Admin"},
    )
    monkeypatch.setattr(backend_app, "get_active_installation", lambda *_args: None)

    response = await client.post(
        "/agent-catalog/publish",
        json={
            "team_id": "team-1",
            "agent_id": "agent-1",
            "summary": "Shared Agent",
            "usage_instructions": "Install this Agent for the target team.",
            "category": "General",
            "visibility": "all_teams",
        },
    )

    assert response.status_code == 200
    assert published["visibility"] == "all_teams"
    assert published["allowed_team_ids"] == []


@pytest.mark.asyncio
async def test_team_manager_cannot_publish_agent_draft(client, monkeypatch):
    monkeypatch.setattr(
        backend_app,
        "_require_team_access",
        lambda *args, **kwargs: (
            {"_id": "manager-1", "is_sys_admin": False},
            {"_id": "team-1", "agent_id": ["draft-1"]},
        ),
    )
    monkeypatch.setattr(
        backend_app,
        "get_agent_by_id",
        lambda _id: {
            "_id": "draft-1",
            "agent_name": "Draft Agent",
            "lifecycle_status": "draft",
            "prompt": {},
            "config": {},
        },
    )

    response = await client.post(
        "/agent-catalog/publish",
        json={
            "team_id": "team-1",
            "agent_id": "draft-1",
            "summary": "Not ready",
            "usage_instructions": "Do not publish yet.",
            "category": "General",
        },
    )

    assert response.status_code == 409
    assert (await response.get_json())["error"] == "Finish the Agent setup before publishing"


@pytest.mark.asyncio
async def test_system_admin_can_create_catalog_template_without_team_agent(client, monkeypatch):
    captured = {}
    monkeypatch.setattr(
        backend_app,
        "_require_system_admin",
        lambda _claims: {"_id": "admin-1", "is_sys_admin": True},
    )
    monkeypatch.setattr(backend_app, "_validate_agent_model_config", lambda value: value)

    def publish(**kwargs):
        captured.update(kwargs)
        return {
            "_id": "catalog-system",
            "name": kwargs["agent"]["agent_name"],
            "summary": kwargs["summary"],
            "usage_instructions": kwargs["usage_instructions"],
            "tags": kwargs["tags"],
            "category": kwargs["category"],
            "publisher_type": "system",
            "publisher_team_id": "",
            "visibility": kwargs["visibility"],
            "allowed_team_ids": [],
            "status": "published",
            "latest_version": 1,
            "created_by": "admin-1",
        }, 1

    monkeypatch.setattr(backend_app, "publish_agent", publish)
    monkeypatch.setattr(backend_app, "insert_catalog_audit_event", lambda *args, **kwargs: None)
    monkeypatch.setattr(backend_app, "get_catalog_version", lambda *_args: {"requirements": {}, "created_by": "admin-1"})
    monkeypatch.setattr(backend_app, "get_team_by_id", lambda _id: None)
    monkeypatch.setattr(backend_app, "get_user_by_id", lambda _id: {"_id": "admin-1", "first_name": "System", "last_name": "Admin"})
    monkeypatch.setattr(backend_app, "active_installation_count", lambda _id: 0)

    response = await client.post(
        "/admin/agent-catalog",
        json={
            "agent_name": "Corporate Assistant",
            "config": {"llm_profile_id": "system"},
            "prompt": {"role": "Corporate assistant"},
            "summary": "Answers approved company questions.",
            "usage_instructions": "Ask a specific company-policy question.",
            "tags": ["company", "policy"],
            "category": "Corporate",
            "visibility": "all_teams",
        },
    )

    assert response.status_code == 201
    assert captured["publisher_type"] == "system"
    assert captured["publisher_team_id"] == ""
    assert captured["agent"]["_id"].startswith("system-catalog:")
    assert captured["usage_instructions"] == "Ask a specific company-policy question."


@pytest.mark.asyncio
async def test_system_admin_edit_publishes_new_immutable_catalog_version(client, monkeypatch):
    captured = {}
    item = {
        "_id": "catalog-system",
        "name": "Corporate Assistant",
        "publisher_type": "system",
        "publisher_team_id": "",
        "source_agent_id": "system-catalog:stable",
        "visibility": "all_teams",
        "status": "published",
        "latest_version": 1,
    }
    monkeypatch.setattr(
        backend_app,
        "_require_system_admin",
        lambda _claims: {"_id": "admin-1", "is_sys_admin": True},
    )
    monkeypatch.setattr(backend_app, "get_catalog_item", lambda _id: item)
    monkeypatch.setattr(backend_app, "_validate_agent_model_config", lambda value: value)

    def publish(**kwargs):
        captured.update(kwargs)
        return {**item, "name": kwargs["agent"]["agent_name"], "latest_version": 2}, 2

    monkeypatch.setattr(backend_app, "publish_agent", publish)
    monkeypatch.setattr(backend_app, "insert_catalog_audit_event", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        backend_app,
        "_serialize_catalog_item",
        lambda value, **_kwargs: {"_id": value["_id"], "latest_version": value["latest_version"]},
    )

    response = await client.post(
        "/admin/agent-catalog/catalog-system/versions",
        json={
            "agent_name": "Corporate Assistant v2",
            "config": {"llm_profile_id": "system"},
            "prompt": {"role": "Updated assistant"},
            "summary": "Updated company questions.",
            "usage_instructions": "Ask a company-policy question.",
            "category": "Corporate",
            "visibility": "all_teams",
        },
    )

    assert response.status_code == 201
    assert (await response.get_json())["version"] == 2
    assert captured["agent"]["_id"] == "system-catalog:stable"
    assert captured["agent"]["prompt"] == {"role": "Updated assistant"}


@pytest.mark.asyncio
async def test_system_admin_can_archive_unused_unpublished_catalog_agent(client, monkeypatch):
    archived = {}
    monkeypatch.setattr(
        backend_app,
        "_require_system_admin",
        lambda _claims: {"_id": "admin-1", "is_sys_admin": True},
    )
    monkeypatch.setattr(
        backend_app,
        "get_catalog_item",
        lambda _id: {
            "_id": "catalog-system",
            "name": "Unused Agent",
            "status": "unpublished",
            "latest_version": 1,
        },
    )
    monkeypatch.setattr(backend_app, "active_installation_count", lambda _id: 0)
    monkeypatch.setattr(backend_app, "pending_upgrade_count", lambda _id: 0)
    monkeypatch.setattr(
        backend_app,
        "archive_catalog_item",
        lambda catalog_item_id, **kwargs: archived.update({"catalog_item_id": catalog_item_id, **kwargs}) or True,
    )
    monkeypatch.setattr(backend_app, "insert_catalog_audit_event", lambda *args, **kwargs: None)

    response = await client.delete(
        "/admin/agent-catalog/catalog-system",
        json={"reason": "Created by mistake", "confirmation": "ARCHIVE Unused Agent"},
    )

    assert response.status_code == 200
    assert archived["catalog_item_id"] == "catalog-system"
    assert archived["reason"] == "Created by mistake"


@pytest.mark.asyncio
async def test_catalog_agent_with_active_installation_must_be_retired_not_archived(client, monkeypatch):
    monkeypatch.setattr(
        backend_app,
        "_require_system_admin",
        lambda _claims: {"_id": "admin-1", "is_sys_admin": True},
    )
    monkeypatch.setattr(
        backend_app,
        "get_catalog_item",
        lambda _id: {
            "_id": "catalog-system",
            "name": "Installed Agent",
            "status": "retired",
            "latest_version": 1,
        },
    )
    monkeypatch.setattr(backend_app, "active_installation_count", lambda _id: 2)

    response = await client.delete(
        "/admin/agent-catalog/catalog-system",
        json={"reason": "No longer offered", "confirmation": "ARCHIVE Installed Agent"},
    )

    assert response.status_code == 409
    assert "2 active Team installation" in (await response.get_json())["error"]


@pytest.mark.asyncio
async def test_system_catalog_template_cannot_use_empty_publisher_team_visibility(client, monkeypatch):
    monkeypatch.setattr(
        backend_app,
        "get_catalog_item",
        lambda _id: {
            "_id": "catalog-system",
            "publisher_type": "system",
            "publisher_team_id": "",
            "latest_version": 1,
        },
    )
    monkeypatch.setattr(
        backend_app,
        "_application_user_for_claims",
        lambda _claims: {"_id": "admin-1", "active": True, "is_sys_admin": True},
    )

    response = await client.patch(
        "/agent-catalog/catalog-system",
        json={"visibility": "team"},
    )

    assert response.status_code == 400
    assert (await response.get_json())["error"] == (
        "System templates must target selected teams or all teams"
    )


@pytest.mark.asyncio
async def test_install_creates_team_local_agent_without_shared_identity(client, monkeypatch):
    updated = {}
    monkeypatch.setattr(
        backend_app,
        "_require_team_access",
        lambda *args, **kwargs: (
            {"_id": "manager-1"},
            {"_id": "team-2", "agent_id": ["existing-agent"]},
        ),
    )
    monkeypatch.setattr(
        backend_app,
        "get_catalog_item",
        lambda _id: {"_id": "catalog-1", "status": "published", "visibility": "all_teams", "latest_version": 1},
    )
    monkeypatch.setattr(backend_app, "is_visible_to_team", lambda *_args: True)
    monkeypatch.setattr(backend_app, "get_active_installation", lambda *_args: None)
    monkeypatch.setattr(
        backend_app,
        "get_catalog_version",
        lambda *_args: {"snapshot": {"agent_name": "Installed Agent", "prompt": {}, "config": {}}},
    )
    monkeypatch.setattr(backend_app, "_validate_agent_model_config", lambda value: value)
    monkeypatch.setattr(backend_app, "_validate_agent_mcp_connections", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        backend_app,
        "insert_agent",
        lambda *args: (SimpleNamespace(inserted_id="new-agent"), "new-agent"),
    )
    monkeypatch.setattr(backend_app, "update_team", lambda **kwargs: updated.update(kwargs))
    monkeypatch.setattr(backend_app, "record_installation", lambda **kwargs: kwargs)
    monkeypatch.setattr(backend_app, "insert_catalog_audit_event", lambda *args, **kwargs: None)

    response = await client.post("/agent-catalog/catalog-1/install", json={"team_id": "team-2"})

    assert response.status_code == 201
    assert (await response.get_json())["agent_id"] == "new-agent"
    assert updated == {"team_id": "team-2", "agent_id": ["existing-agent", "new-agent"]}


@pytest.mark.asyncio
async def test_install_creates_portable_chart_binding(client, monkeypatch):
    chart = {}
    monkeypatch.setattr(
        backend_app,
        "_require_team_access",
        lambda *args, **kwargs: ({"_id": "manager-1"}, {"_id": "team-2", "agent_id": []}),
    )
    monkeypatch.setattr(
        backend_app,
        "get_catalog_item",
        lambda _id: {"_id": "catalog-1", "status": "published", "visibility": "all_teams", "latest_version": 1},
    )
    monkeypatch.setattr(backend_app, "is_visible_to_team", lambda *_args: True)
    monkeypatch.setattr(backend_app, "get_active_installation", lambda *_args: None)
    monkeypatch.setattr(
        backend_app,
        "get_catalog_version",
        lambda *_args: {
            "snapshot": {
                "agent_name": "Chart Agent",
                "prompt": {},
                "config": {
                    "tool_settings": {"chart": True},
                    "chart_settings": {
                        "auto_generate": True,
                        "chart_selection_mode": "auto",
                        "allowed_chart_types": ["line", "bar"],
                    },
                },
            }
        },
    )
    monkeypatch.setattr(backend_app, "_validate_agent_model_config", lambda value: value)
    monkeypatch.setattr(backend_app, "_validate_agent_mcp_connections", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        backend_app,
        "insert_agent",
        lambda *args: (SimpleNamespace(inserted_id="new-agent"), "new-agent"),
    )
    monkeypatch.setattr(backend_app, "insert_chart_binding", lambda **kwargs: chart.update(kwargs))
    monkeypatch.setattr(backend_app, "update_team", lambda **kwargs: None)
    monkeypatch.setattr(backend_app, "record_installation", lambda **kwargs: kwargs)
    monkeypatch.setattr(backend_app, "insert_catalog_audit_event", lambda *args, **kwargs: None)

    response = await client.post("/agent-catalog/catalog-1/install", json={"team_id": "team-2"})

    assert response.status_code == 201
    assert chart["agent_id"] == "new-agent"
    assert chart["auto_generate"] is True
    assert chart["allowed_chart_types"] == ["line", "bar"]


@pytest.mark.asyncio
async def test_catalog_upgrade_requires_catalog_approval_not_generic_revision_publish(client, monkeypatch):
    monkeypatch.setattr(
        backend_app,
        "_require_team_access",
        lambda *args, **kwargs: (
            {"_id": "manager-1"},
            {"_id": "team-1", "agent_id": ["agent-1", "revision-1"]},
        ),
    )
    monkeypatch.setattr(
        backend_app,
        "get_agent_by_id",
        lambda agent_id: {
            "_id": agent_id,
            "lifecycle_status": "active" if agent_id == "agent-1" else "draft",
            "revision_of": "agent-1" if agent_id == "revision-1" else None,
            "catalog_upgrade_request_id": "upgrade-1" if agent_id == "revision-1" else None,
        },
    )

    response = await client.post(
        "/teams/team-1/agents/agent-1/revisions/revision-1/publish"
    )

    assert response.status_code == 409
    assert "Approve this revision from Agent Catalog" in (await response.get_json())["error"]


@pytest.mark.asyncio
async def test_prepare_catalog_upgrade_creates_review_only_revision(client, monkeypatch):
    captured = {}
    active = {
        "_id": "agent-1", "agent_name": "Agent", "lifecycle_status": "active",
        "prompt": {"role": "v1"}, "config": {"llm_profile_id": "system"},
    }
    revision = {
        "_id": "revision-1", "revision_of": "agent-1", "lifecycle_status": "draft",
        "prompt": {"role": "v1"}, "config": {"llm_profile_id": "system"},
    }
    versions = {
        1: {"snapshot": {"agent_name": "Agent", "prompt": {"role": "v1"}, "config": {"llm_profile_id": "system"}}},
        2: {"snapshot": {"agent_name": "Agent", "prompt": {"role": "v2"}, "config": {"llm_profile_id": "system"}}},
    }
    monkeypatch.setattr(
        backend_app,
        "_catalog_upgrade_context",
        lambda *_args, **_kwargs: (
            {"_id": "manager-1"},
            {"_id": "team-1", "agent_id": ["agent-1"]},
            {"version": 1, "installed_agent_id": "agent-1"},
            active,
        ),
    )
    monkeypatch.setattr(backend_app, "get_open_upgrade_request", lambda *_args: None)
    monkeypatch.setattr(backend_app, "get_catalog_item", lambda _id: {"_id": "catalog-1", "latest_version": 2})
    monkeypatch.setattr(backend_app, "get_catalog_version", lambda _id, version: versions[version])
    monkeypatch.setattr(backend_app, "_validate_agent_model_config", lambda value: value)
    monkeypatch.setattr(backend_app, "_validate_agent_mcp_connections", lambda *args, **kwargs: None)
    monkeypatch.setattr(backend_app, "create_or_resume_agent_revision", lambda *args, **kwargs: (revision, True))
    monkeypatch.setattr(backend_app, "update_agent", lambda *args, **kwargs: True)
    monkeypatch.setattr(backend_app, "snapshot_agent_release", lambda _agent: {"agent": active, "bindings": {}})
    monkeypatch.setattr(backend_app, "get_agent_by_id", lambda _id: revision)
    monkeypatch.setattr(backend_app, "agent_revision_fingerprint", lambda _agent: "fingerprint")

    def create_request(**kwargs):
        captured.update(kwargs)
        return {"_id": "upgrade-1", "status": "pending_approval", **kwargs}

    monkeypatch.setattr(backend_app, "create_upgrade_request", create_request)
    monkeypatch.setattr(
        backend_app,
        "get_database",
        lambda: SimpleNamespace(agents=SimpleNamespace(update_one=lambda *args, **kwargs: None)),
    )
    monkeypatch.setattr(backend_app, "update_team", lambda **kwargs: None)
    monkeypatch.setattr(backend_app, "insert_catalog_audit_event", lambda *args, **kwargs: None)

    response = await client.post(
        "/agent-catalog/catalog-1/upgrades",
        json={"team_id": "team-1", "target_version": 2, "conflict_resolution": "preserve_team"},
    )

    assert response.status_code == 201
    assert captured["revision_id"] == "revision-1"
    assert captured["revision_fingerprint"] == "fingerprint"
    assert captured["source_version"] == 1
    assert captured["target_version"] == 2


@pytest.mark.asyncio
async def test_catalog_upgrade_approval_moves_version_and_promotes_revision(client, monkeypatch):
    transitions = []
    request_updates = []
    active = {
        "_id": "agent-1", "agent_name": "Agent", "lifecycle_status": "active",
        "config": {}, "prompt": {}, "update_at": "base",
    }
    revision = {
        "_id": "revision-1", "agent_name": "Agent v2", "lifecycle_status": "draft",
        "revision_of": "agent-1", "revision_base_updated_at": "base",
        "catalog_upgrade_request_id": "upgrade-1", "config": {}, "prompt": {},
        "draft_expires_at": backend_app.datetime.now(backend_app.timezone.utc) + backend_app.timedelta(hours=1),
    }
    monkeypatch.setattr(
        backend_app,
        "_catalog_upgrade_context",
        lambda *_args, **_kwargs: (
            {"_id": "reviewer-1"},
            {"_id": "team-1", "agent_id": ["agent-1", "revision-1"]},
            {"version": 1, "installed_agent_id": "agent-1"},
            active,
        ),
    )
    monkeypatch.setattr(
        backend_app,
        "get_upgrade_request",
        lambda _id: {
            "_id": "upgrade-1", "catalog_item_id": "catalog-1", "team_id": "team-1",
            "status": "pending_approval", "source_version": 1, "target_version": 2,
            "revision_id": "revision-1", "revision_fingerprint": "reviewed-fingerprint",
        },
    )
    monkeypatch.setattr(backend_app, "get_agent_by_id", lambda agent_id: revision if agent_id == "revision-1" else active)
    monkeypatch.setattr(backend_app, "agent_revision_fingerprint", lambda _agent: "reviewed-fingerprint")
    monkeypatch.setattr(backend_app, "_validate_agent_model_config", lambda value: value)
    monkeypatch.setattr(backend_app, "_validate_agent_mcp_connections", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        backend_app,
        "transition_installation",
        lambda **kwargs: transitions.append(kwargs) or True,
    )
    monkeypatch.setattr(backend_app, "publish_agent_revision", lambda *_args: {**active, "agent_name": "Agent v2"})
    monkeypatch.setattr(backend_app, "update_team", lambda **kwargs: None)
    monkeypatch.setattr(backend_app, "update_upgrade_request", lambda request_id, changes: request_updates.append((request_id, changes)) or True)
    monkeypatch.setattr(backend_app, "insert_catalog_audit_event", lambda *args, **kwargs: None)

    response = await client.post(
        "/agent-catalog/catalog-1/upgrades/upgrade-1/approve",
        json={
            "team_id": "team-1",
            "confirmation": "APPROVE UPGRADE v2",
            "reason": "Playground and dependency review passed",
        },
    )

    assert response.status_code == 200
    assert transitions[0]["version"] == 2
    assert request_updates[0][1]["status"] == "applied"
    assert request_updates[0][1]["approval_reason"] == "Playground and dependency review passed"


@pytest.mark.asyncio
async def test_catalog_upgrade_rollback_restores_archived_agent_and_version(client, monkeypatch):
    transitions = []
    restored = {}
    active = {
        "_id": "agent-1", "agent_name": "Agent v2", "lifecycle_status": "active",
        "config": {}, "prompt": {}, "update_at": "v2",
    }
    revision = {
        "_id": "rollback-revision", "lifecycle_status": "draft", "revision_of": "agent-1",
        "revision_base_updated_at": "v2", "config": {}, "prompt": {},
    }
    upgrade = {
        "_id": "upgrade-1", "catalog_item_id": "catalog-1", "team_id": "team-1",
        "status": "applied", "source_version": 1, "target_version": 2,
        "rollback_snapshot": {
            "agent": {"agent_name": "Agent v1", "prompt": {"role": "v1"}, "config": {"temperature": 0.1}},
            "bindings": {"mail_bindings": [{"_id": "old", "agent_id": "agent-1", "email_id": "mail-1"}]},
        },
    }
    monkeypatch.setattr(
        backend_app,
        "_catalog_upgrade_context",
        lambda *_args, **_kwargs: (
            {"_id": "reviewer-1"},
            {"_id": "team-1", "agent_id": ["agent-1"]},
            {"version": 2, "installed_agent_id": "agent-1"},
            active,
        ),
    )
    monkeypatch.setattr(backend_app, "get_upgrade_request", lambda _id: upgrade)
    monkeypatch.setattr(backend_app, "create_or_resume_agent_revision", lambda *args, **kwargs: (revision, True))
    monkeypatch.setattr(backend_app, "_validate_agent_model_config", lambda value: value)
    monkeypatch.setattr(backend_app, "_validate_agent_mcp_connections", lambda *args, **kwargs: None)
    monkeypatch.setattr(backend_app, "update_agent", lambda agent_id, name, prompt, config, **kwargs: restored.update({"name": name, "prompt": prompt, "config": config}))
    monkeypatch.setattr(backend_app, "replace_revision_bindings", lambda revision_id, bindings: restored.update({"bindings": bindings}))
    monkeypatch.setattr(backend_app, "get_agent_by_id", lambda _id: revision)
    monkeypatch.setattr(backend_app, "transition_installation", lambda **kwargs: transitions.append(kwargs) or True)
    monkeypatch.setattr(backend_app, "publish_agent_revision", lambda *_args: {**active, "agent_name": "Agent v1"})
    monkeypatch.setattr(backend_app, "update_upgrade_request", lambda *args, **kwargs: True)
    monkeypatch.setattr(backend_app, "insert_catalog_audit_event", lambda *args, **kwargs: None)

    response = await client.post(
        "/agent-catalog/catalog-1/upgrades/upgrade-1/rollback",
        json={
            "team_id": "team-1",
            "confirmation": "ROLLBACK v2 TO v1",
            "reason": "Production validation failed",
        },
    )

    assert response.status_code == 200
    assert transitions[0]["version"] == 1
    assert restored["name"] == "Agent v1"
    assert restored["bindings"]["mail_bindings"][0]["email_id"] == "mail-1"
