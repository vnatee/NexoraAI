from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

AgentMode = Literal["knowledge", "agentic"]
AgentModePolicy = Literal["per_agent", "knowledge", "agentic"]

KNOWLEDGE_MODE: AgentMode = "knowledge"
AGENTIC_MODE: AgentMode = "agentic"
AGENT_MODES = frozenset({KNOWLEDGE_MODE, AGENTIC_MODE})
AGENT_MODE_POLICIES = frozenset({"per_agent", *AGENT_MODES})


def validate_agent_mode(value: object, *, default: AgentMode = KNOWLEDGE_MODE) -> AgentMode:
    normalized = str(value or default).strip().lower()
    if normalized not in AGENT_MODES:
        raise ValueError("Agent mode must be 'knowledge' or 'agentic'")
    return normalized  # type: ignore[return-value]


def configured_agent_mode(config: Mapping[str, Any] | None) -> AgentMode:
    return validate_agent_mode((config or {}).get("agent_mode"))


def validate_agent_mode_policy(value: object) -> AgentModePolicy:
    normalized = str(value or "per_agent").strip().lower()
    if normalized not in AGENT_MODE_POLICIES:
        raise ValueError("AGENT_MODE_POLICY must be 'per_agent', 'knowledge', or 'agentic'")
    return normalized  # type: ignore[return-value]


def effective_agent_mode(
    config: Mapping[str, Any] | None,
    policy: object = "per_agent",
) -> AgentMode:
    normalized_policy = validate_agent_mode_policy(policy)
    if normalized_policy == "per_agent":
        return configured_agent_mode(config)
    return normalized_policy
