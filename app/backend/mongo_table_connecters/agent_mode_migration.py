from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from core.agent_modes import AGENT_MODES
from mongo_table_connecters.mongo_connector import get_database

MIGRATION_ID = "schema:agent_mode:v1"
OLD_TO_NEW = {"legacy": "knowledge", "langgraph": "agentic"}


def _reject_unknown(collection: Any, field: str) -> None:
    unknown = collection.find_one(
        {
            field: {
                "$exists": True,
                "$nin": [*OLD_TO_NEW, *AGENT_MODES],
            }
        },
        {"_id": 1, field: 1},
    )
    if unknown:
        raise RuntimeError(
            f"Agent Mode migration found an unsupported value in {field} for record {unknown.get('_id')}"
        )


def migrate_agent_mode_contract() -> dict[str, int]:
    """Move persisted product semantics from runtime names to Agent Modes.

    This is an idempotent schema migration, not a runtime compatibility alias.
    New application code reads and writes only ``agent_mode``.
    """

    db = get_database()
    agents = db["agents"]
    versions = db["agent_catalog_versions"]
    usage = db["users_usage"]

    _reject_unknown(agents, "config.runtime")
    _reject_unknown(agents, "config.agent_mode")
    _reject_unknown(versions, "snapshot.config.runtime")
    _reject_unknown(versions, "snapshot.config.agent_mode")
    _reject_unknown(versions, "requirements.runtime")
    _reject_unknown(versions, "requirements.agent_mode")
    _reject_unknown(usage, "metadata.runtime")
    _reject_unknown(usage, "metadata.agent_mode")

    counts: dict[str, int] = {}
    for old, new in OLD_TO_NEW.items():
        counts[f"agents_{old}"] = agents.update_many(
            {"config.runtime": old},
            {"$set": {"config.agent_mode": new}, "$unset": {"config.runtime": ""}},
        ).modified_count
        counts[f"catalog_snapshots_{old}"] = versions.update_many(
            {"snapshot.config.runtime": old},
            {
                "$set": {"snapshot.config.agent_mode": new},
                "$unset": {"snapshot.config.runtime": ""},
            },
        ).modified_count
        counts[f"catalog_requirements_{old}"] = versions.update_many(
            {"requirements.runtime": old},
            {
                "$set": {"requirements.agent_mode": new},
                "$unset": {"requirements.runtime": ""},
            },
        ).modified_count
        counts[f"usage_{old}"] = usage.update_many(
            {"metadata.runtime": old},
            {
                "$set": {"metadata.agent_mode": new},
                "$unset": {"metadata.runtime": ""},
            },
        ).modified_count

    counts["agents_defaulted"] = agents.update_many(
        {
            "config.agent_mode": {"$exists": False},
            "config.runtime": {"$exists": False},
        },
        {"$set": {"config.agent_mode": "knowledge"}},
    ).modified_count
    counts["catalog_snapshots_defaulted"] = versions.update_many(
        {
            "snapshot.config.agent_mode": {"$exists": False},
            "snapshot.config.runtime": {"$exists": False},
        },
        {"$set": {"snapshot.config.agent_mode": "knowledge"}},
    ).modified_count
    counts["catalog_requirements_defaulted"] = versions.update_many(
        {
            "requirements.agent_mode": {"$exists": False},
            "requirements.runtime": {"$exists": False},
        },
        {"$set": {"requirements.agent_mode": "knowledge"}},
    ).modified_count

    db["application_settings"].update_one(
        {"_id": MIGRATION_ID},
        {
            "$set": {
                "status": "complete",
                "counts": counts,
                "completed_at": datetime.now(timezone.utc),
            }
        },
        upsert=True,
    )
    return counts
