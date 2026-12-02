from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

import app as backend_app


def stored_object(
    key: str,
    *,
    groups: str,
    status: str = "Pass",
    size: int = 100,
    modified: datetime | None = None,
):
    return SimpleNamespace(
        key=key,
        tags={"data_groups": groups, "status": status},
        size=size,
        last_modified=modified or datetime(2026, 12, 1, tzinfo=timezone.utc),
    )


class KnowledgeStore:
    def __init__(self, documents=None, websites=None):
        self.documents = list(documents or [])
        self.websites = list(websites or [])

    async def list(self, scope, *, prefix=""):
        objects = self.documents if scope == "team" else self.websites
        return [item for item in objects if item.key.startswith(prefix)]


@pytest.mark.asyncio
async def test_data_group_contents_include_documents_and_collapsed_websites(monkeypatch):
    store = KnowledgeStore(
        documents=[
            stored_object("team-1/reports/ready.pdf", groups="group-1/group-2"),
            stored_object(
                "team-1/reports/failed.pdf", groups="group-1", status="Failed"
            ),
            stored_object("team-1/other.pdf", groups="group-2"),
        ],
        websites=[
            stored_object(
                "team-1/site/page-1.txt", groups="group-1", status="indexed", size=20
            ),
            stored_object(
                "team-1/site/page-2.txt", groups="group-1", status="indexed", size=30
            ),
        ],
    )
    monkeypatch.setattr(backend_app, "_knowledge_store", lambda: store)
    monkeypatch.setattr(
        backend_app,
        "latest_indexed_times",
        lambda *_args, **_kwargs: {
            "team-1/reports/ready.pdf": "2026-12-01T02:00:00+00:00"
        },
    )
    monkeypatch.setattr(
        backend_app,
        "_web_source_from_key",
        lambda _key, _team_id: "https://docs.example.com/",
    )

    items = await backend_app._data_group_knowledge_contents("team-1", "group-1")

    assert [(item["source_type"], item["name"]) for item in items] == [
        ("document", "reports/failed.pdf"),
        ("document", "reports/ready.pdf"),
        ("website", "https://docs.example.com/"),
    ]
    assert items[0]["status"] == "failed"
    assert items[1]["status"] == "ready"
    assert items[2]["pages"] == 2
    assert items[2]["size"] == 50


@pytest.mark.asyncio
async def test_data_group_content_counts_count_web_source_once(monkeypatch):
    store = KnowledgeStore(
        documents=[stored_object("team-1/report.pdf", groups="group-1")],
        websites=[
            stored_object("team-1/site/page-1.txt", groups="group-1", status="indexed"),
            stored_object("team-1/site/page-2.txt", groups="group-1", status="indexed"),
        ],
    )
    monkeypatch.setattr(backend_app, "_knowledge_store", lambda: store)
    monkeypatch.setattr(
        backend_app,
        "_web_source_from_key",
        lambda _key, _team_id: "https://docs.example.com/",
    )

    assert await backend_app._data_group_content_counts("team-1") == {"group-1": 2}


@pytest.mark.asyncio
async def test_data_group_contents_route_enforces_team_membership(client, monkeypatch):
    monkeypatch.setattr(
        backend_app,
        "_require_team_access",
        lambda _claims, team_id, **_kwargs: (
            {"_id": "manager-1"},
            {"_id": team_id, "data_group_id": ["group-1"]},
        ),
    )
    monkeypatch.setattr(
        backend_app,
        "get_data_group_by_id",
        lambda group_id: {"_id": group_id, "name": "Policies"},
    )
    monkeypatch.setattr(
        backend_app,
        "_data_group_knowledge_contents",
        lambda *_args: _async_result([{"id": "document:policy.pdf"}]),
    )

    response = await client.get("/teams/team-1/data-groups/group-1/contents")
    payload = await response.get_json()

    assert response.status_code == 200
    assert payload == {"items": [{"id": "document:policy.pdf"}], "total": 1}


async def _async_result(value):
    return value


@pytest.mark.asyncio
async def test_create_data_group_persists_trimmed_description(client, monkeypatch):
    monkeypatch.setattr(
        backend_app,
        "_require_team_access",
        lambda *_args, **_kwargs: (
            {"_id": "manager-1"},
            {"_id": "team-1", "data_group_id": [], "user_id": ["manager-1"]},
        ),
    )
    captured = {}

    def insert(name, users, access_mode, description):
        captured.update(
            name=name,
            users=users,
            access_mode=access_mode,
            description=description,
        )
        return object(), "group-1"

    monkeypatch.setattr(backend_app, "insert_data_group", insert)
    monkeypatch.setattr(backend_app, "update_team", lambda **_kwargs: True)

    response = await client.post(
        "/create_data_group",
        json={
            "team_id": "team-1",
            "data_group_name": " Policies ",
            "description": " Approved policies only. ",
            "access_mode": "team",
            "users_id": [],
        },
    )

    assert response.status_code == 200
    assert captured == {
        "name": "Policies",
        "users": [],
        "access_mode": "team",
        "description": "Approved policies only.",
    }
