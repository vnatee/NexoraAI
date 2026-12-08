from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from core.run_workspace import (
    RunWorkspaceError,
    canonical_json,
    normalized_choice,
    required_identifier,
    schema_id,
    schema_version,
    utc_datetime,
    validate_payload_against_schema,
    validate_schema_definition,
)
from mongo_table_connecters.mongo_connector import get_database
from mongo_table_connecters.run_workspace import (
    get_run_data_item,
    set_run_data_item_validation,
)

database = get_database()
schemas = database["run_data_schemas"]

SCHEMA_SCOPES = frozenset({"system", "team"})
SCHEMA_STATUSES = frozenset({"draft", "active", "retired"})


def _now() -> datetime:
    return datetime.now(timezone.utc)


def ensure_run_data_schema_indexes() -> None:
    schemas.create_index(
        [("scope", 1), ("team_id", 1), ("schema_id", 1), ("version", 1)],
        unique=True,
        name="run_data_schema_version",
    )
    schemas.create_index(
        [("scope", 1), ("team_id", 1), ("status", 1), ("updated_at", -1)],
        name="run_data_schema_scope_status",
    )


def _scope_identity(
    scope: object,
    team_id: object,
    *,
    allow_system_scope: bool = False,
) -> tuple[str, str]:
    normalized_scope = normalized_choice(scope, SCHEMA_SCOPES, "scope")
    if normalized_scope == "system":
        if not allow_system_scope:
            raise RunWorkspaceError(
                "System schema management requires System Administrator authorization",
                status_code=403,
            )
        return normalized_scope, ""
    return normalized_scope, required_identifier(team_id, "team_id")


def _schema_query(
    *,
    scope: str,
    team_id: str,
    schema_id_value: str,
    version: int,
) -> dict[str, Any]:
    return {
        "scope": scope,
        "team_id": team_id,
        "schema_id": schema_id(schema_id_value),
        "version": schema_version(version),
    }


def create_run_data_schema(
    *,
    scope: str,
    team_id: str = "",
    schema_id_value: str,
    version: int,
    definition: dict[str, Any],
    actor_id: str,
    allow_system_scope: bool = False,
    at: datetime | None = None,
) -> dict[str, Any]:
    normalized_scope, normalized_team = _scope_identity(
        scope,
        team_id,
        allow_system_scope=allow_system_scope,
    )
    normalized_actor = required_identifier(actor_id, "actor_id")
    validate_schema_definition(definition)
    safe_definition = json.loads(
        canonical_json(definition, label="Schema definition")
    )
    created_at = utc_datetime(at)
    document = {
        "_id": str(uuid.uuid4()),
        **_schema_query(
            scope=normalized_scope,
            team_id=normalized_team,
            schema_id_value=schema_id_value,
            version=version,
        ),
        "definition": safe_definition,
        "status": "draft",
        "created_by": normalized_actor,
        "created_at": created_at,
        "updated_at": created_at,
        "activated_by": None,
        "activated_at": None,
        "retired_by": None,
        "retired_at": None,
    }
    try:
        schemas.insert_one(document)
    except DuplicateKeyError as error:
        raise RunWorkspaceError(
            "Schema version already exists and cannot be overwritten",
            status_code=409,
        ) from error
    return document


def _get_managed_schema(
    *,
    scope: str,
    team_id: str,
    schema_id_value: str,
    version: int,
    allow_system_scope: bool,
) -> dict[str, Any]:
    normalized_scope, normalized_team = _scope_identity(
        scope,
        team_id,
        allow_system_scope=allow_system_scope,
    )
    document = schemas.find_one(
        _schema_query(
            scope=normalized_scope,
            team_id=normalized_team,
            schema_id_value=schema_id_value,
            version=version,
        )
    )
    if document is None:
        raise RunWorkspaceError("Schema version was not found", status_code=404)
    return document


