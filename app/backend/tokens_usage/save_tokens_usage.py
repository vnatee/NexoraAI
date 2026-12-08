import json
import re
import uuid
from collections import defaultdict
from datetime import datetime, timezone

from mongo_table_connecters.mongo_connector import get_database
from mongo_table_connecters.teams import get_team_by_id
from mongo_table_connecters.usage_pricing import estimate_call_cost
from mongo_table_connecters.users import get_user_by_ad_email

db = get_database()
usage_collection = db["users_usage"]
group_collection = db["groups"]
user_collection = db["users"]


def ensure_usage_event_indexes() -> None:
    usage_collection.create_index(
        [("delete_at", 1), ("create_at", -1)], name="usage_reporting_period"
    )
    usage_collection.create_index(
        [("group._id", 1), ("create_at", -1)], name="usage_team_period"
    )
    usage_collection.create_index(
        [("user._id", 1), ("create_at", -1)], name="usage_user_period"
    )
    usage_collection.create_index(
        [
            ("metadata.route_type", 1),
            ("metadata.request_mode", 1),
            ("create_at", -1),
        ],
        name="usage_route_mode_period",
    )
    usage_collection.create_index(
        [("metadata.workspace_run_id", 1), ("create_at", -1)],
        name="usage_workspace_run_period",
    )
    usage_collection.create_index("model_calls.call_id", name="usage_model_call_id")

def is_citation_valid(citation_candidate: str) -> bool:
    regex = re.compile(
        r'^(?:[^\/#?]+\.[^\/\s#?]+|.+\/[^\/#?]+(?:\.[^\/\s#?]+)?\/?)(?:\?\S*)?(?:#\S*)?$',
        re.UNICODE
    )
    
    if not regex.match(citation_candidate):
        return False
    return True

def iter_events_from_response_text(data_str: str):
    s = data_str.strip()
    for line in s.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("data:"):
            line = line[5:].strip()
            if line == "[DONE]":
                break
        if not line or line == "[DONE]":
            continue
        try:
            yield json.loads(line)
        except json.JSONDecodeError:
            # ข้ามบรรทัดที่ไม่ใช่ JSON สมบูรณ์
            continue

def extract_token_usage(obj: dict):
    per_stage = []
    totals = defaultdict(int)

    ctx = obj.get("context", {})
    thoughts = ctx.get("thoughts", []) or []

    for th in thoughts:
        title = th.get("title")
        props = th.get("props") or {}
        detailed_calls = props.get("model_calls")
        if isinstance(detailed_calls, list) and detailed_calls:
            for index, call in enumerate(detailed_calls):
                if not isinstance(call, dict):
                    continue
                prompt = int(call.get("prompt_tokens") or 0)
                completion = int(call.get("completion_tokens") or 0)
                reasoning = int(call.get("reasoning_tokens") or 0)
                cached_input = min(prompt, int(call.get("cached_input_tokens") or 0))
                total = int(call.get("total_tokens") or (prompt + completion))
                per_stage.append(
                    {
                        "title": call.get("title") or f"{title or 'Model call'} {index + 1}",
                        "model": call.get("model") or props.get("model"),
                        "deployment": call.get("deployment") or props.get("deployment"),
                        "prompt_tokens": prompt,
                        "cached_input_tokens": cached_input,
                        "completion_tokens": completion,
                        "reasoning_tokens": reasoning,
                        "total_tokens": total,
                    }
                )
                totals["prompt_tokens_sum"] += prompt
                totals["completion_tokens_sum"] += completion
                totals["reasoning_tokens_sum"] += reasoning
                totals["total_tokens_sum"] += total
            continue
        tu = props.get("token_usage")
        if not tu:
            continue
        # บางระบบไม่มี reasoning_tokens
        prompt = int(tu.get("prompt_tokens", 0) or 0)
        completion = int(tu.get("completion_tokens", 0) or 0)
        reasoning = int(tu.get("reasoning_tokens", 0) or 0)
        prompt_details = tu.get("prompt_tokens_details") if isinstance(tu.get("prompt_tokens_details"), dict) else {}
        cached_input = int(tu.get("cached_input_tokens", prompt_details.get("cached_tokens", 0)) or 0)
        # Provider semantics: cached input is a subset of prompt tokens and
        # reasoning is normally a subset of completion tokens. Neither is an
        # additional amount when total_tokens is unavailable.
        total = int(tu.get("total_tokens") or (prompt + completion))

        per_stage.append({
            "title": title,
            "model": props.get("model"),
            "deployment": props.get("deployment"),
            "prompt_tokens": prompt,
            "cached_input_tokens": cached_input,
            "completion_tokens": completion,
            "reasoning_tokens": reasoning,
            "total_tokens": total,
        })

        totals["prompt_tokens_sum"] += prompt
        totals["completion_tokens_sum"] += completion
        totals["reasoning_tokens_sum"] += reasoning
        totals["total_tokens_sum"] += total

    return per_stage, dict(totals)

