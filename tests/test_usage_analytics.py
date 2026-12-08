from datetime import datetime, timezone
from io import BytesIO

from openpyxl import load_workbook

import mongo_table_connecters.usage_analytics as usage_module
from mongo_table_connecters.usage_analytics import (
    aggregate_usage,
    audio_usage_csv,
    usage_cost_csv,
    usage_cost_xlsx,
    usage_report_pdf,
    workspace_run_usage,
)


def _llm_record(model="gpt-4.1-mini", provider="openai"):
    return {
        "create_at": datetime(2026, 9, 1, 12, tzinfo=timezone.utc),
        "user": {"_id": "user-1", "name": "Natee"},
        "group": {"_id": "team-1", "name": "DIG"},
        "metadata": {
            "agent_id": "agent-1",
            "agent_name": "Analyst",
            "provider": provider,
            "model": model,
            "route_type": "external_gateway",
            "agent_mode": "agentic",
        },
        "model_calls": [{
            "model": model,
            "provider": provider,
            "prompt_tokens": 100,
            "completion_tokens": 25,
            "reasoning_tokens": 5,
            "total_tokens": 130,
        }],
    }


def test_aggregate_usage_builds_safe_overview_timeline_and_breakdowns():
    result = aggregate_usage(
        [_llm_record()],
        [{
            "create_at": datetime(2026, 9, 1, 13, tzinfo=timezone.utc),
            "user": {"_id": "user-1", "name": "Natee"},
            "team": {"_id": "team-1"},
            "scope": "team",
            "provider_name": "Docling",
            "profile_id": "profile-1",
            "profile_name": "PDF documents",
            "file_type": "pdf",
            "page_count": 7,
            "duration_ms": 1200,
        }],
        team_labels={"team-1": "DIG"},
    )

    assert result["overview"] == {
        "requests": 1,
        "input_tokens": 100,
        "output_tokens": 25,
        "reasoning_tokens": 5,
        "total_tokens": 130,
        "documents": 1,
        "processed_pages": 7,
        "processing_duration_ms": 1200,
        "audio_requests": 0,
        "audio_successful_requests": 0,
        "audio_failed_requests": 0,
        "audio_failure_rate_percent": 0,
        "transcription_requests": 0,
        "duration_known_transcriptions": 0,
        "duration_coverage_percent": 0,
        "transcription_seconds": 0.0,
        "billed_transcription_seconds": 0.0,
        "speech_characters": 0,
        "audio_input_bytes": 0,
        "audio_output_bytes": 0,
        "audio_latency_ms": 0,
        "audio_estimated_cost_usd": 0.0,
        "unpriced_audio_requests": 0,
        "repriced_model_calls": 0,
        "estimated_cost_usd": 0.0,
        "priced_tokens": 0,
        "unpriced_tokens": 130,
        "priced_model_calls": 0,
        "unpriced_model_calls": 1,
        "model_calls": 1,
        "reported_model_calls": 1,
        "unavailable_model_calls": 0,
        "usage_coverage_percent": 100.0,
        "pricing_coverage_percent": 0.0,
    }
    assert result["timeline"][0]["period"] == "2026-09-01"
    assert result["breakdowns"]["models"][0]["label"] == "gpt-4.1-mini"
    assert result["breakdowns"]["routes"][0]["label"] == "External AI Gateway"
    assert result["breakdowns"]["modes"][0]["label"] == "Agentic"
    assert result["filter_options"]["routes"] == [{
        "value": "external_gateway",
        "label": "External AI Gateway",
    }]
    assert result["breakdowns"]["teams"][0]["label"] == "DIG"
    assert result["document_providers"][0]["label"] == "Docling"
    assert result["document_breakdowns"]["users"][0]["label"] == "Natee"
    assert result["document_breakdowns"]["teams"][0]["label"] == "DIG"
    assert result["document_breakdowns"]["profiles"][0]["label"] == "PDF documents"
    assert result["document_breakdowns"]["file_types"][0]["label"] == "PDF"
    assert result["document_breakdowns"]["scopes"][0]["label"] == "Team"
    assert result["document_filter_options"]["users"] == [{"value": "user-1", "label": "Natee"}]


