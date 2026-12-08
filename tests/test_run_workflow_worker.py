from __future__ import annotations

import json
from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from core import run_workflow_handlers
from core.run_workflow_handlers import RunWorkflowTaskHandlers
from core.run_workflow_templates import (
    BUILTIN_SCHEMAS,
    intelligence_brief_task_plan,
)
from core.run_workflow_worker import (
    DurableRunWorkflowWorker,
    WorkflowTaskResult,
    start_run_workflow,
)
from core.run_workspace import RunWorkspaceError, validate_payload_against_schema
from mongo_table_connecters import run_workflow_tasks, run_workspace

NOW = datetime(2026, 12, 8, 7, 0, tzinfo=timezone.utc)


class _Result:
    def __init__(self, modified_count=0, deleted_count=0):
        self.modified_count = modified_count
        self.deleted_count = deleted_count


class _Cursor(list):
    def sort(self, key, direction):
        reverse = direction < 0
        super().sort(key=lambda item: item.get(key), reverse=reverse)
        return self

    def limit(self, value):
        return _Cursor(self[:value])


class _Collection:
    def __init__(self):
        self.documents = {}
        self.indexes = []

    def create_index(self, *args, **kwargs):
        self.indexes.append((args, kwargs))

    @classmethod
    def _matches(cls, document, query):
        for key, expected in query.items():
            if key == "$or":
                if not any(cls._matches(document, branch) for branch in expected):
                    return False
                continue
            if key == "$expr":
                left, right = expected["$lt"]
                left_value = document.get(left.removeprefix("$"))
                right_value = document.get(right.removeprefix("$"))
                if not left_value < right_value:
                    return False
                continue
            actual = document.get(key)
            if isinstance(expected, dict):
                for operator, value in expected.items():
                    if operator == "$in" and actual not in value:
                        return False
                    if operator == "$lte" and not actual <= value:
                        return False
                    if operator == "$lt" and not actual < value:
                        return False
            elif actual != expected:
                return False
        return True

    def insert_one(self, document):
        self.documents[document["_id"]] = deepcopy(document)
        return _Result()

    def find_one(self, query):
        for document in self.documents.values():
            if self._matches(document, query):
                return deepcopy(document)
        return None

    def find(self, query):
        return _Cursor(
            deepcopy(document)
            for document in self.documents.values()
            if self._matches(document, query)
        )

    def find_one_and_update(self, query, update, *, return_document=None):
        for document in self.documents.values():
            if not self._matches(document, query):
                continue
            document.update(deepcopy(update.get("$set") or {}))
            for key, value in (update.get("$inc") or {}).items():
                document[key] = document.get(key, 0) + value
            return deepcopy(document)
        return None

    def update_one(self, query, update):
        updated = self.find_one_and_update(query, update)
        return _Result(modified_count=1 if updated else 0)

    def update_many(self, query, update):
        count = 0
        for document in self.documents.values():
            if self._matches(document, query):
                document.update(deepcopy(update.get("$set") or {}))
                count += 1
        return _Result(modified_count=count)

    def delete_many(self, query):
        deleted_ids = [
            identifier
            for identifier, document in self.documents.items()
            if self._matches(document, query)
        ]
        for identifier in deleted_ids:
            del self.documents[identifier]
        return _Result(deleted_count=len(deleted_ids))


@pytest.fixture
def workflow(monkeypatch):
    runs = _Collection()
    tasks = _Collection()
    monkeypatch.setattr(run_workspace, "runs", runs)
    monkeypatch.setattr(run_workflow_tasks, "collection", tasks)
    return runs, tasks


def _create_run():
    return run_workspace.create_workspace_run(
        team_id="team-1",
        owner_id="owner-1",
        workflow_type_name="daily_intelligence_brief",
        as_of=NOW,
        authorized_agent_ids=["agent-1"],
        at=NOW,
    )[0]


