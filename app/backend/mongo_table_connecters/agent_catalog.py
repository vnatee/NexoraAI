from __future__ import annotations

import copy
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from mongo_table_connecters.mongo_connector import get_database

db = get_database()
items_collection = db["agent_catalog_items"]
versions_collection = db["agent_catalog_versions"]
installations_collection = db["agent_catalog_installations"]
audit_collection = db["agent_catalog_audit_events"]
upgrade_collection = db["agent_catalog_upgrade_requests"]

TEAM_LOCAL_CONFIG_PATHS = {
    "config.knowledge_scope_mode",
    "config.knowledge_data_group_ids",
    "config.tool_settings.mcp_server_ids",
    "config.tool_settings.mcp_tool_allowlists",
    "config.tool_settings.web_search_connection_id",
    "config.tool_settings.subagent_ids",
}
SENSITIVE_PATH_PARTS = {"secret", "password", "token", "api_key", "credential", "connection_string"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def ensure_agent_catalog_indexes() -> None:
    items_collection.create_index([("status", 1), ("visibility", 1), ("publisher_team_id", 1)])
    items_collection.create_index([("source_agent_id", 1)], unique=True)
    versions_collection.create_index([("catalog_item_id", 1), ("version", 1)], unique=True)
    installations_collection.create_index(
        [("catalog_item_id", 1), ("version", 1), ("team_id", 1)], unique=True
    )
    installations_collection.create_index([("team_id", 1), ("status", 1)])
    audit_collection.create_index([("created_at", -1)])
    upgrade_collection.create_index(
        [("catalog_item_id", 1), ("team_id", 1), ("created_at", -1)]
    )
    upgrade_collection.create_index([("revision_id", 1)], sparse=True)


def sanitized_agent_snapshot(agent: dict[str, Any]) -> dict[str, Any]:
    """Return a portable snapshot without tenant/team integration bindings."""
    config = copy.deepcopy(agent.get("config") or {})
    source_group_ids = list(config.get("knowledge_data_group_ids") or [])
    # Data Group IDs are Team-local and must never be copied through the
    # Catalog. Installed Agents start user-selectable until their Team manager
    # explicitly assigns local Knowledge.
    config["knowledge_scope_mode"] = "user_selectable"
    config["knowledge_data_group_ids"] = []
    config["knowledge_data_group_setup_required"] = bool(source_group_ids)
    tool_settings = config.get("tool_settings")
    if not isinstance(tool_settings, dict):
        tool_settings = {}
        config["tool_settings"] = tool_settings
    tool_settings["mcp_server_ids"] = []
    tool_settings["mcp_tool_allowlists"] = {}
    tool_settings["web_search_connection_id"] = ""
    tool_settings["subagent_ids"] = []
    return {
        "agent_name": str(agent.get("agent_name") or "").strip(),
        "prompt": copy.deepcopy(agent.get("prompt") or {}),
        "config": config,
    }


def snapshot_requirements(snapshot: dict[str, Any]) -> dict[str, Any]:
    config = snapshot.get("config") or {}
    tools = config.get("tool_settings") or {}
    return {
        "llm_profile_id": str(config.get("llm_profile_id") or "system"),
        "agent_mode": str(config.get("agent_mode") or "knowledge"),
        "uses_knowledge": str(tools.get("knowledge_search") or "disabled") != "disabled",
        "requires_data_group_assignment": config.get(
            "knowledge_data_group_setup_required"
        ) is True,
        "declared_tools": sorted(
            key
            for key in (
                "external_database",
                "rest_integrations",
                "mail",
                "business_documents",
                "messaging",
                "mcp",
                "chart",
                "web_search",
                "subagents",
            )
            if tools.get(key) is True
        ),
    }


def publish_agent(
    *,
    agent: dict[str, Any],
    publisher_team_id: str,
    created_by: str,
    summary: str,
    usage_instructions: str,
    tags: list[str],
    category: str,
    visibility: str,
    allowed_team_ids: list[str],
    publisher_type: str = "team",
) -> tuple[dict[str, Any], int]:
    now = _now()
    source_agent_id = str(agent.get("_id") or "")
    item = items_collection.find_one({"source_agent_id": source_agent_id, "delete_at": None})
    if item:
        catalog_item_id = str(item["_id"])
        version = int(item.get("latest_version") or 0) + 1
        items_collection.update_one(
            {"_id": catalog_item_id},
            {"$set": {
                "name": str(agent.get("agent_name") or "").strip(),
                "summary": summary,
                "usage_instructions": usage_instructions,
                "tags": tags,
                "category": category,
                "visibility": visibility,
                "allowed_team_ids": allowed_team_ids,
                "status": "published",
                "latest_version": version,
                "updated_at": now,
            }},
        )
    else:
        catalog_item_id = str(uuid.uuid4())
        version = 1
        item = {
            "_id": catalog_item_id,
            "name": str(agent.get("agent_name") or "").strip(),
            "summary": summary,
            "usage_instructions": usage_instructions,
            "tags": tags,
            "category": category,
            "publisher_type": publisher_type,
            "publisher_team_id": publisher_team_id,
            "source_agent_id": source_agent_id,
            "visibility": visibility,
            "allowed_team_ids": allowed_team_ids,
            "status": "published",
            "latest_version": version,
            "created_by": created_by,
            "created_at": now,
            "updated_at": now,
            "delete_at": None,
        }
        items_collection.insert_one(item)

    snapshot = sanitized_agent_snapshot(agent)
    versions_collection.insert_one({
        "_id": str(uuid.uuid4()),
        "catalog_item_id": catalog_item_id,
        "version": version,
        "source_agent_id": source_agent_id,
        "snapshot": snapshot,
        "requirements": snapshot_requirements(snapshot),
        "created_by": created_by,
        "created_at": now,
    })
    return items_collection.find_one({"_id": catalog_item_id}), version


def list_catalog_items(*, team_id: str | None = None, include_unpublished: bool = False) -> list[dict[str, Any]]:
    query: dict[str, Any] = {"delete_at": None}
    if not include_unpublished:
        query["status"] = "published"
    items = list(items_collection.find(query).sort([("updated_at", -1), ("name", 1)]))
    if not team_id:
        return items
    return [item for item in items if is_visible_to_team(item, team_id)]


def is_visible_to_team(item: dict[str, Any], team_id: str) -> bool:
    if item.get("status") != "published":
        return False
    visibility = str(item.get("visibility") or "team")
    return (
        visibility == "all_teams"
        or (visibility == "team" and str(item.get("publisher_team_id") or "") == team_id)
        or (visibility == "selected_teams" and team_id in {str(value) for value in item.get("allowed_team_ids") or []})
    )


def get_catalog_item(catalog_item_id: str) -> dict[str, Any] | None:
    return items_collection.find_one({"_id": catalog_item_id, "delete_at": None})


def get_catalog_version(catalog_item_id: str, version: int) -> dict[str, Any] | None:
    return versions_collection.find_one({"catalog_item_id": catalog_item_id, "version": version})


def get_installation(catalog_item_id: str, version: int, team_id: str) -> dict[str, Any] | None:
    return installations_collection.find_one({
        "catalog_item_id": catalog_item_id,
        "version": version,
        "team_id": team_id,
        "status": "active",
    })


def get_active_installation(catalog_item_id: str, team_id: str) -> dict[str, Any] | None:
    return installations_collection.find_one({
        "catalog_item_id": catalog_item_id,
        "team_id": team_id,
        "status": "active",
    })


def record_installation(*, catalog_item_id: str, version: int, team_id: str, agent_id: str, created_by: str) -> dict[str, Any]:
    now = _now()
    installation = {
        "_id": str(uuid.uuid4()),
        "catalog_item_id": catalog_item_id,
        "version": version,
        "team_id": team_id,
        "installed_agent_id": agent_id,
        "status": "active",
        "created_by": created_by,
        "created_at": now,
        "updated_at": now,
    }
    installations_collection.insert_one(installation)
    return installation


def installations_for_team(team_id: str) -> list[dict[str, Any]]:
    return list(installations_collection.find({"team_id": team_id, "status": "active"}))


def update_catalog_item(catalog_item_id: str, changes: dict[str, Any]) -> bool:
    changes = {**changes, "updated_at": _now()}
    return items_collection.update_one(
        {"_id": catalog_item_id, "delete_at": None}, {"$set": changes}
    ).matched_count > 0


def active_installation_count(catalog_item_id: str) -> int:
    return int(
        installations_collection.count_documents(
            {"catalog_item_id": catalog_item_id, "status": "active"}
        )
    )


def pending_upgrade_count(catalog_item_id: str) -> int:
    return int(
        upgrade_collection.count_documents(
            {"catalog_item_id": catalog_item_id, "status": "pending_approval"}
        )
    )


def archive_catalog_item(
    catalog_item_id: str, *, actor_id: str, reason: str
) -> bool:
    """Hide an unused Catalog entry while retaining versions and audit history."""
    now = _now()
    return items_collection.update_one(
        {
            "_id": catalog_item_id,
            "delete_at": None,
            "status": {"$in": ["unpublished", "retired"]},
        },
        {
            "$set": {
                "status": "archived",
                "delete_at": now,
                "archived_at": now,
                "archived_by": actor_id,
                "archive_reason": reason,
                "updated_at": now,
            }
        },
    ).modified_count == 1


def deactivate_installations_for_agent(
    agent_id: str, *, actor_id: str, reason: str
) -> int:
    """Close Catalog installation state when its Team-local Agent is removed."""
    now = _now()
    installations = list(
        installations_collection.find(
            {"installed_agent_id": agent_id, "status": "active"},
            {"catalog_item_id": 1, "team_id": 1},
        )
    )
    result = installations_collection.update_many(
        {"installed_agent_id": agent_id, "status": "active"},
        {
            "$set": {
                "status": "removed",
                "removed_at": now,
                "removed_by": actor_id,
                "removal_reason": reason,
                "updated_at": now,
            }
        },
    )
    for installation in installations:
        upgrade_collection.update_many(
            {
                "catalog_item_id": str(installation.get("catalog_item_id") or ""),
                "team_id": str(installation.get("team_id") or ""),
                "status": "pending_approval",
            },
            {
                "$set": {
                    "status": "cancelled",
                    "cancelled_at": now,
                    "cancelled_by": actor_id,
                    "cancellation_reason": reason,
                    "updated_at": now,
                }
            },
        )
    return int(result.modified_count)


def insert_catalog_audit_event(
    event: str,
    *,
    actor_id: str,
    catalog_item_id: str,
    team_id: str | None = None,
    version: int | None = None,
) -> None:
    audit_collection.insert_one({
        "_id": str(uuid.uuid4()),
        "event": event,
        "actor_id": actor_id,
        "catalog_item_id": catalog_item_id,
        "team_id": team_id,
        "version": version,
        "created_at": _now(),
    })


def _same(left: Any, right: Any) -> bool:
    return left == right


def _is_team_local_path(path: str) -> bool:
    return any(path == value or path.startswith(f"{value}.") for value in TEAM_LOCAL_CONFIG_PATHS)


def _is_sensitive_path(path: str) -> bool:
    normalized = path.casefold().replace("-", "_")
    return any(part in normalized for part in SENSITIVE_PATH_PARTS)


def _merge_three_way(
    base: Any,
    current: Any,
    target: Any,
    *,
    path: str,
    conflict_resolution: str,
) -> Any:
    if _is_team_local_path(path):
        return copy.deepcopy(current)
    if all(isinstance(value, dict) for value in (base, current, target)):
        result: dict[str, Any] = {}
        for key in sorted(set(base) | set(current) | set(target)):
            child_path = f"{path}.{key}" if path else key
            value = _merge_three_way(
                base.get(key), current.get(key), target.get(key),
                path=child_path, conflict_resolution=conflict_resolution,
            )
            if value is not None or key in current or key in target:
                result[key] = value
        return result
    if _same(current, base):
        return copy.deepcopy(target)
    if _same(target, base) or _same(current, target):
        return copy.deepcopy(current)
    return copy.deepcopy(current if conflict_resolution == "preserve_team" else target)


def merge_catalog_upgrade(
    *,
    base_snapshot: dict[str, Any],
    current_agent: dict[str, Any],
    target_snapshot: dict[str, Any],
    conflict_resolution: str,
) -> dict[str, Any]:
    if conflict_resolution not in {"preserve_team", "use_catalog"}:
        raise ValueError("conflict_resolution must be preserve_team or use_catalog")
    current_snapshot = {
        "agent_name": str(current_agent.get("agent_name") or ""),
        "prompt": copy.deepcopy(current_agent.get("prompt") or {}),
        "config": copy.deepcopy(current_agent.get("config") or {}),
    }
    return _merge_three_way(
        base_snapshot, current_snapshot, target_snapshot,
        path="", conflict_resolution=conflict_resolution,
    )


def _flatten(value: Any, *, path: str = "") -> dict[str, Any]:
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for key in sorted(value):
            child = f"{path}.{key}" if path else str(key)
            result.update(_flatten(value[key], path=child))
        return result
    return {path: value}


def _display_value(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False, sort_keys=True) if not isinstance(value, str) else value
    return text if len(text) <= 800 else f"{text[:797]}..."


def catalog_upgrade_diff(
    *,
    base_snapshot: dict[str, Any],
    current_agent: dict[str, Any],
    target_snapshot: dict[str, Any],
) -> list[dict[str, Any]]:
    current_snapshot = {
        "agent_name": str(current_agent.get("agent_name") or ""),
        "prompt": copy.deepcopy(current_agent.get("prompt") or {}),
        "config": copy.deepcopy(current_agent.get("config") or {}),
    }
    base = _flatten(base_snapshot)
    current = _flatten(current_snapshot)
    target = _flatten(target_snapshot)
    rows = []
    for path in sorted(set(base) | set(current) | set(target)):
        old, local, new = base.get(path), current.get(path), target.get(path)
        catalog_changed = not _same(old, new)
        team_changed = not _same(old, local)
        if not catalog_changed and not team_changed:
            continue
        if _is_team_local_path(path):
            status = "preserved_team_binding"
        elif catalog_changed and team_changed and not _same(local, new):
            status = "conflict"
        elif catalog_changed:
            status = "catalog_change"
        else:
            status = "team_change"
        # Team-bound identifiers are intentionally never returned to the browser.
        if path == "config.appearance.icon_data_url":
            old_display = "Custom icon" if old else "Default icon"
            local_display = "Custom icon" if local else "Default icon"
            new_display = "Custom icon" if new else "Default icon"
        elif _is_team_local_path(path):
            old_display = local_display = new_display = "Preserved Team-local value"
        elif _is_sensitive_path(path):
            old_display = local_display = new_display = "[REDACTED]"
        else:
            old_display, local_display, new_display = map(
                _display_value, (old, local, new)
            )
        rows.append({
            "path": path,
            "status": status,
            "base": old_display,
            "current": local_display,
            "target": new_display,
        })
    return rows


def get_open_upgrade_request(catalog_item_id: str, team_id: str) -> dict[str, Any] | None:
    document = upgrade_collection.find_one(
        {
            "catalog_item_id": catalog_item_id,
            "team_id": team_id,
            "status": {"$in": ["pending_approval", "approved"]},
        },
        sort=[("created_at", -1)],
    )
    if not document:
        return None
    revision_id = str(document.get("revision_id") or "")
    revision = db["agents"].find_one({"_id": revision_id, "delete_at": None}) if revision_id else None
    expires_at = (revision or {}).get("draft_expires_at")
    if not revision or (isinstance(expires_at, datetime) and (
        expires_at.replace(tzinfo=timezone.utc) if expires_at.tzinfo is None else expires_at
    ) <= _now()):
        upgrade_collection.update_one(
            {"_id": document["_id"], "status": document.get("status")},
            {"$set": {"status": "expired", "expired_at": _now(), "updated_at": _now()}},
        )
        return None
    return document


def get_latest_applied_upgrade(catalog_item_id: str, team_id: str) -> dict[str, Any] | None:
    return upgrade_collection.find_one(
        {
            "catalog_item_id": catalog_item_id,
            "team_id": team_id,
            "status": "applied",
        },
        sort=[("applied_at", -1)],
    )


def create_upgrade_request(
    *,
    catalog_item_id: str,
    team_id: str,
    installed_agent_id: str,
    source_version: int,
    target_version: int,
    revision_id: str,
    revision_fingerprint: str,
    conflict_resolution: str,
    diff: list[dict[str, Any]],
    rollback_snapshot: dict[str, Any],
    created_by: str,
) -> dict[str, Any]:
    if get_open_upgrade_request(catalog_item_id, team_id):
        raise ValueError("This Team already has an Agent Catalog upgrade awaiting approval")
    now = _now()
    document = {
        "_id": str(uuid.uuid4()),
        "catalog_item_id": catalog_item_id,
        "team_id": team_id,
        "installed_agent_id": installed_agent_id,
        "source_version": source_version,
        "target_version": target_version,
        "revision_id": revision_id,
        "revision_fingerprint": revision_fingerprint,
        "conflict_resolution": conflict_resolution,
        "diff": copy.deepcopy(diff),
        "rollback_snapshot": copy.deepcopy(rollback_snapshot),
        "status": "pending_approval",
        "created_by": created_by,
        "created_at": now,
        "updated_at": now,
    }
    upgrade_collection.insert_one(document)
    return document


def get_upgrade_request(request_id: str) -> dict[str, Any] | None:
    return upgrade_collection.find_one({"_id": request_id})


def update_upgrade_request(request_id: str, changes: dict[str, Any]) -> bool:
    return upgrade_collection.update_one(
        {"_id": request_id}, {"$set": {**changes, "updated_at": _now()}}
    ).modified_count > 0


def transition_installation(
    *,
    catalog_item_id: str,
    team_id: str,
    expected_version: int,
    version: int,
    agent_id: str,
) -> bool:
    return installations_collection.update_one(
        {
            "catalog_item_id": catalog_item_id,
            "team_id": team_id,
            "status": "active",
            "installed_agent_id": agent_id,
            "version": expected_version,
        },
        {"$set": {"version": version, "updated_at": _now()}},
    ).modified_count > 0


def public_upgrade_request(document: dict[str, Any] | None) -> dict[str, Any] | None:
    if not document:
        return None
    rows = document.get("diff") if isinstance(document.get("diff"), list) else []
    return {
        "_id": str(document.get("_id") or ""),
        "source_version": int(document.get("source_version") or 0),
        "target_version": int(document.get("target_version") or 0),
        "revision_id": str(document.get("revision_id") or ""),
        "status": str(document.get("status") or ""),
        "conflict_resolution": str(document.get("conflict_resolution") or ""),
        "conflict_count": sum(row.get("status") == "conflict" for row in rows),
        "change_count": len(rows),
        "diff": copy.deepcopy(rows),
        "created_at": document.get("created_at"),
        "applied_at": document.get("applied_at"),
        "rolled_back_at": document.get("rolled_back_at"),
    }
