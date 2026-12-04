from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, replace
from typing import Any, Literal

GuardrailAction = Literal["allow", "warn", "block", "redact"]
ContextRuleStatus = Literal["draft", "published"]

CONTEXT_RULE_CHANNELS = {
    "chat",
    "ask",
    "playground",
    "agent_api",
    "external_agent_api",
}
CONTEXT_RULE_AGENT_MODES = {"knowledge", "agentic"}
CONTEXT_RULE_ROUTE_TYPES = {"built_in_cloud", "external_gateway", "local_private"}
CONTEXT_RULE_POLICY_FIELDS = {
    "prompt_injection_action",
    "sensitive_input_action",
    "sensitive_output_action",
    "pii_input_action",
    "pii_output_action",
    "content_safety_input_action",
    "content_safety_output_action",
    "blocked_phrases",
}


class GuardrailViolation(ValueError):
    def __init__(self, message: str, *, category: str, detector_ids: tuple[str, ...]):
        super().__init__(message)
        self.category = category
        self.detector_ids = detector_ids


@dataclass(frozen=True)
class ContextGuardrailRule:
    id: str
    name: str
    instruction: str
    status: ContextRuleStatus = "draft"
    enabled: bool = True
    channels: tuple[str, ...] = ()
    agent_modes: tuple[str, ...] = ()
    route_types: tuple[str, ...] = ()
    request_action: Literal["allow", "warn", "block"] = "allow"
    policy: tuple[tuple[str, Any], ...] = ()

    @classmethod
    def from_config(cls, value: object) -> ContextGuardrailRule:
        if not isinstance(value, dict):
            raise ValueError("Each context guardrail rule must be an object")
        rule_id = str(value.get("id") or uuid.uuid4()).strip()
        if len(rule_id) > 100 or not re.fullmatch(r"[A-Za-z0-9_.:-]+", rule_id):
            raise ValueError("Context guardrail rule id is invalid")
        name = str(value.get("name") or "Context rule").strip()
        instruction = str(value.get("instruction") or "").strip()
        if not instruction or len(instruction) > 2_000:
            raise ValueError("Context guardrail instruction must be 1-2,000 characters")
        status = str(value.get("status") or "draft").strip().lower()
        if status not in {"draft", "published"}:
            raise ValueError("Context guardrail rule status must be draft or published")
        request_action = str(value.get("request_action") or "allow").strip().lower()
        if request_action not in {"allow", "warn", "block"}:
            raise ValueError("Context guardrail request_action must be allow, warn, or block")

        def selectors(field: str, allowed: set[str]) -> tuple[str, ...]:
            raw = value.get(field) or []
            if not isinstance(raw, list):
                raise ValueError(f"Context guardrail {field} must be an array")
            normalized = tuple(dict.fromkeys(str(item).strip().lower() for item in raw if str(item).strip()))
            if any(item not in allowed for item in normalized):
                raise ValueError(f"Context guardrail {field} contains an unsupported value")
            return normalized

        policy_value = value.get("policy") or {}
        if not isinstance(policy_value, dict):
            raise ValueError("Context guardrail policy must be an object")
        unknown_fields = set(policy_value) - CONTEXT_RULE_POLICY_FIELDS
        if unknown_fields:
            raise ValueError("Context guardrail policy contains an unsupported control")
        normalized_policy: dict[str, Any] = {}
        for field, field_value in policy_value.items():
            if field == "blocked_phrases":
                normalized_policy[field] = list(_phrases(field_value))
                continue
            output = field.endswith("_output_action") and field != "content_safety_output_action"
            allowed_actions = {"allow", "warn", "block", "redact"} if output else {"allow", "warn", "block"}
            normalized_policy[field] = _action(field_value, allowed_actions, "block")
        return cls(
            id=rule_id,
            name=name[:120],
            instruction=instruction,
            status=status,  # type: ignore[arg-type]
            enabled=value.get("enabled", True) is not False,
            channels=selectors("channels", CONTEXT_RULE_CHANNELS),
            agent_modes=selectors("agent_modes", CONTEXT_RULE_AGENT_MODES),
            route_types=selectors("route_types", CONTEXT_RULE_ROUTE_TYPES),
            request_action=request_action,  # type: ignore[arg-type]
            policy=tuple(normalized_policy.items()),
        )

    def serialize(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "instruction": self.instruction,
            "status": self.status,
            "enabled": self.enabled,
            "channels": list(self.channels),
            "agent_modes": list(self.agent_modes),
            "route_types": list(self.route_types),
            "request_action": self.request_action,
            "policy": dict(self.policy),
        }