def test_usage_report_pdf_generates_management_report_without_content():
    analytics = aggregate_usage([_llm_record()], [])

    content = usage_report_pdf(
        analytics,
        title="Weekly usage <report>",
        period_label="2026-11-23 to 2026-11-29",
    )

    assert content.startswith(b"%PDF")
    assert len(content) > 1_000


def test_workspace_run_usage_filters_by_run_and_returns_chargeable_dimensions(
    monkeypatch,
):
    record = _llm_record()
    record["metadata"]["workspace_run_id"] = "workspace-run-1"
    queries = []

    class Cursor(list):
        def sort(self, *_args, **_kwargs):
            return self

    class Collection:
        def find(self, query):
            queries.append(query)
            return Cursor([record])

    monkeypatch.setattr(usage_module, "llm_collection", Collection())
    monkeypatch.setattr(usage_module, "list_price_profiles", lambda: [])

    result = workspace_run_usage("workspace-run-1")

    assert queries == [{"metadata.workspace_run_id": "workspace-run-1"}]
    assert result["model_calls"] == 1
    assert result["total_tokens"] == 130
    assert result["estimated_cost_usd"] == 0
    assert result["pricing_coverage_percent"] == 0
    assert result["agents"][0]["label"] == "Analyst"


def test_aggregate_usage_filters_model_and_provider_without_mixing_calls():
    result = aggregate_usage(
        [_llm_record(), _llm_record("bge-m3", "ollama")],
        [],
        model="bge-m3",
        provider="ollama",
    )

    assert result["overview"]["requests"] == 1
    assert result["overview"]["total_tokens"] == 130
    assert [item["label"] for item in result["breakdowns"]["models"]] == ["bge-m3"]


def test_aggregate_usage_filters_llm_route_type():
    built_in = _llm_record()
    built_in["metadata"]["route_type"] = "built_in"

    result = aggregate_usage(
        [built_in, _llm_record()],
        [],
        route_type="built_in",
    )

    assert result["overview"]["requests"] == 1
    assert result["breakdowns"]["routes"][0]["label"] == "Built-in Providers"


def test_agent_breakdown_merges_historical_revision_ids_by_team_and_name():
    active = _llm_record()
    active["metadata"]["agent_id"] = "active-agent"
    revision = _llm_record()
    revision["metadata"]["agent_id"] = "revision-agent"

    result = aggregate_usage([active, revision], [])

    assert len(result["breakdowns"]["agents"]) == 1
    assert result["breakdowns"]["agents"][0]["label"] == "Analyst"
    assert result["breakdowns"]["agents"][0]["requests"] == 2
    assert result["breakdowns"]["agents"][0]["total_tokens"] == 260


def test_agent_breakdown_keeps_same_name_in_different_teams_separate():
    first = _llm_record()
    first["metadata"]["agent_id"] = "first-agent"
    second = _llm_record()
    second["metadata"]["agent_id"] = "second-agent"
    second["group"] = {"_id": "team-2", "name": "Finance"}

    result = aggregate_usage([first, second], [])

    assert len(result["breakdowns"]["agents"]) == 2
    assert {row["label"] for row in result["breakdowns"]["agents"]} == {
        "Analyst · DIG",
        "Analyst · Finance",
    }


def test_aggregate_usage_calculates_cost_and_coverage_from_effective_price():
    result = aggregate_usage(
        [_llm_record()],
        [],
        price_profiles=[{
            "_id": "price-1",
            "name": "Test rate",
            "enabled": True,
            "pricing_type": "token",
            "provider": "openai",
            "model": "gpt-4.1-mini",
            "effective_from": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "input_usd_per_million": 2,
            "cached_input_usd_per_million": 0.5,
            "output_usd_per_million": 8,
        }],
    )

    assert result["overview"]["estimated_cost_usd"] == 0.0004
    assert result["overview"]["pricing_coverage_percent"] == 100
    assert result["overview"]["priced_model_calls"] == 1
    assert result["overview"]["unpriced_model_calls"] == 0
    assert result["breakdowns"]["providers"][0]["estimated_cost_usd"] == 0.0004


