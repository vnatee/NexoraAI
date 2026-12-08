from __future__ import annotations

import csv
import html
import io
from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from mongo_table_connecters.mongo_connector import get_database
from mongo_table_connecters.usage_pricing import estimate_call_cost, list_price_profiles

db = get_database()
llm_collection = db["users_usage"]
document_collection = db["document_processing_usage"]
legacy_document_collection = db["doc_intel_usage"]
audio_collection = db["audio_usage"]


def _integer(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _id_and_name(value: Any) -> tuple[str, str]:
    if not isinstance(value, dict):
        return "", ""
    return str(value.get("_id") or ""), str(value.get("name") or "")


def _bucket_key(value: Any, bucket: str) -> str:
    if not isinstance(value, datetime):
        return "unknown"
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    if bucket == "month":
        return value.strftime("%Y-%m")
    if bucket == "week":
        year, week, _ = value.isocalendar()
        return f"{year}-W{week:02d}"
    return value.strftime("%Y-%m-%d")


def _calls(record: dict[str, Any]) -> list[dict[str, Any]]:
    metadata = record.get("metadata") if isinstance(record.get("metadata"), dict) else {}
    result = [item for item in (record.get("model_calls") or []) if isinstance(item, dict)]
    if result:
        return result
    total = _integer(record.get("tokens_total_sum"))
    return [{
        "model": metadata.get("model") or "Unknown",
        "provider": metadata.get("provider") or "Unknown",
        "prompt_tokens": record.get("tokens_prompt_sum"),
        "completion_tokens": record.get("tokens_completion_sum"),
        "reasoning_tokens": record.get("tokens_reasoning_sum"),
        "total_tokens": record.get("tokens_total_sum"),
        "usage_status": "reported" if total > 0 else "unavailable",
        "usage_source": "legacy_aggregate",
    }]


def _add_tokens(target: dict[str, int], call: dict[str, Any]) -> None:
    prompt = _integer(call.get("prompt_tokens"))
    completion = _integer(call.get("completion_tokens"))
    reasoning = _integer(call.get("reasoning_tokens"))
    # Cached input is part of prompt and reasoning is part of completion for
    # supported providers. Never add either subset to total usage again.
    total = _integer(call.get("total_tokens")) or prompt + completion
    target["input_tokens"] += prompt
    target["output_tokens"] += completion
    target["reasoning_tokens"] += reasoning
    target["total_tokens"] += total


def _add_cost(target: dict[str, Any], call: dict[str, Any]) -> None:
    cost = call.get("cost_snapshot") if isinstance(call.get("cost_snapshot"), dict) else {}
    if not cost:
        cost = call.get("_cost") if isinstance(call.get("_cost"), dict) else {}
    tokens = _integer(call.get("total_tokens")) or _integer(call.get("prompt_tokens")) + _integer(call.get("completion_tokens"))
    value = cost.get("estimated_cost_usd")
    if value is None:
        target["unpriced_tokens"] += tokens
        target["unpriced_model_calls"] += 1
    else:
        target["estimated_cost_usd"] += float(value)
        target["priced_tokens"] += tokens
        target["priced_model_calls"] += 1


def _finalize_cost(target: dict[str, Any]) -> None:
    target["estimated_cost_usd"] = round(float(target.get("estimated_cost_usd") or 0), 8)
    denominator = int(target.get("priced_tokens") or 0) + int(target.get("unpriced_tokens") or 0)
    target["pricing_coverage_percent"] = round(int(target.get("priced_tokens") or 0) * 100 / denominator, 2) if denominator else 0
    call_denominator = int(target.get("reported_model_calls") or 0) + int(
        target.get("unavailable_model_calls") or 0
    )
    target["usage_coverage_percent"] = (
        round(int(target.get("reported_model_calls") or 0) * 100 / call_denominator, 2)
        if call_denominator
        else 0
    )


def _cost_fields() -> dict[str, int | float]:
    return {
        "estimated_cost_usd": 0.0,
        "priced_tokens": 0,
        "unpriced_tokens": 0,
        "priced_model_calls": 0,
        "unpriced_model_calls": 0,
        "model_calls": 0,
        "reported_model_calls": 0,
        "unavailable_model_calls": 0,
    }


def _breakdown_rows(items: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(items.values(), key=lambda item: (-item["total_tokens"], item["label"].lower()))


def _document_breakdown_rows(items: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(items.values(), key=lambda item: (-item["processed_pages"], -item["documents"], item["label"].lower()))


def _route_label(route_type: str) -> str:
    return {
        "built_in": "Built-in Providers",
        "external_gateway": "External AI Gateway",
        "direct_development": "Direct Development",
    }.get(route_type, "Unknown / legacy")


def _agent_dimension(record: dict[str, Any], metadata: dict[str, Any]) -> tuple[str, str]:
    """Return one stable reporting identity for an Active Agent and its revisions."""
    name = str(metadata.get("agent_name") or "Unknown").strip() or "Unknown"
    logical_id = str(metadata.get("logical_agent_id") or "").strip()
    if logical_id:
        return logical_id, name
    team_id, _team_name = _id_and_name(record.get("group"))
    if name.casefold() != "unknown":
        # Historical Playground rows did not retain revision_of, and revision
        # records may already be deleted. Agent names are therefore the only
        # durable revision link available for those rows. Keep Team in the key
        # so identically named Agents in different Teams are not mixed.
        return f"legacy-name:{team_id or 'no-team'}:{name.casefold()}", name
    agent_id = str(metadata.get("agent_id") or "").strip()
    return agent_id or f"legacy-name:{team_id or 'no-team'}:{name.casefold()}", name


def aggregate_usage(
    llm_records: Iterable[dict[str, Any]],
    document_records: Iterable[dict[str, Any]],
    audio_records: Iterable[dict[str, Any]] = (),
    *,
    bucket: str = "day",
    agent_id: str = "",
    provider: str = "",
    model: str = "",
    profile_id: str = "",
    route_type: str = "",
    agent_mode: str = "",
    file_type: str = "",
    document_scope: str = "",
    team_labels: dict[str, str] | None = None,
    price_profiles: list[dict[str, Any]] | None = None,
    reprice_unpriced: bool = False,
) -> dict[str, Any]:
    overview = {
        "requests": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "reasoning_tokens": 0,
        "total_tokens": 0,
        "documents": 0,
        "processed_pages": 0,
        "processing_duration_ms": 0,
        "audio_requests": 0,
        "audio_successful_requests": 0,
        "audio_failed_requests": 0,
        "audio_failure_rate_percent": 0.0,
        "transcription_requests": 0,
        "duration_known_transcriptions": 0,
        "duration_coverage_percent": 0.0,
        "transcription_seconds": 0.0,
        "billed_transcription_seconds": 0.0,
        "speech_characters": 0,
        "audio_input_bytes": 0,
        "audio_output_bytes": 0,
        "audio_latency_ms": 0,
        "audio_estimated_cost_usd": 0.0,
        "unpriced_audio_requests": 0,
        "repriced_model_calls": 0,
        **_cost_fields(),
    }
    timeline: dict[str, dict[str, Any]] = {}
    breakdowns: dict[str, dict[str, dict[str, Any]]] = {
        key: {}
        for key in ("models", "providers", "routes", "modes", "profiles", "agents", "teams", "users")
    }
    options: dict[str, dict[str, str]] = {
        key: {}
        for key in ("models", "providers", "routes", "modes", "profiles", "agents", "teams", "users")
    }
    document_breakdowns: dict[str, dict[str, dict[str, Any]]] = {
        key: {} for key in ("providers", "profiles", "file_types", "scopes", "teams", "users")
    }
    document_options: dict[str, dict[str, str]] = {
        key: {} for key in ("providers", "profiles", "file_types", "scopes", "teams", "users")
    }
    audio_breakdowns: dict[str, dict[str, dict[str, Any]]] = {
        key: {} for key in ("operations", "providers", "models", "profiles", "teams", "users")
    }
    agent_team_labels: dict[str, str] = {}
    team_labels = team_labels or {}
    price_profiles = price_profiles or []

    def add_breakdown(kind: str, key: str, label: str, calls: list[dict[str, Any]]) -> None:
        normalized_key = key or "unknown"
        normalized_label = label or "Unknown"
        if normalized_key != "unknown":
            options[kind][normalized_key] = normalized_label
        row = breakdowns[kind].setdefault(normalized_key, {
            "key": normalized_key,
            "label": normalized_label,
            "requests": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "reasoning_tokens": 0,
            "total_tokens": 0,
            **_cost_fields(),
        })
        row["requests"] += 1
        for call in calls:
            row["model_calls"] += 1
            if str(call.get("usage_status") or "reported") == "unavailable":
                row["unavailable_model_calls"] += 1
            else:
                row["reported_model_calls"] += 1
            _add_tokens(row, call)
            _add_cost(row, call)

    def add_document_breakdown(kind: str, key: str, label: str, *, pages: int, duration: int) -> None:
        normalized_key = key or "unknown"
        normalized_label = label or "Unknown / legacy"
        row = document_breakdowns[kind].setdefault(normalized_key, {
            "key": normalized_key,
            "label": normalized_label,
            "documents": 0,
            "processed_pages": 0,
            "processing_duration_ms": 0,
        })
        row["documents"] += 1
        row["processed_pages"] += pages
        row["processing_duration_ms"] += duration

    def add_audio_breakdown(kind: str, key: str, label: str, record: dict[str, Any]) -> None:
        normalized_key = key or "unknown"
        row = audio_breakdowns[kind].setdefault(normalized_key, {
            "key": normalized_key,
            "label": label or "Unknown",
            "requests": 0,
            "successful_requests": 0,
            "failed_requests": 0,
            "transcription_seconds": 0.0,
            "billed_transcription_seconds": 0.0,
            "speech_characters": 0,
            "latency_ms": 0,
            "estimated_cost_usd": 0.0,
            "unpriced_requests": 0,
        })
        row["requests"] += 1
        status = str(record.get("status") or "success")
        row["successful_requests" if status == "success" else "failed_requests"] += 1
        measured_value = (
            record.get("measured_seconds")
            if "measured_seconds" in record
            else record.get("audio_seconds")
        )
        billed_value = (
            record.get("billed_seconds")
            if "billed_seconds" in record
            else record.get("audio_seconds")
        )
        row["transcription_seconds"] += float(measured_value or 0)
        row["billed_transcription_seconds"] += float(billed_value or 0)
        row["speech_characters"] += _integer(record.get("characters"))
        row["latency_ms"] += _integer(record.get("latency_ms"))
        pricing = record.get("pricing") if isinstance(record.get("pricing"), dict) else {}
        if status == "success":
            if pricing.get("estimated_cost_usd") is None:
                row["unpriced_requests"] += 1
            else:
                row["estimated_cost_usd"] += float(pricing["estimated_cost_usd"])

    for record in llm_records:
        metadata = record.get("metadata") if isinstance(record.get("metadata"), dict) else {}
        record_agent_key, record_agent_name = _agent_dimension(record, metadata)
        if agent_id and record_agent_key != agent_id:
            continue
        record_route_type = str(metadata.get("route_type") or "unknown")
        if route_type and record_route_type != route_type:
            continue
        record_mode = str(metadata.get("agent_mode") or "unknown")
        if agent_mode and record_mode != agent_mode:
            continue
        matching_calls = []
        for call in _calls(record):
            call_provider = str(call.get("provider") or metadata.get("provider") or "Unknown")
            call_model = str(call.get("model") or metadata.get("model") or "Unknown")
            if provider and call_provider != provider:
                continue
            if model and call_model != model:
                continue
            normalized_call = {**call, "provider": call_provider, "model": call_model}
            snapshot = normalized_call.get("cost_snapshot") if isinstance(
                normalized_call.get("cost_snapshot"), dict
            ) else None
            if snapshot is None or (
                reprice_unpriced and snapshot.get("estimated_cost_usd") is None
            ):
                estimated = estimate_call_cost(
                    normalized_call, metadata, record.get("create_at"), profiles=price_profiles
                )
                if snapshot is None:
                    normalized_call["_cost"] = estimated
                elif estimated.get("estimated_cost_usd") is not None:
                    # Chargeback repricing is request-local. It never updates
                    # the immutable raw model-call cost snapshot.
                    normalized_call["cost_snapshot"] = estimated
                    normalized_call["_chargeback_repriced"] = True
            matching_calls.append(normalized_call)
        if not matching_calls:
            continue

        overview["requests"] += 1
        for call in matching_calls:
            overview["model_calls"] += 1
            if call.get("_chargeback_repriced") is True:
                overview["repriced_model_calls"] += 1
            if str(call.get("usage_status") or "reported") == "unavailable":
                overview["unavailable_model_calls"] += 1
            else:
                overview["reported_model_calls"] += 1
            _add_tokens(overview, call)
            _add_cost(overview, call)
        period = _bucket_key(record.get("create_at"), bucket)
        point = timeline.setdefault(period, {
            "period": period,
            "requests": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "reasoning_tokens": 0,
            "total_tokens": 0,
            "documents": 0,
            "processed_pages": 0,
            **_cost_fields(),
        })
        point["requests"] += 1
        for call in matching_calls:
            point["model_calls"] += 1
            if str(call.get("usage_status") or "reported") == "unavailable":
                point["unavailable_model_calls"] += 1
            else:
                point["reported_model_calls"] += 1
            _add_tokens(point, call)
            _add_cost(point, call)

        calls_by_model: dict[str, list[dict[str, Any]]] = defaultdict(list)
        calls_by_provider: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for call in matching_calls:
            calls_by_model[str(call["model"])].append(call)
            calls_by_provider[str(call["provider"])].append(call)
        for label, calls in calls_by_model.items():
            add_breakdown("models", label, label, calls)
        for label, calls in calls_by_provider.items():
            add_breakdown("providers", label, label, calls)
        team_id, team_name = _id_and_name(record.get("group"))
        user_id, user_name = _id_and_name(record.get("user"))
        agent_team_labels[record_agent_key] = team_name or team_id or "No team"
        add_breakdown("teams", team_id, team_name or team_id or "No team", matching_calls)
        add_breakdown("users", user_id, user_name or user_id, matching_calls)
        add_breakdown(
            "agents",
            record_agent_key,
            record_agent_name,
            matching_calls,
        )
        add_breakdown(
            "routes",
            record_route_type,
            _route_label(record_route_type),
            matching_calls,
        )
        add_breakdown("modes", record_mode, record_mode.replace("_", " ").title(), matching_calls)
        add_breakdown(
            "profiles",
            str(metadata.get("profile_id") or "unknown"),
            str(metadata.get("profile_name") or metadata.get("profile_id") or "Unknown / legacy"),
            matching_calls,
        )

    for record in document_records:
        record_provider = str(record.get("provider_name") or "Azure Document Intelligence")
        record_profile_id = str(record.get("profile_id") or record.get("profile_name") or "unknown")
        record_profile_name = str(record.get("profile_name") or "Unknown / legacy")
        record_file_type = str(record.get("file_type") or "unknown").lower().lstrip(".")
        record_scope = str(record.get("scope") or record.get("upload_type") or "legacy").lower()
        record_user_id, record_user_name = _id_and_name(record.get("user"))
        record_team_id, embedded_team_name = _id_and_name(record.get("team"))
        if not record_team_id and isinstance(record.get("team"), str):
            record_team_id = str(record.get("team") or "")
        record_team_name = embedded_team_name or team_labels.get(record_team_id, "") or record_team_id or "No team"

        document_options["providers"][record_provider] = record_provider
        if record_profile_id != "unknown":
            document_options["profiles"][record_profile_id] = record_profile_name
        if record_file_type != "unknown":
            document_options["file_types"][record_file_type] = record_file_type.upper()
        document_options["scopes"][record_scope] = record_scope.title()
        if record_team_id:
            document_options["teams"][record_team_id] = record_team_name
        if record_user_id:
            document_options["users"][record_user_id] = record_user_name or record_user_id

        if provider and record_provider != provider:
            continue
        if profile_id and record_profile_id != profile_id:
            continue
        if file_type and record_file_type != file_type.lower().lstrip("."):
            continue
        if document_scope and record_scope != document_scope.lower():
            continue
        pages = _integer(record.get("page_count", record.get("ocr_pages")))
        duration = _integer(record.get("duration_ms"))
        overview["documents"] += 1
        overview["processed_pages"] += pages
        overview["processing_duration_ms"] += duration
        period = _bucket_key(record.get("create_at"), bucket)
        point = timeline.setdefault(period, {
            "period": period,
            "requests": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "reasoning_tokens": 0,
            "total_tokens": 0,
            "documents": 0,
            "processed_pages": 0,
            **_cost_fields(),
        })
        point["documents"] += 1
        point["processed_pages"] += pages
        add_document_breakdown("providers", record_provider, record_provider, pages=pages, duration=duration)
        add_document_breakdown("profiles", record_profile_id, record_profile_name, pages=pages, duration=duration)
        add_document_breakdown("file_types", record_file_type, record_file_type.upper(), pages=pages, duration=duration)
        add_document_breakdown("scopes", record_scope, record_scope.title(), pages=pages, duration=duration)
        add_document_breakdown("teams", record_team_id, record_team_name, pages=pages, duration=duration)
        add_document_breakdown(
            "users",
            record_user_id,
            record_user_name or record_user_id or "Unknown / legacy",
            pages=pages,
            duration=duration,
        )

    for record in audio_records:
        record_provider = str(record.get("provider") or "Unknown")
        record_model = str(record.get("model") or "Unknown")
        if provider and record_provider != provider:
            continue
        if model and record_model != model:
            continue
        record_agent = record.get("agent") if isinstance(record.get("agent"), dict) else {}
        if agent_id and str(record_agent.get("_id") or "") != agent_id:
            continue
        operation = str(record.get("operation") or "unknown")
        status = str(record.get("status") or "success")
        measured_value = (
            record.get("measured_seconds")
            if "measured_seconds" in record
            else record.get("audio_seconds")
        )
        billed_value = (
            record.get("billed_seconds")
            if "billed_seconds" in record
            else record.get("audio_seconds")
        )
        seconds = max(0.0, float(measured_value or 0))
        billed_seconds = max(0.0, float(billed_value or 0))
        characters = _integer(record.get("characters"))
        latency = _integer(record.get("latency_ms"))
        pricing = record.get("pricing") if isinstance(record.get("pricing"), dict) else {}
        cost = pricing.get("estimated_cost_usd")
        overview["audio_requests"] += 1
        overview[
            "audio_successful_requests" if status == "success" else "audio_failed_requests"
        ] += 1
        if operation == "transcription":
            overview["transcription_requests"] += 1
            if seconds > 0:
                overview["duration_known_transcriptions"] += 1
        overview["transcription_seconds"] += seconds
        overview["billed_transcription_seconds"] += billed_seconds
        overview["speech_characters"] += characters
        overview["audio_input_bytes"] += _integer(record.get("input_bytes"))
        overview["audio_output_bytes"] += _integer(record.get("output_bytes"))
        overview["audio_latency_ms"] += latency
        if status == "success":
            if cost is None:
                overview["unpriced_audio_requests"] += 1
            else:
                overview["audio_estimated_cost_usd"] += float(cost)
        period = _bucket_key(record.get("create_at"), bucket)
        point = timeline.setdefault(period, {
            "period": period,
            "requests": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "reasoning_tokens": 0,
            "total_tokens": 0,
            "documents": 0,
            "processed_pages": 0,
            **_cost_fields(),
        })
        point["audio_requests"] = int(point.get("audio_requests") or 0) + 1
        point["audio_failed_requests"] = int(point.get("audio_failed_requests") or 0) + (
            1 if status == "failed" else 0
        )
        point["transcription_seconds"] = float(point.get("transcription_seconds") or 0) + seconds
        point["speech_characters"] = int(point.get("speech_characters") or 0) + characters
        point["audio_estimated_cost_usd"] = float(point.get("audio_estimated_cost_usd") or 0) + float(cost or 0)
        profile = record.get("profile") if isinstance(record.get("profile"), dict) else {}
        team = record.get("team") if isinstance(record.get("team"), dict) else {}
        user = record.get("user") if isinstance(record.get("user"), dict) else {}
        for kind, key, label in (
            ("operations", operation, operation.title()),
            ("providers", record_provider, record_provider),
            ("models", record_model, record_model),
            ("profiles", str(profile.get("_id") or ""), str(profile.get("name") or "")),
            ("teams", str(team.get("_id") or ""), str(team.get("name") or "No team")),
            ("users", str(user.get("_id") or ""), str(user.get("name") or "Unknown")),
        ):
            add_audio_breakdown(kind, key, label, record)

    agent_label_counts: dict[str, int] = defaultdict(int)
    for row in breakdowns["agents"].values():
        agent_label_counts[str(row["label"]).casefold()] += 1
    for key, row in breakdowns["agents"].items():
        if agent_label_counts[str(row["label"]).casefold()] > 1:
            row["label"] = f"{row['label']} · {agent_team_labels.get(key, 'No team')}"

    for target in [overview, *timeline.values()]:
        _finalize_cost(target)
        if "audio_estimated_cost_usd" in target:
            target["audio_estimated_cost_usd"] = round(float(target["audio_estimated_cost_usd"]), 8)
    overview["audio_failure_rate_percent"] = round(
        overview["audio_failed_requests"] * 100 / overview["audio_requests"], 2
    ) if overview["audio_requests"] else 0
    overview["duration_coverage_percent"] = round(
        overview["duration_known_transcriptions"]
        * 100
        / overview["transcription_requests"],
        2,
    ) if overview["transcription_requests"] else 0
    for rows in breakdowns.values():
        for target in rows.values():
            _finalize_cost(target)

    return {
        "overview": overview,
        "timeline": [timeline[key] for key in sorted(timeline)],
        "breakdowns": {kind: _breakdown_rows(rows) for kind, rows in breakdowns.items()},
        "document_breakdowns": {kind: _document_breakdown_rows(rows) for kind, rows in document_breakdowns.items()},
        "document_providers": _document_breakdown_rows(document_breakdowns["providers"]),
        "audio_breakdowns": {
            kind: sorted(rows.values(), key=lambda item: (-item["requests"], item["label"].lower()))
            for kind, rows in audio_breakdowns.items()
        },
        "filter_options": {
            kind: [{"value": key, "label": label} for key, label in sorted(values.items(), key=lambda item: item[1].lower())]
            for kind, values in options.items()
        },
        "document_filter_options": {
            kind: [{"value": key, "label": label} for key, label in sorted(values.items(), key=lambda item: item[1].lower())]
            for kind, values in document_options.items()
        },
    }


def _document_records_for_query(query: dict[str, Any]) -> list[dict[str, Any]]:
    document_query = dict(query)
    if "group._id" in document_query:
        document_query["team._id"] = document_query.pop("group._id")
    records = list(document_collection.find(document_query).sort("create_at", 1))
    legacy_query = dict(query)
    include_legacy = "user._id" not in legacy_query
    legacy_query.pop("user._id", None)
    if "group._id" in legacy_query:
        legacy_query["team"] = legacy_query.pop("group._id")
    if include_legacy:
        records.extend(legacy_document_collection.find(legacy_query).sort("create_at", 1))
    return records


def _document_team_labels(records: Iterable[dict[str, Any]]) -> dict[str, str]:
    team_ids: set[str] = set()
    for record in records:
        team = record.get("team")
        if isinstance(team, dict) and team.get("_id"):
            team_ids.add(str(team["_id"]))
        elif isinstance(team, str) and team:
            team_ids.add(team)
    return {
        str(item.get("_id")): str(item.get("name") or item.get("_id"))
        for item in db["teams"].find(
            {"_id": {"$in": list(team_ids)}, "delete_at": None},
            {"_id": 1, "name": 1},
        )
    } if team_ids else {}


def get_usage_analytics(
    query: dict[str, Any],
    *,
    bucket: str,
    agent_id: str = "",
    provider: str = "",
    model: str = "",
    profile_id: str = "",
    route_type: str = "",
    agent_mode: str = "",
    file_type: str = "",
    document_scope: str = "",
    reprice_unpriced: bool = False,
) -> dict[str, Any]:
    llm_records = list(llm_collection.find(query).sort("create_at", 1))
    audio_query = dict(query)
    if "group._id" in audio_query:
        audio_query["team._id"] = audio_query.pop("group._id")
    audio_records = list(audio_collection.find(audio_query).sort("create_at", 1))
    document_records = _document_records_for_query(query)
    team_labels = _document_team_labels(document_records)
    return aggregate_usage(
        llm_records,
        document_records,
        audio_records,
        bucket=bucket,
        agent_id=agent_id,
        provider=provider,
        model=model,
        profile_id=profile_id,
        route_type=route_type,
        agent_mode=agent_mode,
        file_type=file_type,
        document_scope=document_scope,
        team_labels=team_labels,
        price_profiles=list_price_profiles(),
        reprice_unpriced=reprice_unpriced,
    )


def workspace_run_usage(run_id: str) -> dict[str, Any]:
    normalized_run_id = str(run_id or "").strip()
    if not normalized_run_id:
        raise ValueError("run_id is required")
    records = list(
        llm_collection.find({"metadata.workspace_run_id": normalized_run_id}).sort(
            "create_at", 1
        )
    )
    analytics = aggregate_usage(
        records,
        (),
        price_profiles=list_price_profiles(),
    )
    overview = analytics["overview"]
    return {
        "requests": int(overview["requests"]),
        "model_calls": int(overview["model_calls"]),
        "input_tokens": int(overview["input_tokens"]),
        "output_tokens": int(overview["output_tokens"]),
        "reasoning_tokens": int(overview["reasoning_tokens"]),
        "total_tokens": int(overview["total_tokens"]),
        "estimated_cost_usd": float(overview["estimated_cost_usd"]),
        "usage_coverage_percent": float(overview["usage_coverage_percent"]),
        "pricing_coverage_percent": float(overview["pricing_coverage_percent"]),
        "unpriced_tokens": int(overview["unpriced_tokens"]),
        "agents": analytics["breakdowns"]["agents"],
        "models": analytics["breakdowns"]["models"],
        "providers": analytics["breakdowns"]["providers"],
    }


def _csv_value(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    text = str(value or "")
    return f"'{text}" if text[:1] in {"=", "+", "-", "@"} else text


def _xlsx_value(value: Any) -> Any:
    if isinstance(value, str) and value[:1] in {"=", "+", "-", "@"}:
        return f"'{value}"
    return value


def usage_cost_csv(
    query: dict[str, Any],
    *,
    agent_id: str = "",
    provider: str = "",
    model: str = "",
    route_type: str = "",
    agent_mode: str = "",
) -> str:
    output = io.StringIO()
    fields = [
        "timestamp", "usage_event_id", "model_call_id", "call_index", "agent_mode", "request_mode", "workload",
        "usage_status", "usage_source", "team_id", "team_name",
        "user_id", "user_name", "agent_id", "logical_agent_id", "agent_name", "provider",
        "provider_id", "profile_id", "profile_name", "configured_model", "actual_model", "deployment", "route_type", "stage",
        "prompt_tokens", "billable_input_tokens",
        "cached_input_tokens", "completion_tokens", "reasoning_tokens",
        "provider_total_tokens", "total_tokens", "pricing_status", "estimated_cost_usd",
        "input_cost_usd", "cached_input_cost_usd", "output_cost_usd",
        "price_profile_id", "price_profile_name", "pricing_basis", "currency",
        "price_effective_from", "price_effective_to",
    ]
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    price_profiles = list_price_profiles()
    for record in llm_collection.find(query).sort("create_at", 1):
        metadata = record.get("metadata") if isinstance(record.get("metadata"), dict) else {}
        record_agent_key, _record_agent_name = _agent_dimension(record, metadata)
        if agent_id and record_agent_key != agent_id:
            continue
        record_route = str(metadata.get("route_type") or "unknown")
        if route_type and record_route != route_type:
            continue
        record_mode = str(metadata.get("agent_mode") or "unknown")
        if agent_mode and record_mode != agent_mode:
            continue
        team = record.get("group") if isinstance(record.get("group"), dict) else {}
        user = record.get("user") if isinstance(record.get("user"), dict) else {}
        for call in _calls(record):
            call_provider = str(call.get("provider") or metadata.get("provider") or "Unknown")
            call_model = str(call.get("model") or metadata.get("model") or "Unknown")
            if provider and call_provider != provider:
                continue
            if model and call_model != model:
                continue
            normalized_call = {**call, "provider": call_provider, "model": call_model}
            cost = call.get("cost_snapshot") if isinstance(call.get("cost_snapshot"), dict) else {}
            if not cost:
                cost = estimate_call_cost(
                    normalized_call, metadata, record.get("create_at"), profiles=price_profiles
                )
            prompt_tokens = _integer(call.get("prompt_tokens"))
            cached_input_tokens = min(prompt_tokens, _integer(call.get("cached_input_tokens")))
            completion_tokens = _integer(call.get("completion_tokens"))
            row = {
                "timestamp": record.get("create_at"),
                "usage_event_id": record.get("_id"),
                "model_call_id": call.get("call_id"),
                "call_index": call.get("call_index"),
                "agent_mode": record_mode,
                "request_mode": metadata.get("request_mode"),
                "workload": metadata.get("workload"),
                "usage_status": call.get("usage_status") or "reported",
                "usage_source": call.get("usage_source") or "legacy_aggregate",
                "team_id": team.get("_id"),
                "team_name": team.get("name"),
                "user_id": user.get("_id"),
                "user_name": user.get("name"),
                "agent_id": metadata.get("agent_id"),
                "logical_agent_id": metadata.get("logical_agent_id") or record_agent_key,
                "agent_name": metadata.get("agent_name"),
                "provider": call_provider,
                "provider_id": call.get("provider_id") or metadata.get("provider_id"),
                "profile_id": call.get("profile_id") or metadata.get("profile_id"),
                "profile_name": call.get("profile_name") or metadata.get("profile_name"),
                "configured_model": call.get("configured_model") or metadata.get("model"),
                "actual_model": call.get("actual_model") or call_model,
                "deployment": call.get("deployment") or metadata.get("deployment"),
                "route_type": record_route,
                "stage": call.get("stage"),
                "prompt_tokens": prompt_tokens,
                "billable_input_tokens": prompt_tokens - cached_input_tokens,
                "cached_input_tokens": cached_input_tokens,
                "completion_tokens": completion_tokens,
                "reasoning_tokens": _integer(call.get("reasoning_tokens")),
                "provider_total_tokens": call.get("provider_total_tokens"),
                "total_tokens": _integer(call.get("total_tokens")) or (
                    prompt_tokens + completion_tokens
                ),
                "pricing_status": cost.get("status"),
                "estimated_cost_usd": cost.get("estimated_cost_usd"),
                "input_cost_usd": cost.get("input_cost_usd"),
                "cached_input_cost_usd": cost.get("cached_input_cost_usd"),
                "output_cost_usd": cost.get("output_cost_usd"),
                "price_profile_id": cost.get("price_profile_id"),
                "price_profile_name": cost.get("price_profile_name"),
                "pricing_basis": cost.get("pricing_basis"),
                "currency": cost.get("currency") or "USD",
                "price_effective_from": cost.get("effective_from"),
                "price_effective_to": cost.get("effective_to"),
            }
            writer.writerow({key: _csv_value(value) for key, value in row.items()})
    return output.getvalue()


def usage_cost_xlsx(
    query: dict[str, Any],
    *,
    agent_id: str = "",
    provider: str = "",
    model: str = "",
    route_type: str = "",
    agent_mode: str = "",
) -> bytes:
    """Build a review-friendly workbook plus the complete model-call ledger."""
    records = list(llm_collection.find(query).sort("create_at", 1))
    audio_query = dict(query)
    if "group._id" in audio_query:
        audio_query["team._id"] = audio_query.pop("group._id")
    audio_records = list(audio_collection.find(audio_query).sort("create_at", 1))
    document_records = _document_records_for_query(query)
    profiles = list_price_profiles()
    analytics = aggregate_usage(
        records,
        document_records,
        audio_records,
        agent_id=agent_id,
        provider=provider,
        model=model,
        route_type=route_type,
        agent_mode=agent_mode,
        price_profiles=profiles,
    )

    workbook = Workbook()
    summary = workbook.active
    summary.title = "Summary"
    summary.append(["NexoraAI Usage and Estimated Cost Report"])
    summary["A1"].font = Font(bold=True, size=16, color="FFFFFF")
    summary["A1"].fill = PatternFill("solid", fgColor="1F4E78")
    overview = analytics["overview"]
    model_calls = int(overview["model_calls"])
    priced_calls = int(overview["priced_model_calls"])
    llm_cost_value: float | str = (
        "Unpriced"
        if model_calls and priced_calls == 0
        else overview["estimated_cost_usd"]
    )
    audio_successes = int(overview["audio_successful_requests"])
    audio_cost_value: float | str = (
        "Unpriced"
        if audio_successes
        and int(overview["unpriced_audio_requests"]) >= audio_successes
        else overview["audio_estimated_cost_usd"]
    )
    summary_rows = [
        ("Requests", overview["requests"]),
        ("Model calls", overview["model_calls"]),
        ("Calls with reported usage", overview["reported_model_calls"]),
        ("Calls without reported usage", overview["unavailable_model_calls"]),
        ("Input tokens", overview["input_tokens"]),
        ("Output tokens", overview["output_tokens"]),
        ("Reasoning tokens (included in output)", overview["reasoning_tokens"]),
        ("Total tokens", overview["total_tokens"]),
        ("Estimated cost (USD)", llm_cost_value),
        ("Usage coverage (%)", overview["usage_coverage_percent"]),
        ("Pricing coverage (%)", overview["pricing_coverage_percent"]),
        ("Unpriced tokens", overview["unpriced_tokens"]),
        ("Unpriced model calls", overview["unpriced_model_calls"]),
        ("Documents", overview["documents"]),
        ("Processed pages", overview["processed_pages"]),
        ("Document processing seconds", round(overview["processing_duration_ms"] / 1000, 3)),
        ("Audio requests", overview["audio_requests"]),
        ("Audio failed requests", overview["audio_failed_requests"]),
        ("Audio failure rate (%)", overview["audio_failure_rate_percent"]),
        ("Measured transcription minutes", round(overview["transcription_seconds"] / 60, 4)),
        ("Billed transcription minutes", round(overview["billed_transcription_seconds"] / 60, 4)),
        ("Audio duration coverage (%)", overview["duration_coverage_percent"]),
        ("Audio estimated cost (USD)", audio_cost_value),
        ("Unpriced successful audio requests", overview["unpriced_audio_requests"]),
    ]
    summary.append(["Metric", "Value"])
    for label, value in summary_rows:
        summary.append([label, value])
    summary.append([])
    summary.append(["Important"])
    summary.append(["Unpriced means no matching rate was available; it does not mean the service was free."])
    summary.append(["Costs are estimates from the versioned Price Catalog, not provider invoices or closed chargeback amounts."])
    summary.append(["Cached input is included in input tokens; reasoning tokens are included in output tokens and are not added twice."])
    summary.column_dimensions["A"].width = 58
    summary.column_dimensions["B"].width = 22

    breakdown_columns = [
        "Name", "Requests", "Model calls", "Input tokens", "Output tokens",
        "Reasoning tokens", "Total tokens", "Estimated cost (USD)",
        "Usage coverage (%)", "Pricing coverage (%)", "Unpriced tokens",
    ]
    for kind, title in (
        ("teams", "Teams"),
        ("users", "Users"),
        ("modes", "Agent Modes"),
        ("routes", "LLM Routes"),
        ("providers", "Providers"),
        ("models", "Models"),
        ("profiles", "LLM Profiles"),
        ("agents", "Agents"),
    ):
        sheet = workbook.create_sheet(title)
        sheet.append(breakdown_columns)
        for row in analytics["breakdowns"][kind]:
            sheet.append([_xlsx_value(value) for value in [
                row["label"], row["requests"], row["model_calls"], row["input_tokens"],
                row["output_tokens"], row["reasoning_tokens"], row["total_tokens"],
                (
                    "Unpriced"
                    if int(row["model_calls"] or 0)
                    and int(row["priced_model_calls"] or 0) == 0
                    else row["estimated_cost_usd"]
                ),
                row["usage_coverage_percent"],
                row["pricing_coverage_percent"], row["unpriced_tokens"],
            ]])
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions

    document_summary = workbook.create_sheet("Document Breakdown")
    document_summary.append([
        "Dimension", "Name", "Documents", "Processed pages", "Processing duration (ms)"
    ])
    for kind, rows in analytics["document_breakdowns"].items():
        for row in rows:
            document_summary.append([
                kind.replace("_", " ").title(),
                _xlsx_value(row["label"]),
                row["documents"],
                row["processed_pages"],
                row["processing_duration_ms"],
            ])
    document_summary.freeze_panes = "A2"
    document_summary.auto_filter.ref = document_summary.dimensions

    audio_summary = workbook.create_sheet("Audio Breakdown")
    audio_summary.append([
        "Dimension", "Name", "Requests", "Successful", "Failed",
        "Measured minutes", "Billed minutes", "Estimated cost (USD)", "Unpriced requests",
    ])
    for kind, rows in analytics["audio_breakdowns"].items():
        for row in rows:
            audio_summary.append([
                kind.replace("_", " ").title(),
                _xlsx_value(row["label"]),
                row["requests"],
                row["successful_requests"],
                row["failed_requests"],
                round(float(row["transcription_seconds"]) / 60, 4),
                round(float(row["billed_transcription_seconds"]) / 60, 4),
                (
                    "Unpriced"
                    if int(row["successful_requests"] or 0)
                    and int(row["unpriced_requests"] or 0) >= int(row["successful_requests"] or 0)
                    else row["estimated_cost_usd"]
                ),
                row["unpriced_requests"],
            ])
    audio_summary.freeze_panes = "A2"
    audio_summary.auto_filter.ref = audio_summary.dimensions

    ledger_csv = usage_cost_csv(
        query,
        agent_id=agent_id,
        provider=provider,
        model=model,
        route_type=route_type,
        agent_mode=agent_mode,
    )
    ledger = workbook.create_sheet("Model Call Ledger")
    for row in csv.reader(io.StringIO(ledger_csv)):
        ledger.append(row)
    ledger.freeze_panes = "A2"
    ledger.auto_filter.ref = ledger.dimensions

    audio_ledger = workbook.create_sheet("Audio Usage")
    for row in csv.reader(io.StringIO(audio_usage_csv(audio_query))):
        audio_ledger.append(row)
    audio_ledger.freeze_panes = "A2"
    audio_ledger.auto_filter.ref = audio_ledger.dimensions

    document_ledger = workbook.create_sheet("Document Processing")
    for row in csv.reader(io.StringIO(document_usage_csv(query))):
        document_ledger.append(row)
    document_ledger.freeze_panes = "A2"
    document_ledger.auto_filter.ref = document_ledger.dimensions

    for sheet in workbook.worksheets:
        header_row = 2 if sheet.title == "Summary" else 1
        for cell in sheet[header_row]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="4472C4")
        if sheet.title != "Summary":
            for index, column in enumerate(sheet.columns, start=1):
                width = min(42, max(12, max(len(str(cell.value or "")) for cell in column) + 2))
                sheet.column_dimensions[get_column_letter(index)].width = width

    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def usage_report_pdf(
    analytics: dict[str, Any],
    *,
    title: str,
    period_label: str,
) -> bytes:
    output = io.BytesIO()
    font_name = "Helvetica"
    for path in (
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/dejavu/DejaVuSans.ttf"),
    ):
        if path.exists():
            try:
                pdfmetrics.registerFont(TTFont("NexoraUnicode", str(path)))
                font_name = "NexoraUnicode"
            except Exception:
                font_name = "Helvetica"
            break
    styles = getSampleStyleSheet()
    heading = ParagraphStyle(
        "NexoraHeading",
        parent=styles["Title"],
        fontName=font_name,
        fontSize=18,
        leading=22,
        textColor=colors.HexColor("#1F4E78"),
        alignment=TA_LEFT,
    )
    body = ParagraphStyle(
        "NexoraBody",
        parent=styles["BodyText"],
        fontName=font_name,
        fontSize=8.5,
        leading=11,
    )
    document = SimpleDocTemplate(
        output,
        pagesize=landscape(A4),
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
        title=title,
        author="NexoraAI",
    )
    overview = analytics.get("overview") or {}
    llm_cost_display = (
        "Unpriced"
        if int(overview.get("model_calls") or 0)
        and int(overview.get("priced_model_calls") or 0) == 0
        else f"${float(overview.get('estimated_cost_usd') or 0):,.6f}"
    )
    story: list[Any] = [
        Paragraph(html.escape(title), heading),
        Paragraph(html.escape(period_label), body),
        Spacer(1, 4 * mm),
    ]
    summary_rows = [
        ["Requests", "Model calls", "Total tokens", "Estimated cost (USD)", "Usage coverage", "Pricing coverage"],
        [
            int(overview.get("requests") or 0),
            int(overview.get("model_calls") or 0),
            int(overview.get("total_tokens") or 0),
            llm_cost_display,
            f"{float(overview.get('usage_coverage_percent') or 0):.2f}%",
            f"{float(overview.get('pricing_coverage_percent') or 0):.2f}%",
        ],
    ]
    summary = Table(summary_rows, repeatRows=1, hAlign="LEFT")
    summary.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#4472C4")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, -1), font_name),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#B7C9DD")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F5F8FC")]),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.extend([summary, Spacer(1, 5 * mm)])
    if int(overview.get("documents") or 0):
        document_rows = [
            ["Documents", "Processed pages", "Processing seconds"],
            [
                int(overview.get("documents") or 0),
                int(overview.get("processed_pages") or 0),
                f"{float(overview.get('processing_duration_ms') or 0) / 1000:,.2f}",
            ],
        ]
        document_summary = Table(document_rows, repeatRows=1, hAlign="LEFT")
        document_summary.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#4472C4")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, -1), font_name),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#B7C9DD")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F5F8FC")]),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
        ]))
        story.extend([document_summary, Spacer(1, 5 * mm)])
    audio_successes = int(overview.get("audio_successful_requests") or 0)
    audio_cost_display = (
        "Unpriced"
        if audio_successes
        and int(overview.get("unpriced_audio_requests") or 0) >= audio_successes
        else f"${float(overview.get('audio_estimated_cost_usd') or 0):,.6f}"
    )
    audio_rows = [
        [
            "Audio requests",
            "Failures",
            "Measured minutes",
            "Billed minutes",
            "Duration coverage",
            "Audio cost (USD)",
        ],
        [
            int(overview.get("audio_requests") or 0),
            int(overview.get("audio_failed_requests") or 0),
            f"{float(overview.get('transcription_seconds') or 0) / 60:,.2f}",
            f"{float(overview.get('billed_transcription_seconds') or 0) / 60:,.2f}",
            f"{float(overview.get('duration_coverage_percent') or 0):.2f}%",
            audio_cost_display,
        ],
    ]
    audio_summary = Table(audio_rows, repeatRows=1, hAlign="LEFT")
    audio_summary.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#4472C4")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, -1), font_name),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#B7C9DD")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F5F8FC")]),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.extend([audio_summary, Spacer(1, 5 * mm)])
    for kind, label in (("teams", "Teams — estimated allocation"), ("modes", "Agent modes"), ("routes", "LLM routes"), ("models", "Models")):
        rows = (analytics.get("breakdowns") or {}).get(kind) or []
        story.append(Paragraph(label, ParagraphStyle("Section", parent=body, fontSize=11, leading=14, textColor=colors.HexColor("#1F4E78"))))
        table_rows = [["Name", "Requests", "Model calls", "Tokens", "Estimated cost", "Usage", "Priced"]]
        for row in rows[:10]:
            table_rows.append([
                Paragraph(html.escape(str(row.get("label") or "Unknown")), body),
                int(row.get("requests") or 0),
                int(row.get("model_calls") or 0),
                int(row.get("total_tokens") or 0),
                (
                    "Unpriced"
                    if int(row.get("model_calls") or 0)
                    and int(row.get("priced_model_calls") or 0) == 0
                    else f"${float(row.get('estimated_cost_usd') or 0):,.6f}"
                ),
                f"{float(row.get('usage_coverage_percent') or 0):.2f}%",
                f"{float(row.get('pricing_coverage_percent') or 0):.2f}%",
            ])
        table = Table(table_rows, colWidths=[78 * mm, 24 * mm, 24 * mm, 32 * mm, 32 * mm, 24 * mm, 24 * mm], repeatRows=1, hAlign="LEFT")
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#D9EAF7")),
            ("FONTNAME", (0, 0), (-1, -1), font_name),
            ("FONTSIZE", (0, 0), (-1, -1), 7.5),
            ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
            ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#C9D3DD")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ]))
        story.extend([table, Spacer(1, 4 * mm)])
    story.append(Paragraph(
        "Unpriced means no matching rate was available; it does not mean the service was free. Estimated costs use the effective versioned Price Catalog and are not provider invoices or closed chargeback amounts. No prompts, responses, transcripts, tool output, or credentials are included.",
        body,
    ))
    document.build(story)
    return output.getvalue()


