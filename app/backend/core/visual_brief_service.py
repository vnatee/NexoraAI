from __future__ import annotations

from typing import Any

from core.run_artifact_service import store_run_artifact
from core.run_artifact_store import RunArtifactStore
from core.run_workspace import RunWorkspaceError
from core.visual_brief import VISUAL_BRIEF_RENDERER_VERSION, render_visual_brief_html
from mongo_table_connecters.run_workspace import (
    find_run_artifact_by_type_and_lineage,
    get_run_data_item,
)


def visual_brief_artifact_type() -> str:
    return f"visual_brief_html_v{VISUAL_BRIEF_RENDERER_VERSION}"


async def create_visual_brief_artifact(
    store: RunArtifactStore,
    *,
    run_id: str,
    team_id: str,
    actor_id: str = "",
    agent_id: str = "",
    data_item_id: str,
) -> tuple[dict[str, Any], bool]:
    item = get_run_data_item(
        data_item_id,
        run_id=run_id,
        team_id=team_id,
        actor_id=actor_id,
        agent_id=agent_id,
    )
    if item.get("status") != "validated":
        raise RunWorkspaceError(
            "Visual Brief can be rendered only from validated structured data",
            status_code=409,
        )
    artifact_type = visual_brief_artifact_type()
    existing = find_run_artifact_by_type_and_lineage(
        run_id,
        team_id=team_id,
        actor_id=actor_id,
        agent_id=agent_id,
        artifact_type=artifact_type,
        lineage_item_ids=[str(item["_id"])],
    )
    if existing is not None:
        return existing, False
    content = render_visual_brief_html(item.get("payload"))
    artifact = await store_run_artifact(
        store,
        run_id=run_id,
        team_id=team_id,
        actor_id=actor_id,
        agent_id=agent_id,
        artifact_type=artifact_type,
        direction="output",
        filename=f"visual-brief-{str(run_id)[:12]}.html",
        content_type="text/html; charset=utf-8",
        content=content,
        lineage_item_ids=[str(item["_id"])],
        classification=str(item.get("classification") or "internal"),
    )
    return artifact, True