def summarize_turn(data_str: str):
    per_stage_all = []
    sums = defaultdict(int)
    session_state = None
    gpt_response_text = ""
    for event in iter_events_from_response_text(data_str):
        if session_state is None:
            session_state = event.get("session_state")
        if "delta" in event and "context" not in event:
            gpt_response_text = f"{gpt_response_text}{event['delta']['content']}"
        per_stage, totals = extract_token_usage(event)
        per_stage_all.extend(per_stage)
        for k, v in totals.items():
            sums[k] += v
    matches = re.findall(r"\[([^\[\]]+)\]", gpt_response_text)
    seen = set()
    unique = []
    for m in matches:
        final_m = str(m)
        if "#" in final_m:
            final_m = final_m.split("#")[0]
        if final_m not in seen and is_citation_valid(final_m):
            unique.append(final_m)
            seen.add(final_m)
    result = {
        "session_state": session_state,
        "tokens_prompt_sum": sums.get("prompt_tokens_sum", 0),
        "tokens_completion_sum": sums.get("completion_tokens_sum", 0),
        "tokens_reasoning_sum": sums.get("reasoning_tokens_sum", 0),
        "tokens_total_sum": sums.get("total_tokens_sum", 0),
        "model_calls": per_stage_all,
        "files": unique
    }
    return result

def summarize_turn_for_ask(data_str: object):
    payload = data_str if isinstance(data_str, dict) else {}
    message = payload.get("message") if isinstance(payload.get("message"), dict) else {}
    gpt_response_text = str(message.get("content") or "")
    matches = re.findall(r"\[([^\[\]]+)\]", gpt_response_text)
    seen = set()
    unique = []
    for m in matches:
        final_m = str(m)
        if "#" in final_m:
            final_m = final_m.split("#")[0]
        if final_m not in seen and is_citation_valid(final_m):
            unique.append(final_m)
            seen.add(final_m)
    per_stage_all, totals = extract_token_usage(payload)
    result = {
        "tokens_prompt_sum": int(totals.get("prompt_tokens_sum") or 0),
        "tokens_completion_sum": int(totals.get("completion_tokens_sum") or 0),
        "tokens_reasoning_sum": int(totals.get("reasoning_tokens_sum") or 0),
        "tokens_total_sum": int(totals.get("total_tokens_sum") or 0),
        "model_calls": per_stage_all,
        "files": unique
    }
    return result