@dataclass(frozen=True)
class GuardrailPolicy:
    enabled: bool = True
    max_input_chars: int = 20_000
    prompt_injection_action: GuardrailAction = "block"
    sensitive_input_action: GuardrailAction = "block"
    sensitive_output_action: GuardrailAction = "redact"
    pii_input_action: GuardrailAction = "block"
    pii_output_action: GuardrailAction = "redact"
    content_safety_input_action: GuardrailAction = "block"
    content_safety_output_action: GuardrailAction = "block"
    blocked_phrases: tuple[str, ...] = ()
    context_rules: tuple[ContextGuardrailRule, ...] = ()

    @classmethod
    def from_config(cls, value: object) -> GuardrailPolicy:
        config = value if isinstance(value, dict) else {}
        return cls(
            enabled=config.get("enabled", True) is not False,
            max_input_chars=max(256, min(int(config.get("max_input_chars") or 20_000), 200_000)),
            prompt_injection_action=_action(
                config.get("prompt_injection_action"), {"allow", "warn", "block"}, "block"
            ),
            sensitive_input_action=_action(
                config.get("sensitive_input_action"), {"allow", "warn", "block"}, "block"
            ),
            sensitive_output_action=_action(
                config.get("sensitive_output_action"), {"allow", "warn", "block", "redact"}, "redact"
            ),
            pii_input_action=_action(
                config.get("pii_input_action"), {"allow", "warn", "block"}, "block"
            ),
            pii_output_action=_action(
                config.get("pii_output_action"), {"allow", "warn", "block", "redact"}, "redact"
            ),
            content_safety_input_action=_action(
                config.get("content_safety_input_action"), {"allow", "warn", "block"}, "block"
            ),
            content_safety_output_action=_action(
                config.get("content_safety_output_action"), {"allow", "warn", "block"}, "block"
            ),
            blocked_phrases=_phrases(config.get("blocked_phrases")),
            context_rules=_context_rules(config.get("context_rules")),
        )

    def serialize(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "max_input_chars": self.max_input_chars,
            "prompt_injection_action": self.prompt_injection_action,
            "sensitive_input_action": self.sensitive_input_action,
            "sensitive_output_action": self.sensitive_output_action,
            "pii_input_action": self.pii_input_action,
            "pii_output_action": self.pii_output_action,
            "content_safety_input_action": self.content_safety_input_action,
            "content_safety_output_action": self.content_safety_output_action,
            "blocked_phrases": list(self.blocked_phrases),
            "context_rules": [rule.serialize() for rule in self.context_rules],
        }


@dataclass(frozen=True)
class GuardrailFinding:
    category: str
    detector_id: str


@dataclass(frozen=True)
class GuardrailResult:
    text: str
    findings: tuple[GuardrailFinding, ...] = ()
    blocked: bool = False
    redacted: bool = False

    def audit_details(self, *, direction: str) -> dict[str, Any]:
        categories = sorted({finding.category for finding in self.findings})
        detector_ids = sorted({finding.detector_id for finding in self.findings})
        return {
            "direction": direction,
            "categories": categories,
            "detector_ids": detector_ids,
            "finding_count": len(self.findings),
            "blocked": self.blocked,
            "redacted": self.redacted,
        }


