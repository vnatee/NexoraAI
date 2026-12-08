from __future__ import annotations

import pytest

from core import visual_brief_service
from core.run_workspace import RunWorkspaceError
from core.visual_brief import normalize_visual_brief, render_visual_brief_html


def _payload() -> dict:
    return {
        "title": "Daily intelligence brief",
        "subtitle": "Validated information for review",
        "as_of": "2026-12-08 12:00 Asia/Bangkok",
        "locale": "en",
        "summary": "Market activity remained mixed.",
        "metrics": [
            {
                "label": "Coverage",
                "value": "12 sources",
                "detail": "All sources validated",
                "trend": "info",
            }
        ],
        "highlights": [
            {
                "title": "Key movement",
                "body": "Demand improved in the monitored segment.",
                "tone": "positive",
            }
        ],
        "sections": [
            {
                "title": "Analysis",
                "body": "The result combines the validated inputs.",
                "bullets": ["Review the supporting evidence before publishing."],
            }
        ],
        "sources": [
            {
                "title": "Internal source",
                "reference": "document-17, page 4",
                "observed_at": "2026-12-08T04:30:00Z",
            }
        ],
        "disclaimer": "Human review is required.",
    }


def test_visual_brief_renderer_is_deterministic_and_escapes_content():
    payload = _payload()
    payload["title"] = "Daily <script>alert(1)</script>"
    first = render_visual_brief_html(payload)
    second = render_visual_brief_html(payload)

    assert first == second
    document = first.decode("utf-8")
    assert "<script>alert(1)</script>" not in document
    assert "Daily &lt;script&gt;alert(1)&lt;/script&gt;" in document
    assert "default-src 'none'" in document
    assert "Generated from validated Run Workspace data" in document


def test_visual_brief_rejects_unbounded_or_invalid_values():
    payload = _payload()
    payload["metrics"] = [
        {"label": f"Metric {index}", "value": "1"} for index in range(9)
    ]
    with pytest.raises(RunWorkspaceError, match="at most 8"):
        normalize_visual_brief(payload)

    payload = _payload()
    payload["sections"][0]["body"] = ""
    payload["sections"][0]["bullets"] = []
    with pytest.raises(RunWorkspaceError, match="body text"):
        normalize_visual_brief(payload)


@pytest.mark.asyncio
async def test_visual_brief_service_requires_validated_data(monkeypatch):
    monkeypatch.setattr(
        visual_brief_service,
        "get_run_data_item",
        lambda *args, **kwargs: {
            "_id": "item-1",
            "status": "staged",
            "payload": _payload(),
            "classification": "internal",
        },
    )
    with pytest.raises(RunWorkspaceError, match="validated structured data"):
        await visual_brief_service.create_visual_brief_artifact(
            object(),
            run_id="run-1",
            team_id="team-1",
            actor_id="user-1",
            data_item_id="item-1",
        )


@pytest.mark.asyncio
async def test_visual_brief_service_reuses_renderer_version_for_same_lineage(
    monkeypatch,
):
    item = {
        "_id": "item-1",
        "status": "validated",
        "payload": _payload(),
        "classification": "confidential",
    }
    existing = {"_id": "artifact-1", "artifact_type": "visual_brief_html_v1"}
    monkeypatch.setattr(
        visual_brief_service, "get_run_data_item", lambda *args, **kwargs: item
    )
    monkeypatch.setattr(
        visual_brief_service,
        "find_run_artifact_by_type_and_lineage",
        lambda *args, **kwargs: existing,
    )

    artifact, created = await visual_brief_service.create_visual_brief_artifact(
        object(),
        run_id="run-1",
        team_id="team-1",
        actor_id="user-1",
        data_item_id="item-1",
    )
    assert artifact is existing
    assert created is False


@pytest.mark.asyncio
async def test_visual_brief_service_stores_safe_html_with_lineage(monkeypatch):
    item = {
        "_id": "item-1",
        "status": "validated",
        "payload": _payload(),
        "classification": "confidential",
    }
    captured = {}

    async def fake_store(_store, **kwargs):
        captured.update(kwargs)
        return {"_id": "artifact-2", "artifact_type": kwargs["artifact_type"]}

    monkeypatch.setattr(
        visual_brief_service, "get_run_data_item", lambda *args, **kwargs: item
    )
    monkeypatch.setattr(
        visual_brief_service,
        "find_run_artifact_by_type_and_lineage",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(visual_brief_service, "store_run_artifact", fake_store)

    artifact, created = await visual_brief_service.create_visual_brief_artifact(
        object(),
        run_id="run-1",
        team_id="team-1",
        actor_id="user-1",
        data_item_id="item-1",
    )
    assert artifact["_id"] == "artifact-2"
    assert created is True
    assert captured["lineage_item_ids"] == ["item-1"]
    assert captured["classification"] == "confidential"
    assert captured["content_type"] == "text/html; charset=utf-8"
    assert b"<script" not in captured["content"]