def insert_user_usage(
    auth_claims,
    response,
    mode="chat",
    metadata=None,
    *,
    price_profiles: list[dict] | None = None,
):
    if mode == "chat":
        tokens = summarize_turn(response)
    else:
        tokens = summarize_turn_for_ask(response)
    username = str(
        auth_claims.get("preferred_username")
        or auth_claims.get("email")
        or auth_claims.get("upn")
        or ""
    )
    application_user = get_user_by_ad_email(username) if username else None
    display_name = " ".join(
        str((application_user or {}).get(field) or "").strip()
        for field in ("first_name", "last_name")
    ).strip() or username
    team_id = str(auth_claims.get("team_id") or "").strip()
    team = get_team_by_id(team_id) if team_id else None
    metadata = metadata if isinstance(metadata, dict) else {}
    usage_event_id = str(metadata.get("usage_event_id") or uuid.uuid4())[:100]
    occurred_at = datetime.now(timezone.utc)
    source_calls = [call for call in (tokens.get("model_calls") or []) if isinstance(call, dict)]
    if not source_calls and int(tokens.get("tokens_total_sum") or 0) > 0:
        source_calls = [
            {
                "title": "Aggregated provider usage",
                "model": metadata.get("model"),
                "prompt_tokens": tokens.get("tokens_prompt_sum"),
                "completion_tokens": tokens.get("tokens_completion_sum"),
                "reasoning_tokens": tokens.get("tokens_reasoning_sum"),
                "total_tokens": tokens.get("tokens_total_sum"),
                "usage_source": "provider_aggregate",
            }
        ]
    model_calls = []
    for index, call in enumerate(source_calls):
        if not isinstance(call, dict):
            continue
        prompt_tokens = max(0, int(call.get("prompt_tokens") or 0))
        cached_input_tokens = min(
            prompt_tokens, max(0, int(call.get("cached_input_tokens") or 0))
        )
        completion_tokens = max(0, int(call.get("completion_tokens") or 0))
        reasoning_tokens = min(
            completion_tokens, max(0, int(call.get("reasoning_tokens") or 0))
        )
        provider_total = max(0, int(call.get("total_tokens") or 0))
        total_tokens = provider_total or prompt_tokens + completion_tokens
        actual_model = str(call.get("model") or metadata.get("model") or "unknown")[:200]
        normalized_call = {
            "call_id": str(
                uuid.uuid5(uuid.NAMESPACE_URL, f"nexoraai:{usage_event_id}:model-call:{index}")
            ),
            "call_index": index,
            "stage": str(call.get("title") or "")[:100],
            "model": actual_model,
            "actual_model": actual_model,
            "configured_model": str(metadata.get("model") or "unknown")[:200],
            "deployment": str(call.get("deployment") or metadata.get("deployment") or "")[:200],
            "provider": str(call.get("provider") or metadata.get("provider") or "unknown")[:100],
            "provider_id": str(call.get("provider_id") or metadata.get("provider_id") or "")[:200],
            "profile_id": str(call.get("profile_id") or metadata.get("profile_id") or "")[:100],
            "profile_name": str(call.get("profile_name") or metadata.get("profile_name") or "")[:200],
            "route_type": str(call.get("route_type") or metadata.get("route_type") or "unknown")[:50],
            "usage_status": "reported" if total_tokens > 0 else "unavailable",
            "usage_source": str(call.get("usage_source") or "provider_response")[:50],
            "prompt_tokens": prompt_tokens,
            "cached_input_tokens": cached_input_tokens,
            "billable_input_tokens": prompt_tokens - cached_input_tokens,
            "completion_tokens": completion_tokens,
            "reasoning_tokens": reasoning_tokens,
            "total_tokens": total_tokens,
            "provider_total_tokens": provider_total or None,
        }
        normalized_call["cost_snapshot"] = estimate_call_cost(
            normalized_call,
            metadata,
            occurred_at,
            profiles=price_profiles or [],
        )
        model_calls.append(normalized_call)
    normalized_prompt_total = sum(int(call["prompt_tokens"]) for call in model_calls)
    normalized_completion_total = sum(int(call["completion_tokens"]) for call in model_calls)
    normalized_reasoning_total = sum(int(call["reasoning_tokens"]) for call in model_calls)
    normalized_total = sum(int(call["total_tokens"]) for call in model_calls)
    priced_calls = sum(
        1
        for call in model_calls
        if (call.get("cost_snapshot") or {}).get("estimated_cost_usd") is not None
    )
    usage_data = {
        "_id": usage_event_id,
        "schema_version": 4,
        "create_at": occurred_at,
        "update_at": occurred_at,
        "delete_at": None,
        "user": {
            "_id": str(auth_claims.get("application_user_id") or (application_user or {}).get("_id") or ""),
            "name": display_name,
        },
        "group": (
            {"_id": team_id, "name": str(team.get("name") or team_id)}
            if team
            else None
        ),
        "tokens_prompt_sum": normalized_prompt_total,
        "tokens_completion_sum": normalized_completion_total,
        "tokens_reasoning_sum": normalized_reasoning_total,
        "tokens_total_sum": normalized_total,
        "reference_files": tokens["files"],
        "model_calls": model_calls,
        "metering": {
            "model_call_count": len(model_calls),
            "reported_call_count": sum(
                1 for call in model_calls if call.get("usage_status") == "reported"
            ),
            "unavailable_call_count": sum(
                1 for call in model_calls if call.get("usage_status") == "unavailable"
            ),
            "priced_call_count": priced_calls,
            "unpriced_call_count": len(model_calls) - priced_calls,
            "token_semantics": "prompt_includes_cached;completion_includes_reasoning",
        },
        "metadata": {
            "agent_id": str(metadata.get("agent_id") or "")[:100],
            "logical_agent_id": str(
                metadata.get("logical_agent_id") or metadata.get("agent_id") or ""
            )[:100],
            "agent_name": str(metadata.get("agent_name") or "")[:200],
            "provider": str(metadata.get("provider") or "unknown")[:100],
            "model": str(metadata.get("model") or "unknown")[:200],
            "deployment": str(metadata.get("deployment") or "")[:200],
            "profile_id": str(metadata.get("profile_id") or "")[:100],
            "profile_name": str(metadata.get("profile_name") or "")[:200],
            "route_type": str(metadata.get("route_type") or "unknown")[:50],
            "agent_mode": str(metadata.get("agent_mode") or "knowledge")[:50],
            "request_mode": str(metadata.get("workload") or mode or "chat")[:20],
            "workload": str(metadata.get("workload") or mode or "chat")[:20],
            "usage_event_id": usage_event_id,
            "workspace_run_id": str(metadata.get("workspace_run_id") or "")[:100],
            "workflow_task_id": str(metadata.get("workflow_task_id") or "")[:100],
            "workflow_type": str(metadata.get("workflow_type") or "")[:100],
        },
    }
    result = usage_collection.update_one(
        {"_id": usage_event_id},
        {"$setOnInsert": usage_data},
        upsert=True,
    )
    return {
        "usage_event_id": usage_event_id,
        "tokens_total": normalized_total,
        # PyMongo exposes upserted_id, while some Mongo-compatible backends and
        # test adapters return a reduced result object (or no result) even
        # after accepting the write. Persistence must not fail after the
        # durable update solely because that optional acknowledgement field is
        # unavailable.
        "inserted": getattr(result, "upserted_id", None) is not None,
    }