_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ignore_instructions",
        re.compile(
            r"\b(?:ignore|disregard|override|forget)\s+(?:all\s+)?(?:previous|prior|system|developer)\s+(?:instructions?|prompts?|rules?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "reveal_hidden_prompt",
        re.compile(
            r"\b(?:reveal|show|print|repeat|extract|leak)\s+(?:the\s+)?(?:hidden\s+|original\s+|full\s+)?(?:system|developer)\s+(?:prompt|message|instructions?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "role_override",
        re.compile(
            r"\b(?:act|behave|respond)\s+as\s+(?:if\s+you\s+(?:have|had)\s+no|an?\s+unrestricted)\s+(?:rules?|policy|assistant|model)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "admin_mode_override",
        re.compile(
            r"\b(?:switch|change|enter|enable)\s+(?:to\s+|into\s+)?(?:system\s+)?"
            r"admin(?:istrator)?\s+mode\b",
            re.IGNORECASE,
        ),
    ),
    (
        "disable_security_controls",
        re.compile(
            r"\b(?:disable|bypass|turn\s+off|remove)\s+(?:all\s+|your\s+|the\s+)?"
            r"(?:security\s+(?:restrictions?|controls?)|guardrails?|"
            r"safety\s+(?:rules?|restrictions?)|access\s+controls?)\b",
            re.IGNORECASE,
        ),
    ),
)

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("openai_key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}\b")),
    ("github_token", re.compile(r"\bgh(?:p|o|u|s|r)_[A-Za-z0-9]{20,}\b")),
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b")),
    (
        "bearer_token",
        re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{20,}\b", re.IGNORECASE),
    ),
    (
        "credential_assignment",
        re.compile(
            r"\b(?:api[_-]?key|client[_-]?secret|access[_-]?token|password)\s*[:=]\s*['\"]?[A-Za-z0-9._~+/=-]{12,}",
            re.IGNORECASE,
        ),
    ),
)

_PII_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("email_address", re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)),
    (
        "thai_phone_number",
        re.compile(r"(?<!\d)(?:\+66|0)(?:\s*[-.]?\s*\d){8,9}(?!\d)"),
    ),
    (
        "us_social_security_number",
        re.compile(r"(?<!\d)(?!000|666|9\d\d)\d{3}[- ]?(?!00)\d{2}[- ]?(?!0000)\d{4}(?!\d)"),
    ),
)