def test_aggregate_usage_accepts_mongodb_naive_effective_price_dates():
    result = aggregate_usage(
        [_llm_record()],
        [],
        price_profiles=[{
            "_id": "price-naive",
            "name": "MongoDB decoded date",
            "enabled": True,
            "pricing_type": "token",
            "provider": "openai",
            "model": "gpt-4.1-mini",
            "effective_from": datetime(2026, 1, 1),
            "effective_to": datetime(2027, 1, 1),
            "input_usd_per_million": 2,
            "cached_input_usd_per_million": 0.5,
            "output_usd_per_million": 8,
        }],
    )

    assert result["overview"]["estimated_cost_usd"] == 0.0004
    assert result["overview"]["pricing_coverage_percent"] == 100


def test_aggregate_usage_keeps_persisted_cost_snapshot_when_catalog_changes():
    record = _llm_record()
    record["model_calls"][0]["cost_snapshot"] = {
        "status": "estimated",
        "estimated_cost_usd": 0.123,
        "price_profile_id": "historical-price",
    }

    result = aggregate_usage(
        [record],
        [],
        price_profiles=[{
            "_id": "new-price",
            "name": "New rate",
            "enabled": True,
            "pricing_type": "token",
            "provider": "openai",
            "model": "gpt-4.1-mini",
            "effective_from": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "input_usd_per_million": 999,
            "output_usd_per_million": 999,
        }],
    )

    assert result["overview"]["estimated_cost_usd"] == 0.123


def test_chargeback_can_reprice_unpriced_snapshot_without_mutating_raw_usage():
    record = _llm_record()
    raw_snapshot = {
        "status": "unpriced",
        "estimated_cost_usd": None,
        "reason": "no_matching_price",
    }
    record["model_calls"][0]["cost_snapshot"] = raw_snapshot.copy()
    price_profiles = [{
        "_id": "price-1",
        "name": "Effective rate",
        "enabled": True,
        "pricing_type": "token",
        "provider": "openai",
        "model": "gpt-4.1-mini",
        "effective_from": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "input_usd_per_million": 2,
        "cached_input_usd_per_million": 0.5,
        "output_usd_per_million": 8,
    }]

    unchanged = aggregate_usage([record], [], price_profiles=price_profiles)
    repriced = aggregate_usage(
        [record], [], price_profiles=price_profiles, reprice_unpriced=True
    )

    assert unchanged["overview"]["estimated_cost_usd"] == 0
    assert unchanged["overview"]["unpriced_model_calls"] == 1
    assert unchanged["overview"]["repriced_model_calls"] == 0
    assert repriced["overview"]["estimated_cost_usd"] == 0.0004
    assert repriced["overview"]["unpriced_model_calls"] == 0
    assert repriced["overview"]["repriced_model_calls"] == 1
    assert record["model_calls"][0]["cost_snapshot"] == raw_snapshot


def test_aggregate_usage_filters_document_dimensions_and_keeps_legacy_owner_unknown():
    records = [
        {
            "create_at": datetime(2026, 9, 1, 13, tzinfo=timezone.utc),
            "user": {"_id": "user-1", "name": "Natee"},
            "team": {"_id": "team-1"},
            "scope": "team",
            "provider_name": "Docling",
            "profile_id": "profile-1",
            "profile_name": "PDF documents",
            "file_type": ".pdf",
            "page_count": 7,
            "duration_ms": 1200,
        },
        {
            "create_at": datetime(2026, 9, 1, 14, tzinfo=timezone.utc),
            "user": "legacy@example.com",
            "team": "team-1",
            "upload_type": "team",
            "ocr_pages": 3,
        },
    ]

    result = aggregate_usage(
        [],
        records,
        profile_id="profile-1",
        file_type="pdf",
        document_scope="team",
        team_labels={"team-1": "DIG"},
    )

    assert result["overview"]["documents"] == 1
    assert result["overview"]["processed_pages"] == 7
    assert [row["label"] for row in result["document_breakdowns"]["users"]] == ["Natee"]
    assert {item["label"] for item in result["document_filter_options"]["users"]} == {"Natee"}
    assert result["document_filter_options"]["profiles"] == [{"value": "profile-1", "label": "PDF documents"}]

    legacy = aggregate_usage([], [records[1]], team_labels={"team-1": "DIG"})
    assert legacy["document_breakdowns"]["users"][0]["label"] == "Unknown / legacy"
    assert legacy["document_breakdowns"]["teams"][0]["label"] == "DIG"


