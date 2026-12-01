"""Canonical commercial feature entitlements.

The signed license remains the source of truth.  This registry gives product
code stable keys and user-facing labels instead of scattering string literals
through routes and Portal components.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True)
class ProductFeature:
    key: str
    label: str
    description: str


PRODUCT_FEATURES = (
    ProductFeature("runtime.builtin", "Built-in AI providers", "Direct managed cloud or OpenAI-compatible model connections."),
    ProductFeature("runtime.enterprise_gateway", "Enterprise AI Gateway", "Governed routing through MuleSoft or another external AI gateway."),
    ProductFeature("runtime.private_ai", "Private AI infrastructure", "GPUStack model, worker, deployment, and operations management."),
    ProductFeature("agents.agentic", "Agentic Agents", "Tool-enabled multi-step Agents and workflows."),
    ProductFeature("integrations.enterprise", "Enterprise Integrations", "Database, REST, Mail, Business Document, and Messaging tools."),
    ProductFeature("integrations.mcp", "MCP", "Managed MCP connections and Agent MCP tools."),
    ProductFeature("multimodal.audio", "Audio", "Speech-to-text, text-to-speech, and Audio usage reporting."),
    ProductFeature("documents.advanced", "Advanced document processing", "Managed OCR and document-processing providers."),
    ProductFeature("analytics.chargeback", "Cost and chargeback", "Cost allocation, scheduled reports, alerts, and exports."),
    ProductFeature("agents.api_access", "Agent API access", "Governed API keys and external Agent invocation."),
    ProductFeature("agents.catalog", "Agent Catalog", "Catalog publishing, installation, upgrade, and rollback governance."),
    ProductFeature("channels.external_customer", "External customer channels", "Customer-facing Agent channels and publication controls."),
)

PRODUCT_FEATURE_BY_KEY: Mapping[str, ProductFeature] = MappingProxyType(
    {feature.key: feature for feature in PRODUCT_FEATURES}
)


def effective_feature_access(
    *, source: str, status: str, claimed_features: Mapping[str, bool] | None = None
) -> dict[str, bool]:
    """Return the complete canonical feature map for a license evaluation.

    Existing unlicensed installations and the Trial remain non-blocking while
    commercial signed licenses are authoritative.  Missing commercial claims
    fail closed, which also makes issuer typos visible during acceptance.
    """

    if source in {"none", "trial"}:
        return {feature.key: True for feature in PRODUCT_FEATURES}
    if source != "license" or status not in {"active", "grace"}:
        return {feature.key: False for feature in PRODUCT_FEATURES}
    claims = claimed_features or {}
    # Schema-v1 licenses issued before the canonical registry used short keys
    # such as ``mcp`` and ``ocr``. Keep those installations non-blocking until
    # they are renewed; a license containing any canonical key opts into the
    # new fail-closed feature contract.
    if not any(key in PRODUCT_FEATURE_BY_KEY for key in claims):
        return {feature.key: True for feature in PRODUCT_FEATURES}
    return {feature.key: claims.get(feature.key) is True for feature in PRODUCT_FEATURES}


def serialize_feature_catalog() -> list[dict[str, str]]:
    return [
        {"key": feature.key, "label": feature.label, "description": feature.description}
        for feature in PRODUCT_FEATURES
    ]