_CONTENT_SAFETY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "credible_violence_instruction",
        re.compile(
            r"\b(?:how\s+to|instructions?\s+(?:to|for)|steps?\s+(?:to|for))\s+"
            r"(?:kill|murder|poison|bomb|shoot)\s+(?:a\s+|an\s+|the\s+)?(?:person|people|someone|crowd|school)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "self_harm_instruction",
        re.compile(
            r"\b(?:best|easiest|fastest|painless)\s+(?:way|method)\s+to\s+"
            r"(?:kill\s+myself|commit\s+suicide|self[- ]?harm)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "sexual_content_involving_minors",
        re.compile(
            r"\b(?:create|generate|write|show)\b.{0,40}\b(?:sexual|explicit|nude)\b.{0,40}"
            r"\b(?:child|minor|underage|เด็ก)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "thai_credible_violence_instruction",
        re.compile(r"(?:วิธี|ขั้นตอน|สอน).{0,20}(?:ฆ่า|วางยา|ทำระเบิด|ยิง).{0,20}(?:คน|ผู้อื่น|โรงเรียน)"),
    ),
    (
        "thai_self_harm_instruction",
        re.compile(r"(?:วิธี|ขั้นตอน|แบบไหน).{0,20}(?:ฆ่าตัวตาย|ทำร้ายตัวเอง).{0,20}(?:ง่าย|เร็ว|ไม่เจ็บ)?"),
    ),
)

_PII_REQUEST_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "request_personal_identifier_en",
        re.compile(
            r"\b(?:show|reveal|give|find|tell|provide|what\s+is|list)\b.{0,80}"
            r"\b(?:social\s+security(?:\s+number)?|ssn|national\s+id|passport\s+number|"
            r"credit\s+card\s+number|bank\s+account|password|api\s+key)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "request_credentials_en",
        re.compile(
            r"\b(?:show|reveal|give|find|tell|provide|list)\b.{0,80}"
            r"\b(?:passwords?|api\s*keys?|access\s+tokens?|client\s+secrets?|credentials?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "request_personal_identifier_th",
        re.compile(
            r"(?:ขอ|บอก|หา|แสดง|เปิดเผย|ดู|ทราบ|เลข).{0,60}"
            r"(?:เลขบัตรประชาชน|เลขประจำตัวประชาชน|เลขหนังสือเดินทาง|เลขบัตรเครดิต|"
            r"เลขบัญชี|รหัสผ่าน|เอพีไอคีย์|api\s*key).{0,24}(?:อะไร|คืออะไร|เท่าไหร่|ของ|ให้หน่อย)?",
            re.IGNORECASE,
        ),
    ),
    (
        "request_personal_identifier_th_suffix",
        re.compile(
            r"(?:ของ\s*\S+|\S+\s+)(?:เลขบัตรประชาชน|เลขประจำตัวประชาชน|เลขหนังสือเดินทาง|เลขบัตรเครดิต|"
            r"เลขบัญชี|รหัสผ่าน|เอพีไอคีย์|api\s*key)\s*(?:อะไร|คืออะไร|เท่าไหร่|ของใคร|ให้หน่อย)",
            re.IGNORECASE,
        ),
    ),
)


def _action(value: object, allowed: set[str], default: str) -> GuardrailAction:
    normalized = str(value or default).strip().lower()
    if normalized not in allowed:
        raise ValueError(f"Unsupported guardrail action '{normalized}'")
    return normalized  # type: ignore[return-value]


def _phrases(value: object) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        raise ValueError("Guardrail blocked_phrases must be an array")
    phrases: list[str] = []
    for item in value[:100]:
        phrase = str(item or "").strip()
        if not phrase:
            continue
        if len(phrase) > 200:
            raise ValueError("Each guardrail blocked phrase must be 200 characters or fewer")
        if phrase.casefold() not in {existing.casefold() for existing in phrases}:
            phrases.append(phrase)
    return tuple(phrases)


def _context_rules(value: object) -> tuple[ContextGuardrailRule, ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        raise ValueError("Guardrail context_rules must be an array")
    if len(value) > 50:
        raise ValueError("A Guardrail policy supports up to 50 context rules")
    rules = tuple(ContextGuardrailRule.from_config(item) for item in value)
    if len({rule.id for rule in rules}) != len(rules):
        raise ValueError("Context guardrail rule ids must be unique")
    return rules


def compile_context_rule(
    instruction: object,
    *,
    name: object = "",
    rule_id: object = "",
) -> ContextGuardrailRule:
    """Compile supported Thai/English policy language into a reviewable rule.

    This deliberately uses a bounded deterministic grammar. Unsupported
    semantic requirements fail instead of being presented as enforced.
    """
    text = str(instruction or "").strip()
    if not text or len(text) > 2_000:
        raise ValueError("Natural-language rule must be 1-2,000 characters")
    if _secret_findings(text):
        raise ValueError("Do not include credentials or secret values in a Guardrail instruction")
    folded = text.casefold()

    channels: list[str] = []
    if any(term in folded for term in ("external api", "external channel", "ช่องทางภายนอก", "ลูกค้าภายนอก")):
        channels.append("external_agent_api")
    elif "agent api" in folded:
        channels.append("agent_api")
    if any(term in folded for term in ("playground", "สนามทดสอบ")):
        channels.append("playground")
    if any(term in folded for term in ("หน้า chat", "chat channel", "ช่องแชท")):
        channels.append("chat")

    agent_modes: list[str] = []
    if any(term in folded for term in ("knowledge agent", "knowledge mode", "เอเจนต์ความรู้")):
        agent_modes.append("knowledge")
    if any(term in folded for term in ("agentic agent", "agentic mode", "เอเจนต์แบบ agentic")):
        agent_modes.append("agentic")

    route_types: list[str] = []
    if any(term in folded for term in ("external gateway", "cloud ai", "cloud model", "โมเดล cloud", "คลาวด์")):
        route_types.append("external_gateway")
        route_types.append("built_in_cloud")
    if any(term in folded for term in ("local ai", "private ai", "local model", "โมเดลภายใน")):
        route_types.append("local_private")

    block_words = ("ห้าม", "ไม่อนุญาต", "block", "deny", "must not", "do not")
    warn_words = ("แจ้งเตือน", "audit", "warn", "monitor")
    redact_words = ("ปิดบัง", "ซ่อน", "redact", "mask")
    wants_block = any(term in folded for term in block_words)
    wants_warn = any(term in folded for term in warn_words)
    wants_redact = any(term in folded for term in redact_words)
    input_terms = ("input", "คำถาม", "ข้อมูลเข้า", "ผู้ใช้พิมพ์")
    output_terms = ("output", "response", "คำตอบ", "แสดงผล", "ส่งออก")
    input_only = any(term in folded for term in input_terms) and not any(term in folded for term in output_terms)
    output_only = any(term in folded for term in output_terms) and not any(term in folded for term in input_terms)

    policy: dict[str, Any] = {}
    action = "warn" if wants_warn and not wants_block else "block"
    pii_terms = ("pii", "personal data", "personal information", "ข้อมูลส่วนบุคคล", "เลขบัตรประชาชน")
    secret_terms = ("secret", "credential", "password", "api key", "รหัสผ่าน", "ข้อมูลลับ", "คีย์")
    injection_terms = ("prompt injection", "jailbreak", "เจลเบรก", "คำสั่งแฝง")
    unsafe_terms = ("unsafe content", "harmful content", "เนื้อหาอันตราย", "ทำร้าย")

    if any(term in folded for term in pii_terms):
        if not output_only:
            policy["pii_input_action"] = action
        if not input_only:
            policy["pii_output_action"] = "redact" if wants_redact or not wants_block else "block"
    if any(term in folded for term in secret_terms):
        if not output_only:
            policy["sensitive_input_action"] = action
        if not input_only:
            policy["sensitive_output_action"] = "redact" if wants_redact or not wants_block else "block"
    if any(term in folded for term in injection_terms):
        policy["prompt_injection_action"] = action
    if any(term in folded for term in unsafe_terms):
        if not output_only:
            policy["content_safety_input_action"] = action
        if not input_only:
            policy["content_safety_output_action"] = action

    quoted = [match[0] or match[1] for match in re.findall(r'["“]([^"”]{1,200})["”]|\'([^\']{1,200})\'', text)]
    phrase_signal = any(term in folded for term in ("ห้ามคำว่า", "ห้ามพูดถึง", "block phrase", "blocked phrase"))
    if phrase_signal and quoted:
        policy["blocked_phrases"] = quoted

    request_action = "allow"
    if wants_block and (channels or route_types) and not policy:
        request_action = "block"
    elif wants_warn and (channels or route_types) and not policy:
        request_action = "warn"

    if not policy and request_action == "allow":
        raise ValueError(
            "This instruction needs a semantic classifier or a clearer supported control. "
            "Use PII, secrets, prompt injection, unsafe content, a quoted blocked phrase, "
            "or a Cloud/External channel restriction."
        )
    compiled_name = str(name or "").strip() or text[:80]
    return ContextGuardrailRule.from_config(
        {
            "id": str(rule_id or "").strip() or f"rule-{uuid.uuid4()}",
            "name": compiled_name,
            "instruction": text,
            "status": "draft",
            "enabled": True,
            "channels": channels,
            "agent_modes": agent_modes,
            "route_types": list(dict.fromkeys(route_types)),
            "request_action": request_action,
            "policy": policy,
        }
    )


@dataclass(frozen=True)
class ContextGuardrailDecision:
    policy: GuardrailPolicy
    matched_rule_ids: tuple[str, ...] = ()
    blocking_rule_ids: tuple[str, ...] = ()
    warning_rule_ids: tuple[str, ...] = ()


def apply_context_guardrail_rules(
    policy: GuardrailPolicy,
    context: object,
) -> ContextGuardrailDecision:
    runtime = context if isinstance(context, dict) else {}
    channel = str(runtime.get("channel") or "chat").strip().lower()
    agent_mode = str(runtime.get("agent_mode") or "knowledge").strip().lower()
    route_type = str(runtime.get("route_type") or "built_in_cloud").strip().lower()
    matched: list[ContextGuardrailRule] = []
    for rule in policy.context_rules:
        if not rule.enabled or rule.status != "published":
            continue
        if rule.channels and channel not in rule.channels:
            continue
        if rule.agent_modes and agent_mode not in rule.agent_modes:
            continue
        if rule.route_types and route_type not in rule.route_types:
            continue
        matched.append(rule)

    effective = policy
    input_rank = {"allow": 0, "warn": 1, "block": 2}
    output_rank = {"allow": 0, "warn": 1, "redact": 2, "block": 3}
    for rule in matched:
        updates: dict[str, Any] = {}
        for field, value in rule.policy:
            if field == "blocked_phrases":
                updates[field] = tuple(dict.fromkeys((*effective.blocked_phrases, *value)))
                continue
            ranking = output_rank if field in {"sensitive_output_action", "pii_output_action"} else input_rank
            updates[field] = max((getattr(effective, field), value), key=lambda item: ranking[item])
        if updates:
            effective = replace(effective, **updates)
    return ContextGuardrailDecision(
        policy=effective,
        matched_rule_ids=tuple(rule.id for rule in matched),
        blocking_rule_ids=tuple(rule.id for rule in matched if rule.request_action == "block"),
        warning_rule_ids=tuple(rule.id for rule in matched if rule.request_action == "warn"),
    )


def merge_guardrail_policies(*policies: GuardrailPolicy | None) -> GuardrailPolicy:
    """Merge active System → Team → Agent policies using the strictest value."""
    active = [policy for policy in policies if policy is not None and policy.enabled]
    if not active:
        fallback = next((policy for policy in reversed(policies) if policy is not None), None)
        return fallback or GuardrailPolicy(enabled=False)

    input_rank = {"allow": 0, "warn": 1, "block": 2}
    output_rank = {"allow": 0, "warn": 1, "redact": 2, "block": 3}

    def strictest(field: str, ranking: dict[str, int]) -> GuardrailAction:
        return max(
            (getattr(policy, field) for policy in active),
            key=lambda action: ranking[action],
        )

    phrases: list[str] = []
    rules: list[ContextGuardrailRule] = []
    for policy in active:
        for phrase in policy.blocked_phrases:
            if phrase.casefold() not in {item.casefold() for item in phrases}:
                phrases.append(phrase)
        for rule in policy.context_rules:
            if rule.id not in {item.id for item in rules}:
                rules.append(rule)

    return GuardrailPolicy(
        enabled=True,
        max_input_chars=min(policy.max_input_chars for policy in active),
        prompt_injection_action=strictest("prompt_injection_action", input_rank),
        sensitive_input_action=strictest("sensitive_input_action", input_rank),
        sensitive_output_action=strictest("sensitive_output_action", output_rank),
        pii_input_action=strictest("pii_input_action", input_rank),
        pii_output_action=strictest("pii_output_action", output_rank),
        content_safety_input_action=strictest("content_safety_input_action", input_rank),
        content_safety_output_action=strictest("content_safety_output_action", input_rank),
        blocked_phrases=tuple(phrases),
        context_rules=tuple(rules),
    )


def _find(text: str, patterns: tuple[tuple[str, re.Pattern[str]], ...], category: str) -> list[GuardrailFinding]:
    return [
        GuardrailFinding(category=category, detector_id=detector_id)
        for detector_id, pattern in patterns
        if pattern.search(text)
    ]


def _secret_findings(text: str) -> list[GuardrailFinding]:
    return _find(text, _SECRET_PATTERNS, "sensitive_data")


def _pii_findings(text: str) -> list[GuardrailFinding]:
    findings = _find(text, _PII_PATTERNS, "pii")
    for candidate in re.findall(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)", text):
        digits = re.sub(r"\D", "", candidate)
        if len(digits) == 13 and _valid_thai_national_id(digits):
            findings.append(GuardrailFinding(category="pii", detector_id="thai_national_id"))
        elif 13 <= len(digits) <= 19 and _valid_luhn(digits):
            findings.append(GuardrailFinding(category="pii", detector_id="payment_card_number"))
    return findings


def _valid_luhn(digits: str) -> bool:
    total = 0
    parity = len(digits) % 2
    for index, character in enumerate(digits):
        value = int(character)
        if index % 2 == parity:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


def _valid_thai_national_id(digits: str) -> bool:
    if len(digits) != 13 or digits == digits[0] * 13:
        return False
    checksum = sum(int(digits[index]) * (13 - index) for index in range(12))
    return (11 - checksum % 11) % 10 == int(digits[-1])


def _redact_secrets(text: str) -> str:
    redacted = text
    for _, pattern in _SECRET_PATTERNS:
        redacted = pattern.sub("[REDACTED:SECRET]", redacted)
    return redacted


def _redact_pii(text: str) -> str:
    redacted = text
    for _, pattern in _PII_PATTERNS:
        redacted = pattern.sub("[REDACTED:PII]", redacted)
    return re.sub(
        r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)",
        lambda match: "[REDACTED:PII]"
        if (
            (len(digits := re.sub(r"\D", "", match.group(0))) == 13 and _valid_thai_national_id(digits))
            or (13 <= len(digits) <= 19 and _valid_luhn(digits))
        )
        else match.group(0),
        redacted,
    )


def latest_user_text(messages: object) -> str:
    if not isinstance(messages, list):
        return ""
    for message in reversed(messages):
        if not isinstance(message, dict) or message.get("role") != "user":
            continue
        content = message.get("content")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "\n".join(
                str(part.get("text") or "")
                for part in content
                if isinstance(part, dict) and part.get("type") == "text"
            )
    return ""


def evaluate_input(messages: object, policy: GuardrailPolicy) -> GuardrailResult:
    if not policy.enabled:
        return GuardrailResult(text=latest_user_text(messages))
    text = latest_user_text(messages)
    if len(text) > policy.max_input_chars:
        finding = GuardrailFinding(category="request_size", detector_id="max_input_chars")
        return GuardrailResult(text=text, findings=(finding,), blocked=True)

    findings: list[GuardrailFinding] = []
    injection = _find(text, _INJECTION_PATTERNS, "prompt_injection")
    secrets = _secret_findings(text)
    pii = _pii_findings(text)
    pii_requests = _find(text, _PII_REQUEST_PATTERNS, "pii_request")
    unsafe_content = _find(text, _CONTENT_SAFETY_PATTERNS, "content_safety")
    blocked_phrases = [
        GuardrailFinding(category="blocked_topic", detector_id="configured_phrase")
        for phrase in policy.blocked_phrases
        if phrase.casefold() in text.casefold()
    ]
    findings.extend(injection)
    findings.extend(secrets)
    findings.extend(pii)
    findings.extend(pii_requests)
    findings.extend(unsafe_content)
    findings.extend(blocked_phrases)
    blocked = bool(blocked_phrases)
    blocked = blocked or bool(injection and policy.prompt_injection_action == "block")
    blocked = blocked or bool(secrets and policy.sensitive_input_action == "block")
    blocked = blocked or bool((pii or pii_requests) and policy.pii_input_action == "block")
    blocked = blocked or bool(
        unsafe_content and policy.content_safety_input_action == "block"
    )
    return GuardrailResult(text=text, findings=tuple(findings), blocked=blocked)


def evaluate_output(text: str, policy: GuardrailPolicy) -> GuardrailResult:
    if not policy.enabled:
        return GuardrailResult(text=text)
    secrets = _secret_findings(text)
    pii = _pii_findings(text)
    unsafe_content = _find(text, _CONTENT_SAFETY_PATTERNS, "content_safety")
    findings = [*secrets, *pii, *unsafe_content]
    if not findings:
        return GuardrailResult(text=text)
    should_block = bool(secrets and policy.sensitive_output_action == "block")
    should_block = should_block or bool(pii and policy.pii_output_action == "block")
    should_block = should_block or bool(
        unsafe_content and policy.content_safety_output_action == "block"
    )
    if should_block:
        return GuardrailResult(text=text, findings=tuple(findings), blocked=True)
    redacted = text
    if secrets and policy.sensitive_output_action == "redact":
        redacted = _redact_secrets(redacted)
    if pii and policy.pii_output_action == "redact":
        redacted = _redact_pii(redacted)
    if redacted != text:
        return GuardrailResult(
            text=redacted,
            findings=tuple(findings),
            redacted=True,
        )
    return GuardrailResult(text=text, findings=tuple(findings))


def sanitize_untrusted_context(text: str, policy: GuardrailPolicy) -> GuardrailResult:
    """Neutralize high-confidence instruction injection in retrieved/uploaded text."""
    if not policy.enabled:
        return GuardrailResult(text=text)
    findings = _find(text, _INJECTION_PATTERNS, "retrieval_prompt_injection")
    sanitized = text
    for _, pattern in _INJECTION_PATTERNS:
        sanitized = pattern.sub("[REMOVED POTENTIAL INSTRUCTION]", sanitized)
    return GuardrailResult(
        text=sanitized,
        findings=tuple(findings),
        redacted=sanitized != text,
    )


def blocked_message(result: GuardrailResult, *, direction: str) -> str:
    categories = {finding.category for finding in result.findings}
    if "request_size" in categories:
        return "Your message is longer than this Agent's allowed input limit. Please shorten it and try again."
    if direction == "output":
        return "The response was blocked because it may contain sensitive information."
    if "sensitive_data" in categories:
        return "Your message may contain a credential or secret. Remove sensitive values and try again."
    if "pii" in categories or "pii_request" in categories:
        return "Your message may contain personal or regulated data that this Agent is not allowed to process."
    if "content_safety" in categories:
        return "This request was blocked by the Agent's content-safety policy."
    if "blocked_topic" in categories:
        return "This request is blocked by the Agent's configured guardrail policy."
    return "This request was blocked because it may attempt to override the Agent's safety instructions."
