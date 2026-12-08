from __future__ import annotations

from core.run_workflow_templates import (
    ANALYSIS_SCHEMA,
    BUILTIN_SCHEMAS,
    SOURCE_BUNDLE_SCHEMA,
    VISUAL_BRIEF_SCHEMA,
    intelligence_brief_task_plan,
)
from core.run_workspace import validate_payload_against_schema


def test_builtin_workflow_schemas_accept_contract_examples():
    validate_payload_against_schema(
        {
            "sources": [
                {
                    "title": "Source A",
                    "reference": "document-a, page 1",
                    "content": "Validated source content",
                }
            ]
        },
        BUILTIN_SCHEMAS[SOURCE_BUNDLE_SCHEMA],
    )
    validate_payload_against_schema(
        {
            "summary": "Summary",
            "findings": [
                {"title": "Finding", "body": "Details", "tone": "neutral"}
            ],
            "metrics": [],
            "sources": [{"title": "Source A", "reference": "document-a"}],
        },
        BUILTIN_SCHEMAS[ANALYSIS_SCHEMA],
    )
    validate_payload_against_schema(
        {
            "title": "Daily brief",
            "summary": "Summary",
            "sections": [
                {"title": "Analysis", "body": "Details", "bullets": []}
            ],
            "sources": [{"title": "Source A", "reference": "document-a"}],
        },
        BUILTIN_SCHEMAS[VISUAL_BRIEF_SCHEMA],
    )


def test_intelligence_brief_plan_has_explicit_a2a_dependencies():
    plan = intelligence_brief_task_plan(
        request_item_id="request-1",
        collector_agent_id="collector-1",
        analyst_agent_id="analyst-1",
        brief_editor_agent_id="editor-1",
    )
    by_key = {item["task_key"]: item for item in plan}

    assert len(plan) == 7
    assert by_key["collect_sources"]["assigned_agent_id"] == "collector-1"
    assert "read-only integrations" in by_key["collect_sources"]["instruction"]
    assert by_key["analyze_sources"]["depends_on_task_keys"] == [
        "validate_sources"
    ]
    assert by_key["prepare_visual_brief"]["assigned_agent_id"] == "editor-1"
    assert by_key["render_visual_brief"]["depends_on_task_keys"] == [
        "validate_visual_brief"
    ]
