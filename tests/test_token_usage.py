from unittest.mock import MagicMock

from tokens_usage import save_tokens_usage


def _tokens():
    return {
        "tokens_prompt_sum": 10,
        "tokens_completion_sum": 5,
        "tokens_total_sum": 15,
        "files": ["report.pdf"],
    }


def test_agent_api_usage_summary_accepts_agentic_dictionary_context():
    result = save_tokens_usage.summarize_turn_for_ask(
        {
            "message": {"role": "assistant", "content": "Safe answer"},
            "context": {
                "thoughts": [
                    {
                        "title": "Agentic execution",
                        "description": {"iterations": 2, "tools": []},
                    }
                ]
            },
        }
    )

    assert result == {
        "tokens_prompt_sum": 0,
        "tokens_completion_sum": 0,
        "tokens_reasoning_sum": 0,
        "tokens_total_sum": 0,
        "model_calls": [],
        "files": [],
    }


def test_agent_api_usage_summary_reads_agentic_model_usage():
    result = save_tokens_usage.summarize_turn_for_ask(
        {
            "message": {"role": "assistant", "content": "Safe answer"},
            "context": {
                "thoughts": [{
                    "title": "Agentic execution",
                    "description": {"iterations": 2},
                    "props": {
                        "model": "private/model",
                        "token_usage": {
                            "prompt_tokens": 120,
                            "completion_tokens": 30,
                            "reasoning_tokens": 4,
                            "total_tokens": 150,
                        },
                    },
                }]
            },
        }
    )

    assert result["tokens_prompt_sum"] == 120
    assert result["tokens_completion_sum"] == 30
    assert result["tokens_reasoning_sum"] == 4
    assert result["tokens_total_sum"] == 150


def test_insert_user_usage_supports_request_without_team(monkeypatch):
    collection = MagicMock()
    monkeypatch.setattr(save_tokens_usage, "usage_collection", collection)
    monkeypatch.setattr(save_tokens_usage, "summarize_turn", lambda _response: _tokens())
    monkeypatch.setattr(
        save_tokens_usage,
        "get_user_by_ad_email",
        lambda _username: {"_id": "user-1"},
    )
    get_team = MagicMock()
    monkeypatch.setattr(save_tokens_usage, "get_team_by_id", get_team)

    save_tokens_usage.insert_user_usage(
        {"preferred_username": "user@example.com"}, "response"
    )

    stored = collection.update_one.call_args.args[1]["$setOnInsert"]
    assert stored["user"] == {"_id": "user-1", "name": "user@example.com"}
    assert stored["group"] is None
    get_team.assert_not_called()


def test_insert_user_usage_uses_validated_application_user_and_team(monkeypatch):
    collection = MagicMock()
    monkeypatch.setattr(save_tokens_usage, "usage_collection", collection)
    monkeypatch.setattr(save_tokens_usage, "summarize_turn", lambda _response: _tokens())
    monkeypatch.setattr(
        save_tokens_usage,
        "get_user_by_ad_email",
        lambda _username: {"_id": "legacy-user"},
    )
    monkeypatch.setattr(
        save_tokens_usage,
        "get_team_by_id",
        lambda team_id: {"_id": team_id, "name": "DIG"},
    )

    save_tokens_usage.insert_user_usage(
        {
            "preferred_username": "user@example.com",
            "application_user_id": "user-1",
            "team_id": "team-1",
        },
        "response",
    )

    stored = collection.update_one.call_args.args[1]["$setOnInsert"]
    assert stored["user"] == {"_id": "user-1", "name": "user@example.com"}
    assert stored["group"] == {"_id": "team-1", "name": "DIG"}