def _plan():
    return [
        {
            "task_key": "collect_sources",
            "task_type": "collect_data",
            "phase": "collecting",
        },
        {
            "task_key": "validate_sources",
            "task_type": "validate_data",
            "phase": "validating",
            "depends_on_task_keys": ["collect_sources"],
            "expected_schema_id": "common.observation",
            "expected_schema_version": 1,
        },
        {
            "task_key": "analyze_sources",
            "task_type": "analyze_data",
            "phase": "processing",
            "depends_on_task_keys": ["validate_sources"],
            "assigned_agent_id": "agent-1",
        },
    ]


def test_task_plan_rejects_cycles_missing_dependencies_and_later_phase(workflow):
    run = _create_run()
    with pytest.raises(RunWorkspaceError, match="cycle"):
        run_workflow_tasks.create_run_workflow_tasks(
            run["_id"],
            team_id="team-1",
            actor_id="owner-1",
            task_definitions=[
                {
                    "task_key": "task_one",
                    "task_type": "collect_data",
                    "phase": "collecting",
                    "depends_on_task_keys": ["task_two"],
                },
                {
                    "task_key": "task_two",
                    "task_type": "collect_data",
                    "phase": "collecting",
                    "depends_on_task_keys": ["task_one"],
                },
            ],
        )
    with pytest.raises(RunWorkspaceError, match="later phase"):
        run_workflow_tasks.create_run_workflow_tasks(
            run["_id"],
            team_id="team-1",
            actor_id="owner-1",
            task_definitions=[
                {
                    "task_key": "analyze_first",
                    "task_type": "analyze_data",
                    "phase": "processing",
                },
                {
                    "task_key": "collect_later",
                    "task_type": "collect_data",
                    "phase": "collecting",
                    "depends_on_task_keys": ["analyze_first"],
                },
            ],
        )


@pytest.mark.asyncio
async def test_durable_worker_advances_phases_and_preserves_safe_outputs(workflow):
    runs, tasks = workflow
    run = _create_run()
    created = await start_run_workflow(
        run["_id"],
        team_id="team-1",
        actor_id="owner-1",
        task_definitions=_plan(),
        at=NOW,
    )
    by_key = {item["task_key"]: item for item in created}
    assert runs.documents[run["_id"]]["status"] == "collecting"
    assert tasks.documents[by_key["collect_sources"]["_id"]]["status"] == "queued"
    assert tasks.documents[by_key["validate_sources"]["_id"]]["status"] == "blocked"

    async def handle(task):
        return WorkflowTaskResult(
            output_item_ids=[f"item-{task['task_key']}"],
            output_artifact_ids=[],
        )

    worker = DurableRunWorkflowWorker(
        worker_id="worker-1",
        handlers={
            "collect_data": handle,
            "validate_data": handle,
            "analyze_data": handle,
        },
        heartbeat_seconds=60,
    )
    for task_key in ("collect_sources", "validate_sources", "analyze_sources"):
        completed = await worker.execute(by_key[task_key]["_id"])
        assert completed["status"] == "succeeded"
        assert completed["error"] is None

    assert runs.documents[run["_id"]]["status"] == "awaiting_review"
    assert all(item["attempt"] == 1 for item in tasks.documents.values())
    assert all(item["status"] == "succeeded" for item in tasks.documents.values())
    assert runs.documents[run["_id"]]["last_transition"]["actor_id"].startswith(
        "system:"
    )