def audio_usage_csv(query: dict[str, Any]) -> str:
    output = io.StringIO()
    fields = [
        "timestamp", "usage_event_id", "operation", "team_id", "team_name",
        "user_id", "user_name", "agent_id", "agent_name", "profile_id",
        "profile_name", "provider", "route_type", "gateway_adapter", "model",
        "status", "error_code", "audio_seconds", "measured_seconds",
        "provider_reported_seconds", "billed_seconds", "duration_source",
        "billing_duration_source", "characters",
        "input_bytes", "output_bytes", "latency_ms", "pricing_status",
        "estimated_cost_usd", "pricing_basis", "unit_price", "currency",
    ]
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    for record in audio_collection.find(query).sort("create_at", 1):
        user = record.get("user") if isinstance(record.get("user"), dict) else {}
        team = record.get("team") if isinstance(record.get("team"), dict) else {}
        agent = record.get("agent") if isinstance(record.get("agent"), dict) else {}
        profile = record.get("profile") if isinstance(record.get("profile"), dict) else {}
        pricing = record.get("pricing") if isinstance(record.get("pricing"), dict) else {}
        cost = pricing.get("estimated_cost_usd")
        writer.writerow({key: _csv_value(value) for key, value in {
            "timestamp": record.get("create_at"),
            "usage_event_id": record.get("_id"),
            "operation": record.get("operation"),
            "team_id": team.get("_id"),
            "team_name": team.get("name"),
            "user_id": user.get("_id"),
            "user_name": user.get("name"),
            "agent_id": agent.get("_id"),
            "agent_name": agent.get("name"),
            "profile_id": profile.get("_id"),
            "profile_name": profile.get("name"),
            "provider": record.get("provider"),
            "route_type": record.get("route_type"),
            "gateway_adapter": record.get("gateway_adapter"),
            "model": record.get("model"),
            "status": record.get("status") or "success",
            "error_code": record.get("error_code"),
            "audio_seconds": record.get("audio_seconds"),
            "measured_seconds": record.get("measured_seconds"),
            "provider_reported_seconds": record.get("provider_reported_seconds"),
            "billed_seconds": record.get("billed_seconds"),
            "duration_source": record.get("duration_source"),
            "billing_duration_source": record.get("billing_duration_source"),
            "characters": record.get("characters"),
            "input_bytes": record.get("input_bytes"),
            "output_bytes": record.get("output_bytes"),
            "latency_ms": record.get("latency_ms"),
            "pricing_status": "priced" if cost is not None else "unpriced",
            "estimated_cost_usd": cost,
            "pricing_basis": pricing.get("basis"),
            "unit_price": pricing.get("unit_price"),
            "currency": pricing.get("currency"),
        }.items()})
    return output.getvalue()


