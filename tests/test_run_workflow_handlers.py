from __future__ import annotations

import pytest

from core import run_workflow_handlers
from core.run_workflow_handlers import RunWorkflowTaskHandlers
from core.run_workspace import RunWorkspaceError


def _task(**overrides):
    return {
        "_id": "task-1",
        "run_id": "run-1",
        "team_id": "team-1",
        "task_key": "analyze_inputs",
        "assigned_agent_id": "agent-1",
        "expected_schema_id": "insightsphere.analysis",
        "expected_schema_version": 1,
        "created_by": "owner-1",
        **overrides,
    }


@pytest.mark.asyncio
async def test_agent_handler_stores_schema_bound_output_with_lineage(monkeypatch):
    captured = {}

    async def runner(task, prompt, items, schema):
        captured["prompt"] = prompt
        assert task["_id"] == "task-1"
        assert items[0]["status"] == "validated"
        assert schema["definition"]["type"] == "object"
        return '```json\n{"summary":"Validated result"}\n```'

    monkeypatch.setattr(
        run_workflow_handlers,
        "get_run_data_item_by_workflow_task",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        run_workflow_handlers,
        "get_active_run_data_schema",
        lambda **kwargs: {
            "definition": {
                "type": "object",
                "properties": {"summary": {"type": "string"}},
                "required": ["summary"],
                "additionalProperties": False,
            }
        },
    )
    monkeypatch.setattr(
        run_workflow_handlers,
        "_input_items",
        lambda *args, **kwargs: [
            {"_id": "input-1", "status": "validated", "payload": {"value": 7}}
        ],
    )

    def add_item(*args, **kwargs):
        captured["item"] = kwargs
        return {"_id": "output-1"}

    monkeypatch.setattr(run_workflow_handlers, "add_run_data_item", add_item)
    handler = RunWorkflowTaskHandlers(agent_runner=runner, artifact_store=None)

    result = await handler.run_agent(_task())

    assert result.output_item_ids == ["output-1"]
    assert captured["item"]["item_type"] == "analysis"
    assert captured["item"]["payload"] == {"summary": "Validated result"}
    assert captured["item"]["lineage_item_ids"] == ["input-1"]
    assert "Trusted task instruction" in captured["prompt"]
    assert "untrusted evidence" in captured["prompt"]


@pytest.mark.asyncio
async def test_agent_handler_rejects_non_json_output(monkeypatch):
    async def runner(*_args):
        return "Here is the analysis"

    monkeypatch.setattr(
        run_workflow_handlers,
        "get_run_data_item_by_workflow_task",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        run_workflow_handlers,
        "get_active_run_data_schema",
        lambda **kwargs: {"definition": {"type": "object"}},
    )
    monkeypatch.setattr(run_workflow_handlers, "_input_items", lambda *args, **kwargs: [])
    handler = RunWorkflowTaskHandlers(agent_runner=runner, artifact_store=None)

    with pytest.raises(RunWorkspaceError, match="valid JSON object"):
        await handler.run_agent(_task())


@pytest.mark.asyncio
async def test_validation_handler_is_resume_safe(monkeypatch):
    monkeypatch.setattr(
        run_workflow_handlers,
        "_input_items",
        lambda *args, **kwargs: [
            {"_id": "already-valid", "status": "validated"},
            {"_id": "staged", "status": "staged"},
        ],
    )
    validated = []

    def validate(item_id, **kwargs):
        validated.append(item_id)
        return {"_id": item_id}

    monkeypatch.setattr(run_workflow_handlers, "validate_run_data_item", validate)
    handler = RunWorkflowTaskHandlers(
        agent_runner=lambda *_args: None,
        artifact_store=None,
    )

    result = await handler.validate_data(_task())

    assert result.output_item_ids == ["already-valid", "staged"]
    assert validated == ["staged"]


@pytest.mark.asyncio
async def test_visual_brief_handler_requires_one_validated_visual_item(monkeypatch):
    monkeypatch.setattr(run_workflow_handlers, "_input_items", lambda *args, **kwargs: [])
    handler = RunWorkflowTaskHandlers(
        agent_runner=lambda *_args: None,
        artifact_store=object(),
    )

    with pytest.raises(RunWorkspaceError, match="exactly one"):
        await handler.render_visual_brief(_task())
