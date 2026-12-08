from __future__ import annotations

from typing import Any

from core.run_workspace import required_identifier
from mongo_table_connecters.run_data_schemas import ensure_system_run_data_schema

WORKFLOW_REQUEST_SCHEMA = "insightsphere.workflow_request"
SOURCE_BUNDLE_SCHEMA = "insightsphere.source_bundle"
ANALYSIS_SCHEMA = "insightsphere.analysis"
VISUAL_BRIEF_SCHEMA = "insightsphere.visual_brief"
BUILTIN_SCHEMA_VERSION = 1


def _string(maximum: int, *, minimum: int = 0) -> dict[str, Any]:
    result: dict[str, Any] = {"type": "string", "maxLength": maximum}
    if minimum:
        result["minLength"] = minimum
    return result


BUILTIN_SCHEMAS: dict[str, dict[str, Any]] = {
    WORKFLOW_REQUEST_SCHEMA: {
        "type": "object",
        "properties": {
            "objective": _string(4000, minimum=1),
            "instructions": _string(4000),
            "source_constraints": {
                "type": "array",
                "items": _string(500, minimum=1),
                "maxItems": 30,
            },
        },
        "required": ["objective"],
        "additionalProperties": False,
    },
    SOURCE_BUNDLE_SCHEMA: {
        "type": "object",
        "properties": {
            "sources": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "title": _string(300, minimum=1),
                        "reference": _string(1000, minimum=1),
                        "content": _string(20000, minimum=1),
                        "observed_at": _string(100),
                    },
                    "required": ["title", "reference", "content"],
                    "additionalProperties": False,
                },
                "minItems": 1,
                "maxItems": 100,
            },
            "collection_notes": _string(2000),
        },
        "required": ["sources"],
        "additionalProperties": False,
    },
    ANALYSIS_SCHEMA: {
        "type": "object",
        "properties": {
            "summary": _string(4000, minimum=1),
            "findings": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "title": _string(200, minimum=1),
                        "body": _string(2000, minimum=1),
                        "tone": {
                            "type": "string",
                            "enum": ["neutral", "positive", "warning", "negative", "info"],
                        },
                    },
                    "required": ["title", "body", "tone"],
                    "additionalProperties": False,
                },
                "minItems": 1,
                "maxItems": 20,
            },
            "metrics": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "label": _string(100, minimum=1),
                        "value": _string(100, minimum=1),
                        "detail": _string(300),
                        "trend": {
                            "type": "string",
                            "enum": ["neutral", "up", "down", "info"],
                        },
                    },
                    "required": ["label", "value", "trend"],
                    "additionalProperties": False,
                },
                "maxItems": 8,
            },
            "sources": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "title": _string(300, minimum=1),
                        "reference": _string(1000, minimum=1),
                    },
                    "required": ["title", "reference"],
                    "additionalProperties": False,
                },
                "maxItems": 30,
            },
        },
        "required": ["summary", "findings", "sources"],
        "additionalProperties": False,
    },
    VISUAL_BRIEF_SCHEMA: {
        "type": "object",
        "properties": {
            "title": _string(160, minimum=1),
            "subtitle": _string(240),
            "as_of": _string(100),
            "locale": _string(35),
            "palette": {
                "type": "string",
                "enum": ["insightsphere", "slate", "emerald"],
            },
            "summary": _string(2000, minimum=1),
            "metrics": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "label": _string(80, minimum=1),
                        "value": _string(80, minimum=1),
                        "detail": _string(160),
                        "trend": {
                            "type": "string",
                            "enum": ["neutral", "up", "down", "info"],
                        },
                    },
                    "required": ["label", "value", "trend"],
                    "additionalProperties": False,
                },
                "maxItems": 8,
            },
            "highlights": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "title": _string(120, minimum=1),
                        "body": _string(800, minimum=1),
                        "tone": {
                            "type": "string",
                            "enum": ["neutral", "positive", "warning", "negative", "info"],
                        },
                    },
                    "required": ["title", "body", "tone"],
                    "additionalProperties": False,
                },
                "maxItems": 8,
            },
            "sections": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "title": _string(140, minimum=1),
                        "body": _string(1600),
                        "bullets": {
                            "type": "array",
                            "items": _string(500, minimum=1),
                            "maxItems": 10,
                        },
                    },
                    "required": ["title", "body"],
                    "additionalProperties": False,
                },
                "minItems": 1,
                "maxItems": 12,
            },
            "sources": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "title": _string(200, minimum=1),
                        "reference": _string(500, minimum=1),
                        "observed_at": _string(100),
                    },
                    "required": ["title", "reference"],
                    "additionalProperties": False,
                },
                "maxItems": 30,
            },
            "disclaimer": _string(1000),
        },
        "required": ["title", "summary", "sections", "sources"],
        "additionalProperties": False,
    },
}