def document_usage_csv(query: dict[str, Any]) -> str:
    output = io.StringIO()
    fields = [
        "timestamp",
        "usage_event_id",
        "team_id",
        "team_name",
        "user_id",
        "user_name",
        "scope",
        "provider",
        "profile_id",
        "profile_name",
        "file_type",
        "processed_pages",
        "processing_duration_ms",
        "status",
    ]
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    for record in _document_records_for_query(query):
        team = record.get("team")
        user = record.get("user")
        team_id, team_name = _id_and_name(team)
        if not team_id and isinstance(team, str):
            team_id = team
        user_id, user_name = _id_and_name(user)
        if not user_name and isinstance(user, str):
            user_name = user
        row = {
            "timestamp": record.get("create_at"),
            "usage_event_id": record.get("_id"),
            "team_id": team_id,
            "team_name": team_name,
            "user_id": user_id,
            "user_name": user_name,
            "scope": record.get("scope") or record.get("upload_type") or "legacy",
            "provider": record.get("provider_name") or "Azure Document Intelligence",
            "profile_id": record.get("profile_id"),
            "profile_name": record.get("profile_name"),
            "file_type": str(record.get("file_type") or "").lower().lstrip("."),
            "processed_pages": record.get("page_count", record.get("ocr_pages")),
            "processing_duration_ms": record.get("duration_ms"),
            "status": record.get("status") or "completed",
        }
        writer.writerow({key: _csv_value(value) for key, value in row.items()})
    return output.getvalue()