@pytest.mark.asyncio
async def test_intelligence_brief_plan_runs_end_to_end_with_validated_handoffs(
    workflow, monkeypatch
):
    runs, _tasks = workflow
    run = _create_run()
    items: dict[str, dict] = {
        "request-1": {
            "_id": "request-1",
            "run_id": run["_id"],
            "team_id": "team-1",
            "item_type": "workflow_request",
            "status": "validated",
            "schema_id": "insightsphere.workflow_request",
            "schema_version": 1,
            "payload": {"objective": "Prepare a grounded daily brief"},
        }
    }
    artifacts: dict[str, dict] = {}

    monkeypatch.setattr(
        run_workflow_handlers,
        "list_run_workflow_tasks_internal",
        run_workflow_tasks.list_run_workflow_tasks_internal,
    )

    def get_item(item_id, **_kwargs):
        return deepcopy(items[item_id])

    def get_item_by_task(task_id, **_kwargs):
        return next(
            (
                deepcopy(item)
                for item in items.values()
                if (item.get("source") or {}).get("workflow_task_id") == task_id
            ),
            None,
        )

    def add_item(_run_id, **kwargs):
        item_id = f"item-{len(items)}"
        item = {
            "_id": item_id,
            "run_id": run["_id"],
            "team_id": "team-1",
            "item_type": kwargs["item_type"],
            "status": "staged",
            "schema_id": kwargs["schema_id_value"],
            "schema_version": kwargs["schema_version_value"],
            "payload": deepcopy(kwargs["payload"]),
            "source": deepcopy(kwargs["source"]),
            "lineage_item_ids": list(kwargs["lineage_item_ids"]),
        }
        items[item_id] = item
        return deepcopy(item)

    def validate_item(item_id, **_kwargs):
        definition = BUILTIN_SCHEMAS[items[item_id]["schema_id"]]
        validate_payload_against_schema(items[item_id]["payload"], definition)
        items[item_id]["status"] = "validated"
        return deepcopy(items[item_id])

    monkeypatch.setattr(run_workflow_handlers, "get_run_data_item", get_item)
    monkeypatch.setattr(
        run_workflow_handlers,
        "get_run_data_item_by_workflow_task",
        get_item_by_task,
    )
    monkeypatch.setattr(run_workflow_handlers, "add_run_data_item", add_item)
    monkeypatch.setattr(run_workflow_handlers, "validate_run_data_item", validate_item)
    monkeypatch.setattr(
        run_workflow_handlers,
        "get_active_run_data_schema",
        lambda *, schema_id_value, **_kwargs: {
            "definition": BUILTIN_SCHEMAS[schema_id_value]
        },
    )

    async def render(_store, **kwargs):
        artifact = {
            "_id": "artifact-1",
            "data_item_id": kwargs["data_item_id"],
        }
        artifacts[artifact["_id"]] = artifact
        return artifact, True

    monkeypatch.setattr(run_workflow_handlers, "create_visual_brief_artifact", render)

    outputs = {
        "collect_sources": {
            "sources": [
                {
                    "title": "Source A",
                    "reference": "document-a, page 1",
                    "content": "Verified source content",
                }
            ]
        },
        "analyze_sources": {
            "summary": "Grounded summary",
            "findings": [
                {"title": "Finding", "body": "Evidence-based detail", "tone": "neutral"}
            ],
            "sources": [{"title": "Source A", "reference": "document-a, page 1"}],
        },
        "prepare_visual_brief": {
            "title": "Daily brief",
            "summary": "Grounded summary",
            "sections": [{"title": "Analysis", "body": "Evidence-based detail"}],
            "sources": [{"title": "Source A", "reference": "document-a, page 1"}],
        },
    }

    async def agent_runner(task, _prompt, _input_items, _schema):
        return json.dumps(outputs[task["task_key"]])

    handlers = RunWorkflowTaskHandlers(
        agent_runner=agent_runner,
        artifact_store=object(),
    )
    definitions = intelligence_brief_task_plan(
        request_item_id="request-1",
        collector_agent_id="agent-1",
        analyst_agent_id="agent-2",
        brief_editor_agent_id="agent-3",
    )
    runs.documents[run["_id"]]["authorized_agent_ids"] = [
        "agent-1",
        "agent-2",
        "agent-3",
    ]
    created = await start_run_workflow(
        run["_id"],
        team_id="team-1",
        actor_id="owner-1",
        task_definitions=definitions,
        at=NOW,
    )
    worker = DurableRunWorkflowWorker(
        worker_id="worker-1",
        handlers=handlers.mapping(),
    )

    for task in created:
        completed = await worker.execute(task["_id"])
        assert completed["status"] == "succeeded"

    assert runs.documents[run["_id"]]["status"] == "awaiting_review"
    assert len(items) == 4
    assert all(item["status"] == "validated" for item in items.values())
    assert artifacts["artifact-1"]["data_item_id"] in items


