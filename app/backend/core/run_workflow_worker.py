from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from core.run_workspace import RunWorkspaceError
from mongo_table_connecters.run_workflow_tasks import (
    TASK_PHASES,
    claim_run_workflow_task,
    complete_run_workflow_task,
    create_run_workflow_tasks,
    delete_planned_run_workflow_tasks,
    heartbeat_run_workflow_task,
    list_recoverable_run_workflow_tasks,
    list_run_workflow_tasks_internal,
    queue_ready_run_workflow_tasks,
    release_run_workflow_task,
)
from mongo_table_connecters.run_workspace import (
    get_workspace_run,
    get_workspace_run_internal,
    transition_workspace_run_internal,
)


@dataclass(frozen=True)
class WorkflowTaskResult:
    output_item_ids: list[str] = field(default_factory=list)
    output_artifact_ids: list[str] = field(default_factory=list)


WorkflowTaskHandler = Callable[[dict[str, Any]], Awaitable[WorkflowTaskResult]]


async def start_run_workflow(
    run_id: str,
    *,
    team_id: str,
    actor_id: str,
    task_definitions: list[dict[str, Any]],
    system_actor: str = "run-workflow-worker",
    at: datetime | None = None,
) -> list[dict[str, Any]]:
    run = get_workspace_run(run_id, team_id=team_id, actor_id=actor_id)
    tasks = create_run_workflow_tasks(
        run["_id"],
        team_id=run["team_id"],
        actor_id=actor_id,
        task_definitions=task_definitions,
        at=at,
    )
    try:
        if run.get("status") == "created":
            transition_workspace_run_internal(
                run["_id"],
                team_id=run["team_id"],
                target_status="collecting",
                system_actor=system_actor,
                reason_code="workflow_started",
                at=at,
            )
        await reconcile_run_workflow(
            run["_id"],
            team_id=run["team_id"],
            system_actor=system_actor,
            at=at,
        )
    except Exception:
        delete_planned_run_workflow_tasks(run["_id"], team_id=run["team_id"])
        raise
    return tasks


async def reconcile_run_workflow(
    run_id: str,
    *,
    team_id: str,
    system_actor: str = "run-workflow-worker",
    at: datetime | None = None,
) -> dict[str, Any]:
    run = get_workspace_run_internal(run_id, team_id=team_id)
    while run.get("status") in TASK_PHASES:
        phase = str(run["status"])
        queue_ready_run_workflow_tasks(
            run["_id"],
            team_id=run["team_id"],
            phase=phase,
            at=at,
        )
        tasks = list_run_workflow_tasks_internal(
            run["_id"],
            team_id=run["team_id"],
        )
        phase_tasks = [task for task in tasks if task.get("phase") == phase]
        if any(task.get("status") != "succeeded" for task in phase_tasks):
            return run
        phase_index = TASK_PHASES.index(phase)
        target_status = (
            TASK_PHASES[phase_index + 1]
            if phase_index + 1 < len(TASK_PHASES)
            else "awaiting_review"
        )
        run = transition_workspace_run_internal(
            run["_id"],
            team_id=run["team_id"],
            target_status=target_status,
            system_actor=system_actor,
            reason_code="workflow_phase_completed",
            at=at,
        )
    return run


class DurableRunWorkflowWorker:
    def __init__(
        self,
        *,
        worker_id: str,
        handlers: Mapping[str, WorkflowTaskHandler],
        heartbeat_seconds: float = 60,
    ) -> None:
        if heartbeat_seconds < 1:
            raise ValueError("heartbeat_seconds must be at least 1")
        self.worker_id = str(worker_id)
        self.handlers = dict(handlers)
        self.heartbeat_seconds = heartbeat_seconds

    async def _heartbeat(self, task_id: str) -> None:
        while True:
            await asyncio.sleep(self.heartbeat_seconds)
            active = await asyncio.to_thread(
                heartbeat_run_workflow_task,
                task_id,
                self.worker_id,
            )
            if not active:
                return

    async def execute(self, task_id: str) -> dict[str, Any] | None:
        task = await asyncio.to_thread(
            claim_run_workflow_task,
            task_id,
            self.worker_id,
        )
        if task is None:
            return None
        heartbeat = asyncio.create_task(self._heartbeat(str(task["_id"])))
        try:
            handler = self.handlers.get(str(task.get("task_type") or ""))
            if handler is None:
                raise RunWorkspaceError(
                    "Workflow task type has no registered handler",
                    status_code=409,
                )
            result = await handler(task)
            if not isinstance(result, WorkflowTaskResult):
                raise TypeError("Workflow task handler returned an invalid result")
            completed = await asyncio.to_thread(
                complete_run_workflow_task,
                str(task["_id"]),
                self.worker_id,
                output_item_ids=result.output_item_ids,
                output_artifact_ids=result.output_artifact_ids,
            )
            if completed is not None:
                await reconcile_run_workflow(
                    str(task["run_id"]),
                    team_id=str(task["team_id"]),
                    system_actor=self.worker_id,
                )
            return completed
        except asyncio.CancelledError:
            await asyncio.to_thread(
                release_run_workflow_task,
                str(task["_id"]),
                self.worker_id,
            )
            raise
        except Exception as error:
            failed = await asyncio.to_thread(
                complete_run_workflow_task,
                str(task["_id"]),
                self.worker_id,
                error=error,
            )
            if failed is not None and int(failed.get("attempt") or 0) >= int(
                failed.get("max_attempts") or 0
            ):
                run = await asyncio.to_thread(
                    get_workspace_run_internal,
                    str(task["run_id"]),
                    team_id=str(task["team_id"]),
                )
                if run.get("status") in TASK_PHASES:
                    await asyncio.to_thread(
                        transition_workspace_run_internal,
                        str(task["run_id"]),
                        team_id=str(task["team_id"]),
                        target_status="failed",
                        system_actor=self.worker_id,
                        reason_code="workflow_task_attempts_exhausted",
                    )
            return failed
        finally:
            heartbeat.cancel()
            try:
                await heartbeat
            except asyncio.CancelledError:
                pass

    async def run_forever(
        self,
        *,
        poll_seconds: float = 2,
        batch_size: int = 20,
    ) -> None:
        if poll_seconds < 0.25:
            raise ValueError("poll_seconds must be at least 0.25")
        if batch_size < 1 or batch_size > 100:
            raise ValueError("batch_size must be between 1 and 100")
        while True:
            try:
                tasks = await asyncio.to_thread(
                    list_recoverable_run_workflow_tasks,
                    limit=batch_size,
                )
                for task in tasks:
                    await self.execute(str(task["_id"]))
            except asyncio.CancelledError:
                raise
            except Exception:
                logging.exception("Run Workflow worker cycle failed")
            await asyncio.sleep(poll_seconds)