def test_raw_cost_csv_excludes_content_and_escapes_spreadsheet_formulas(monkeypatch):
    record = _llm_record()
    record.update({"_id": "event-1", "prompt": "private prompt", "response": "private response"})
    record["metadata"]["agent_name"] = "=IMPORTXML(secret)"

    class Cursor(list):
        def sort(self, *_args, **_kwargs):
            return self

    class Collection:
        def find(self, _query):
            return Cursor([record])

    monkeypatch.setattr(usage_module, "llm_collection", Collection())
    monkeypatch.setattr(usage_module, "audio_collection", Collection())
    monkeypatch.setattr(usage_module, "list_price_profiles", lambda: [])

    exported = usage_cost_csv({"delete_at": None})

    assert "private prompt" not in exported
    assert "private response" not in exported
    assert "'=IMPORTXML(secret)" in exported
    assert "pricing_status" in exported
    assert "model_call_id" in exported
    assert "agent_mode" in exported


def test_excel_report_separates_summary_dimensions_and_raw_ledger(monkeypatch):
    record = _llm_record()
    record["_id"] = "event-1"

    class Cursor(list):
        def sort(self, *_args, **_kwargs):
            return self

    class Collection:
        def find(self, _query):
            return Cursor([record])

    class EmptyCollection:
        def find(self, _query):
            return Cursor([])

    monkeypatch.setattr(usage_module, "llm_collection", Collection())
    monkeypatch.setattr(usage_module, "audio_collection", EmptyCollection())
    monkeypatch.setattr(usage_module, "_document_records_for_query", lambda _query: [])
    monkeypatch.setattr(usage_module, "list_price_profiles", lambda: [])

    workbook = load_workbook(BytesIO(usage_cost_xlsx({"delete_at": None})))

    assert workbook.sheetnames == [
        "Summary", "Teams", "Users", "Agent Modes", "LLM Routes", "Providers",
        "Models", "LLM Profiles", "Agents", "Document Breakdown", "Audio Breakdown",
        "Model Call Ledger", "Audio Usage", "Document Processing",
    ]
    assert workbook["Teams"]["A2"].value == "DIG"
    assert workbook["Agent Modes"]["A2"].value == "Agentic"
    assert workbook["LLM Routes"]["A2"].value == "External AI Gateway"
    assert workbook["Model Call Ledger"]["A2"].value


def test_aggregate_usage_includes_audio_cost_and_safe_breakdowns():
    result = aggregate_usage([], [], [{
        "create_at": datetime(2026, 9, 1, 14, tzinfo=timezone.utc),
        "operation": "transcription",
        "provider": "openai_compatible",
        "model": "whisper-large-v3",
        "profile": {"_id": "audio-1", "name": "Local speech"},
        "user": {"_id": "user-1", "name": "Natee"},
        "team": {"_id": "team-1", "name": "DIG"},
        "audio_seconds": 90,
        "measured_seconds": 90,
        "billed_seconds": 90,
        "status": "success",
        "characters": 0,
        "input_bytes": 1234,
        "latency_ms": 500,
        "pricing": {"estimated_cost_usd": 0.009},
    }])

    assert result["overview"]["audio_requests"] == 1
    assert result["overview"]["transcription_seconds"] == 90
    assert result["overview"]["audio_estimated_cost_usd"] == 0.009
    assert result["overview"]["duration_coverage_percent"] == 100
    assert result["overview"]["audio_failure_rate_percent"] == 0
    assert result["audio_breakdowns"]["profiles"][0]["label"] == "Local speech"
    assert result["timeline"][0]["audio_requests"] == 1


def test_audio_csv_excludes_transcript_and_escapes_formulas(monkeypatch):
    record = {
        "_id": "audio-event-1",
        "create_at": datetime(2026, 9, 1, tzinfo=timezone.utc),
        "operation": "speech",
        "user": {"_id": "user-1", "name": "=BAD()"},
        "profile": {"_id": "audio-1", "name": "Speech"},
        "pricing": {"estimated_cost_usd": 0.01, "basis": "1m_characters"},
        "transcript": "private words",
    }

    class Cursor(list):
        def sort(self, *_args, **_kwargs):
            return self

    class Collection:
        def find(self, _query):
            return Cursor([record])

    monkeypatch.setattr(usage_module, "audio_collection", Collection())
    exported = audio_usage_csv({})
    assert "private words" not in exported
    assert "'=BAD()" in exported