@pytest.mark.asyncio
async def test_failed_task_is_safe_and_can_retry(workflow):
    _runs, tasks = workflow
    run = _create_run()
    created = await start_run_workflow(
        run["_id"],
        team_id="team-1",
        actor_id="owner-1",
        task_definitions=[_plan()[0]],
        at=NOW,
    )
    task_id = created[0]["_id"]

    async def fail(_task):
        raise RuntimeError("provider response with sensitive details")

    worker = DurableRunWorkflowWorker(
        worker_id="worker-1",
        handlers={"collect_data": fail},
    )
    failed = await worker.execute(task_id)
    assert failed["status"] == "failed"
    assert failed["error"] == {
        "code": "RuntimeError",
        "message": "Workflow task failed",
    }
    assert "sensitive" not in str(failed)

    retried = run_workflow_tasks.retry_run_workflow_task(
        task_id,
        run_id=run["_id"],
        team_id="team-1",
        actor_id="owner-1",
        at=NOW + timedelta(minutes=1),
    )
    assert retried["status"] == "queued"
    assert tasks.documents[task_id]["attempt"] == 1


@pytest.mark.asyncio
async def test_failed_task_is_automatically_claimed_again_until_it_succeeds(workflow):
    runs, _tasks = workflow
    run = _create_run()
    created = await start_run_workflow(
        run["_id"],
        team_id="team-1",
        actor_id="owner-1",
        task_definitions=[_plan()[0]],
        at=NOW,
    )
    calls = 0

    async def flaky(_task):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("transient provider failure")
        return WorkflowTaskResult(output_item_ids=["item-1"])

    worker = DurableRunWorkflowWorker(
        worker_id="worker-1",
        handlers={"collect_data": flaky},
    )

    first = await worker.execute(created[0]["_id"])
    second = await worker.execute(created[0]["_id"])

    assert first["status"] == "failed"
    assert second["status"] == "succeeded"
    assert second["attempt"] == 2
    assert calls == 2
    assert runs.documents[run["_id"]]["status"] == "awaiting_review"


@pytest.mark.asyncio
async def test_exhausted_task_marks_run_failed(workflow):
    runs, _tasks = workflow
    run = _create_run()
    definition = dict(_plan()[0])
    definition["max_attempts"] = 1
    created = await start_run_workflow(
        run["_id"],
        team_id="team-1",
        actor_id="owner-1",
        task_definitions=[definition],
        at=NOW,
    )

    async def fail(_task):
        raise RuntimeError("provider details must stay private")

    worker = DurableRunWorkflowWorker(
        worker_id="worker-1",
        handlers={"collect_data": fail},
    )
    failed = await worker.execute(created[0]["_id"])

    assert failed["status"] == "failed"
    assert runs.documents[run["_id"]]["status"] == "failed"
    assert runs.documents[run["_id"]]["last_transition"]["reason_code"] == (
        "workflow_task_attempts_exhausted"
    )


def test_workflow_indexes_cover_uniqueness_recovery_timeline_and_ttl(workflow):
    _runs, tasks = workflow
    run_workflow_tasks.ensure_run_workflow_task_indexes()
    assert len(tasks.indexes) == 4
    assert any(
        kwargs.get("name") == "run_workflow_task_key"
        and kwargs.get("unique") is True
        for _args, kwargs in tasks.indexes
    )
    assert any(
        kwargs.get("expireAfterSeconds") == 0
        for _args, kwargs in tasks.indexes
    )