def activate_run_data_schema(
    *,
    scope: str,
    team_id: str = "",
    schema_id_value: str,
    version: int,
    actor_id: str,
    allow_system_scope: bool = False,
    at: datetime | None = None,
) -> dict[str, Any]:
    current = _get_managed_schema(
        scope=scope,
        team_id=team_id,
        schema_id_value=schema_id_value,
        version=version,
        allow_system_scope=allow_system_scope,
    )
    if current.get("status") != "draft":
        raise RunWorkspaceError(
            "Only a draft schema version can be activated",
            status_code=409,
        )
    now = utc_datetime(at)
    result = schemas.find_one_and_update(
        {"_id": current["_id"], "status": "draft"},
        {
            "$set": {
                "status": "active",
                "activated_by": required_identifier(actor_id, "actor_id"),
                "activated_at": now,
                "updated_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if result is None:
        raise RunWorkspaceError(
            "Schema version changed while it was being activated",
            status_code=409,
        )
    return result


def retire_run_data_schema(
    *,
    scope: str,
    team_id: str = "",
    schema_id_value: str,
    version: int,
    actor_id: str,
    allow_system_scope: bool = False,
    at: datetime | None = None,
) -> dict[str, Any]:
    current = _get_managed_schema(
        scope=scope,
        team_id=team_id,
        schema_id_value=schema_id_value,
        version=version,
        allow_system_scope=allow_system_scope,
    )
    if current.get("status") != "active":
        raise RunWorkspaceError(
            "Only an active schema version can be retired",
            status_code=409,
        )
    now = utc_datetime(at)
    result = schemas.find_one_and_update(
        {"_id": current["_id"], "status": "active"},
        {
            "$set": {
                "status": "retired",
                "retired_by": required_identifier(actor_id, "actor_id"),
                "retired_at": now,
                "updated_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if result is None:
        raise RunWorkspaceError(
            "Schema version changed while it was being retired",
            status_code=409,
        )
    return result


def get_active_run_data_schema(
    *,
    team_id: str,
    schema_id_value: str,
    version: int,
) -> dict[str, Any]:
    normalized_team = required_identifier(team_id, "team_id")
    identity = {
        "schema_id": schema_id(schema_id_value),
        "version": schema_version(version),
        "status": "active",
    }
    team_schema = schemas.find_one(
        {**identity, "scope": "team", "team_id": normalized_team}
    )
    if team_schema is not None:
        return team_schema
    system_schema = schemas.find_one({**identity, "scope": "system", "team_id": ""})
    if system_schema is None:
        raise RunWorkspaceError(
            "No active schema version is available for this Team",
            status_code=409,
        )
    return system_schema


def ensure_system_run_data_schema(
    *,
    schema_id_value: str,
    version: int,
    definition: dict[str, Any],
    actor_id: str = "system:run-workspace",
) -> dict[str, Any]:
    normalized_definition = json.loads(
        canonical_json(
            validate_schema_definition(definition),
            label="Schema definition",
        )
    )
    identity = _schema_query(
        scope="system",
        team_id="",
        schema_id_value=schema_id_value,
        version=version,
    )
    existing = schemas.find_one(identity)
    if existing is None:
        existing = create_run_data_schema(
            scope="system",
            schema_id_value=schema_id_value,
            version=version,
            definition=normalized_definition,
            actor_id=actor_id,
            allow_system_scope=True,
        )
    if existing.get("definition") != normalized_definition:
        raise RunWorkspaceError(
            "Built-in schema version differs from the stored immutable definition; "
            "publish a new schema version",
            status_code=409,
        )
    if existing.get("status") == "draft":
        return activate_run_data_schema(
            scope="system",
            schema_id_value=schema_id_value,
            version=version,
            actor_id=actor_id,
            allow_system_scope=True,
        )
    if existing.get("status") != "active":
        raise RunWorkspaceError(
            "Built-in schema version is retired; publish a new schema version",
            status_code=409,
        )
    return existing


def validate_run_data_item(
    item_id: str,
    *,
    run_id: str,
    team_id: str,
    actor_id: str = "",
    agent_id: str = "",
    at: datetime | None = None,
) -> dict[str, Any]:
    item = get_run_data_item(
        item_id,
        run_id=run_id,
        team_id=team_id,
        actor_id=actor_id,
        agent_id=agent_id,
    )
    if item.get("status") != "staged":
        raise RunWorkspaceError(
            "Only staged structured data can be validated",
            status_code=409,
        )
    schema = get_active_run_data_schema(
        team_id=team_id,
        schema_id_value=str(item.get("schema_id") or ""),
        version=int(item.get("schema_version") or 0),
    )
    try:
        validate_payload_against_schema(
            item.get("payload"),
            dict(schema.get("definition") or {}),
        )
    except RunWorkspaceError:
        set_run_data_item_validation(
            item["_id"],
            run_id=run_id,
            team_id=team_id,
            actor_id=actor_id,
            agent_id=agent_id,
            target_status="rejected",
            validation_code="schema_validation_failed",
            at=at,
        )
        raise
    return set_run_data_item_validation(
        item["_id"],
        run_id=run_id,
        team_id=team_id,
        actor_id=actor_id,
        agent_id=agent_id,
        target_status="validated",
        validation_code="schema_validation_passed",
        at=at,
    )


def serialize_run_data_schema(document: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(document.get("_id") or ""),
        "scope": str(document.get("scope") or ""),
        "team_id": str(document.get("team_id") or ""),
        "schema_id": str(document.get("schema_id") or ""),
        "version": int(document.get("version") or 0),
        "definition": dict(document.get("definition") or {}),
        "status": normalized_choice(
            document.get("status"),
            SCHEMA_STATUSES,
            "status",
        ),
        "created_at": document.get("created_at"),
        "updated_at": document.get("updated_at"),
        "activated_at": document.get("activated_at"),
        "retired_at": document.get("retired_at"),
    }