def test_insert_user_usage_persists_safe_analytics_dimensions(monkeypatch):
    collection = MagicMock()
    monkeypatch.setattr(save_tokens_usage, "usage_collection", collection)
    monkeypatch.setattr(save_tokens_usage, "summarize_turn", lambda _response: {
        **_tokens(),
        "tokens_reasoning_sum": 2,
        "model_calls": [{
            "title": "Generate answer",
            "model": "gpt-4.1-mini",
            "prompt_tokens": 10,
            "completion_tokens": 5,
            "reasoning_tokens": 2,
            "total_tokens": 17,
        }],
    })
    monkeypatch.setattr(save_tokens_usage, "get_user_by_ad_email", lambda _username: {"_id": "user-1"})

    save_tokens_usage.insert_user_usage(
        {"preferred_username": "user@example.com"},
        "raw response that must not be stored",
        metadata={
            "agent_id": "agent-1",
            "agent_name": "Analyst",
            "provider": "openai",
            "model": "gpt-4.1-mini",
            "agent_mode": "agentic",
            "route_type": "external_gateway",
            "workspace_run_id": "run-1",
            "workflow_task_id": "task-1",
            "workflow_type": "intelligence_brief",
        },
    )

    stored = collection.update_one.call_args.args[1]["$setOnInsert"]
    assert stored["schema_version"] == 4
    assert stored["metadata"]["agent_id"] == "agent-1"
    assert stored["metadata"]["provider"] == "openai"
    assert stored["metadata"]["agent_mode"] == "agentic"
    assert stored["metadata"]["route_type"] == "external_gateway"
    assert stored["metadata"]["workspace_run_id"] == "run-1"
    assert stored["metadata"]["workflow_task_id"] == "task-1"
    assert stored["metadata"]["workflow_type"] == "intelligence_brief"
    assert stored["model_calls"][0]["route_type"] == "external_gateway"
    assert stored["model_calls"][0]["total_tokens"] == 17
    assert stored["model_calls"][0]["call_id"]
    assert stored["model_calls"][0]["cost_snapshot"]["status"] == "unpriced"
    assert stored["metering"]["model_call_count"] == 1
    assert "raw response" not in str(stored)


def test_usage_indexes_include_workspace_run_lookup(monkeypatch):
    collection = MagicMock()
    monkeypatch.setattr(save_tokens_usage, "usage_collection", collection)

    save_tokens_usage.ensure_usage_event_indexes()

    assert any(
        call.args[0] == [("metadata.workspace_run_id", 1), ("create_at", -1)]
        and call.kwargs.get("name") == "usage_workspace_run_period"
        for call in collection.create_index.call_args_list
    )


def test_missing_provider_total_does_not_add_reasoning_twice():
    calls, totals = save_tokens_usage.extract_token_usage({
        "context": {"thoughts": [{"title": "Answer", "props": {"token_usage": {
            "prompt_tokens": 100,
            "completion_tokens": 30,
            "reasoning_tokens": 10,
        }}}]},
    })

    assert calls[0]["total_tokens"] == 130
    assert totals["total_tokens_sum"] == 130


def test_insert_user_usage_is_idempotent_by_usage_event_id(monkeypatch):
    collection = MagicMock()
    collection.update_one.return_value.upserted_id = "request-1"
    monkeypatch.setattr(save_tokens_usage, "usage_collection", collection)
    monkeypatch.setattr(save_tokens_usage, "summarize_turn", lambda _response: _tokens())
    monkeypatch.setattr(save_tokens_usage, "get_user_by_ad_email", lambda _username: {"_id": "user-1"})

    result = save_tokens_usage.insert_user_usage(
        {"preferred_username": "user@example.com"},
        "response",
        metadata={"usage_event_id": "request-1"},
    )

    assert collection.update_one.call_args.args[0] == {"_id": "request-1"}
    assert collection.update_one.call_args.kwargs["upsert"] is True
    assert result == {"usage_event_id": "request-1", "tokens_total": 15, "inserted": True}


def test_insert_user_usage_accepts_reduced_mongo_update_acknowledgement(monkeypatch):
    collection = MagicMock()
    collection.update_one.return_value = None
    monkeypatch.setattr(save_tokens_usage, "usage_collection", collection)
    monkeypatch.setattr(save_tokens_usage, "summarize_turn", lambda _response: _tokens())
    monkeypatch.setattr(
        save_tokens_usage,
        "get_user_by_ad_email",
        lambda _username: {"_id": "user-1"},
    )

    result = save_tokens_usage.insert_user_usage(
        {"preferred_username": "user@example.com"},
        "response",
        metadata={"usage_event_id": "request-1"},
    )

    collection.update_one.assert_called_once()
    assert result == {
        "usage_event_id": "request-1",
        "tokens_total": 15,
        "inserted": False,
    }