def ensure_builtin_workflow_schemas() -> None:
    for schema_id, definition in BUILTIN_SCHEMAS.items():
        ensure_system_run_data_schema(
            schema_id_value=schema_id,
            version=BUILTIN_SCHEMA_VERSION,
            definition=definition,
        )


def intelligence_brief_task_plan(
    *,
    request_item_id: str,
    collector_agent_id: str,
    analyst_agent_id: str,
    brief_editor_agent_id: str,
) -> list[dict[str, Any]]:
    request_id = required_identifier(request_item_id, "request_item_id")
    collector = required_identifier(collector_agent_id, "collector_agent_id")
    analyst = required_identifier(analyst_agent_id, "analyst_agent_id")
    editor = required_identifier(brief_editor_agent_id, "brief_editor_agent_id")
    return [
        {
            "task_key": "collect_sources",
            "task_type": "agent",
            "phase": "collecting",
            "instruction": (
                "Fulfil the authorized workflow objective. Collect relevant information "
                "using only the Agent's configured Knowledge and read-only integrations. "
                "Preserve a clear reference for every source and do not invent content."
            ),
            "assigned_agent_id": collector,
            "input_item_ids": [request_id],
            "expected_schema_id": SOURCE_BUNDLE_SCHEMA,
            "expected_schema_version": BUILTIN_SCHEMA_VERSION,
        },
        {
            "task_key": "validate_sources",
            "task_type": "validate_data",
            "phase": "validating",
            "instruction": "Validate the collected source bundle against its schema.",
            "depends_on_task_keys": ["collect_sources"],
        },
        {
            "task_key": "analyze_sources",
            "task_type": "agent",
            "phase": "processing",
            "instruction": (
                "Analyze only the validated source bundle. Separate evidence from "
                "interpretation, preserve source references, and state concise findings."
            ),
            "assigned_agent_id": analyst,
            "depends_on_task_keys": ["validate_sources"],
            "expected_schema_id": ANALYSIS_SCHEMA,
            "expected_schema_version": BUILTIN_SCHEMA_VERSION,
        },
        {
            "task_key": "validate_analysis",
            "task_type": "validate_data",
            "phase": "processing",
            "instruction": "Validate the analysis output against its schema.",
            "depends_on_task_keys": ["analyze_sources"],
        },
        {
            "task_key": "prepare_visual_brief",
            "task_type": "agent",
            "phase": "processing",
            "instruction": (
                "Transform the validated analysis into a concise visual brief payload. "
                "Keep factual statements traceable to the supplied source references."
            ),
            "assigned_agent_id": editor,
            "depends_on_task_keys": ["validate_analysis"],
            "expected_schema_id": VISUAL_BRIEF_SCHEMA,
            "expected_schema_version": BUILTIN_SCHEMA_VERSION,
        },
        {
            "task_key": "validate_visual_brief",
            "task_type": "validate_data",
            "phase": "processing",
            "instruction": "Validate the visual brief payload against its schema.",
            "depends_on_task_keys": ["prepare_visual_brief"],
        },
        {
            "task_key": "render_visual_brief",
            "task_type": "render_visual_brief",
            "phase": "processing",
            "instruction": "Render the validated visual brief deterministically.",
            "depends_on_task_keys": ["validate_visual_brief"],
        },
    ]
