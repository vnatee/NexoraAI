from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Any

from core.run_workspace import RunWorkspaceError, canonical_json

VISUAL_BRIEF_RENDERER_VERSION = "1"
MAX_METRICS = 8
MAX_HIGHLIGHTS = 8
MAX_SECTIONS = 12
MAX_BULLETS_PER_SECTION = 10
MAX_SOURCES = 30

_LOCALE = re.compile(r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$")
_TONES = frozenset({"neutral", "positive", "warning", "negative", "info"})
_TRENDS = frozenset({"neutral", "up", "down", "info"})
_PALETTES = {
    "insightsphere": {
        "primary": "#0b5cad",
        "accent": "#18a0fb",
        "ink": "#14213d",
        "muted": "#5f6b7a",
        "surface": "#f5f8fc",
    },
    "slate": {
        "primary": "#334155",
        "accent": "#64748b",
        "ink": "#0f172a",
        "muted": "#64748b",
        "surface": "#f8fafc",
    },
    "emerald": {
        "primary": "#047857",
        "accent": "#10b981",
        "ink": "#11342b",
        "muted": "#5c6f68",
        "surface": "#f1f8f5",
    },
}


@dataclass(frozen=True)
class VisualBrief:
    title: str
    subtitle: str
    as_of: str
    locale: str
    summary: str
    metrics: list[dict[str, str]]
    highlights: list[dict[str, str]]
    sections: list[dict[str, Any]]
    sources: list[dict[str, str]]
    disclaimer: str
    palette: str


def _text(
    value: object,
    label: str,
    *,
    maximum: int,
    required: bool = False,
) -> str:
    normalized = str(value or "").strip()
    if required and not normalized:
        raise RunWorkspaceError(f"{label} is required")
    if len(normalized) > maximum:
        raise RunWorkspaceError(f"{label} must not exceed {maximum} characters")
    return normalized


def _objects(value: object, label: str, *, maximum: int) -> list[dict[str, Any]]:
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > maximum:
        raise RunWorkspaceError(f"{label} must be a list of at most {maximum} items")
    if any(not isinstance(item, dict) for item in value):
        raise RunWorkspaceError(f"Every {label} item must be an object")
    return [dict(item) for item in value]


def _choice(value: object, label: str, choices: frozenset[str]) -> str:
    normalized = str(value or "neutral").strip().lower()
    if normalized not in choices:
        raise RunWorkspaceError(
            f"{label} must be one of: {', '.join(sorted(choices))}"
        )
    return normalized


def normalize_visual_brief(payload: object) -> VisualBrief:
    if not isinstance(payload, dict):
        raise RunWorkspaceError("Visual Brief data must be an object")
    canonical_json(payload, label="Visual Brief data")
    locale = _text(payload.get("locale") or "en", "locale", maximum=35)
    if not _LOCALE.fullmatch(locale):
        raise RunWorkspaceError("locale must be a valid language tag")
    palette = str(payload.get("palette") or "insightsphere").strip().lower()
    if palette not in _PALETTES:
        raise RunWorkspaceError(
            f"palette must be one of: {', '.join(sorted(_PALETTES))}"
        )

    metrics: list[dict[str, str]] = []
    for index, item in enumerate(
        _objects(payload.get("metrics"), "metrics", maximum=MAX_METRICS), start=1
    ):
        metrics.append(
            {
                "label": _text(
                    item.get("label"), f"metrics[{index}].label", maximum=80, required=True
                ),
                "value": _text(
                    item.get("value"), f"metrics[{index}].value", maximum=80, required=True
                ),
                "detail": _text(
                    item.get("detail"), f"metrics[{index}].detail", maximum=160
                ),
                "trend": _choice(
                    item.get("trend"), f"metrics[{index}].trend", _TRENDS
                ),
            }
        )

    highlights: list[dict[str, str]] = []
    for index, item in enumerate(
        _objects(payload.get("highlights"), "highlights", maximum=MAX_HIGHLIGHTS),
        start=1,
    ):
        highlights.append(
            {
                "title": _text(
                    item.get("title"),
                    f"highlights[{index}].title",
                    maximum=120,
                    required=True,
                ),
                "body": _text(
                    item.get("body"),
                    f"highlights[{index}].body",
                    maximum=800,
                    required=True,
                ),
                "tone": _choice(
                    item.get("tone"), f"highlights[{index}].tone", _TONES
                ),
            }
        )

    sections: list[dict[str, Any]] = []
    for index, item in enumerate(
        _objects(payload.get("sections"), "sections", maximum=MAX_SECTIONS), start=1
    ):
        raw_bullets = item.get("bullets") or []
        if not isinstance(raw_bullets, list) or len(raw_bullets) > MAX_BULLETS_PER_SECTION:
            raise RunWorkspaceError(
                f"sections[{index}].bullets must contain at most "
                f"{MAX_BULLETS_PER_SECTION} items"
            )
        bullets = [
            _text(
                bullet,
                f"sections[{index}].bullets[{bullet_index}]",
                maximum=500,
                required=True,
            )
            for bullet_index, bullet in enumerate(raw_bullets, start=1)
        ]
        body = _text(item.get("body"), f"sections[{index}].body", maximum=1600)
        if not body and not bullets:
            raise RunWorkspaceError(
                f"sections[{index}] must contain body text or at least one bullet"
            )
        sections.append(
            {
                "title": _text(
                    item.get("title"),
                    f"sections[{index}].title",
                    maximum=140,
                    required=True,
                ),
                "body": body,
                "bullets": bullets,
            }
        )

    sources: list[dict[str, str]] = []
    for index, item in enumerate(
        _objects(payload.get("sources"), "sources", maximum=MAX_SOURCES), start=1
    ):
        sources.append(
            {
                "title": _text(
                    item.get("title"),
                    f"sources[{index}].title",
                    maximum=200,
                    required=True,
                ),
                "reference": _text(
                    item.get("reference"),
                    f"sources[{index}].reference",
                    maximum=500,
                    required=True,
                ),
                "observed_at": _text(
                    item.get("observed_at"),
                    f"sources[{index}].observed_at",
                    maximum=100,
                ),
            }
        )

    return VisualBrief(
        title=_text(payload.get("title"), "title", maximum=160, required=True),
        subtitle=_text(payload.get("subtitle"), "subtitle", maximum=240),
        as_of=_text(payload.get("as_of"), "as_of", maximum=100),
        locale=locale,
        summary=_text(
            payload.get("summary"), "summary", maximum=2000, required=True
        ),
        metrics=metrics,
        highlights=highlights,
        sections=sections,
        sources=sources,
        disclaimer=_text(payload.get("disclaimer"), "disclaimer", maximum=1000),
        palette=palette,
    )


def _escape(value: object) -> str:
    return html.escape(str(value or ""), quote=True)


def _paragraphs(value: str) -> str:
    return "".join(
        f"<p>{_escape(paragraph)}</p>"
        for paragraph in value.splitlines()
        if paragraph.strip()
    )


def render_visual_brief_html(payload: object) -> bytes:
    brief = normalize_visual_brief(payload)
    colors = _PALETTES[brief.palette]
    metrics = "".join(
        "<article class=\"metric\">"
        f"<div class=\"metric-label\">{_escape(item['label'])}</div>"
        f"<div class=\"metric-value\">{_escape(item['value'])}</div>"
        f"<div class=\"metric-detail trend-{_escape(item['trend'])}\">"
        f"{_escape(item['detail'])}</div></article>"
        for item in brief.metrics
    )
    highlights = "".join(
        f"<article class=\"highlight tone-{_escape(item['tone'])}\">"
        f"<h3>{_escape(item['title'])}</h3>{_paragraphs(item['body'])}</article>"
        for item in brief.highlights
    )
    sections = "".join(
        "<section class=\"section\">"
        f"<h2>{_escape(item['title'])}</h2>"
        f"{_paragraphs(item['body'])}"
        + (
            "<ul>"
            + "".join(f"<li>{_escape(bullet)}</li>" for bullet in item["bullets"])
            + "</ul>"
            if item["bullets"]
            else ""
        )
        + "</section>"
        for item in brief.sections
    )
    sources = "".join(
        "<li>"
        f"<strong>{_escape(item['title'])}</strong>"
        f"<span>{_escape(item['reference'])}</span>"
        + (f"<time>{_escape(item['observed_at'])}</time>" if item["observed_at"] else "")
        + "</li>"
        for item in brief.sources
    )
    as_of = f"<div class=\"as-of\">As of {_escape(brief.as_of)}</div>" if brief.as_of else ""
    subtitle = f"<p class=\"subtitle\">{_escape(brief.subtitle)}</p>" if brief.subtitle else ""
    disclaimer = (
        f"<aside class=\"disclaimer\">{_paragraphs(brief.disclaimer)}</aside>"
        if brief.disclaimer
        else ""
    )
    document = f"""<!doctype html>
<html lang="{_escape(brief.locale)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:">
<title>{_escape(brief.title)}</title>
<style>
:root{{--primary:{colors['primary']};--accent:{colors['accent']};--ink:{colors['ink']};--muted:{colors['muted']};--surface:{colors['surface']};}}
*{{box-sizing:border-box}} body{{margin:0;background:#eaf0f7;color:var(--ink);font-family:Inter,"Noto Sans Thai","Noto Sans",Arial,sans-serif;line-height:1.55}}
.page{{width:min(1120px,calc(100% - 32px));margin:28px auto;background:#fff;border-radius:22px;overflow:hidden;box-shadow:0 18px 55px rgba(20,33,61,.14)}}
.hero{{padding:44px 52px;background:linear-gradient(125deg,var(--primary),var(--accent));color:#fff;position:relative}}
.eyebrow{{font-size:12px;letter-spacing:.16em;text-transform:uppercase;font-weight:700;opacity:.82}} h1{{font-size:clamp(32px,5vw,58px);line-height:1.05;margin:12px 0 14px;max-width:900px}}
.subtitle{{font-size:20px;max-width:780px;margin:0;opacity:.92}} .as-of{{margin-top:24px;font-size:13px;font-weight:600;opacity:.85}}
.content{{padding:38px 52px 48px}} .summary{{font-size:19px;padding:22px 24px;border-left:5px solid var(--accent);background:var(--surface);border-radius:0 14px 14px 0}}
.summary p,.highlight p,.section p,.disclaimer p{{margin:0 0 10px}} .summary p:last-child,.highlight p:last-child,.section p:last-child,.disclaimer p:last-child{{margin-bottom:0}}
.metrics{{display:grid;grid-template-columns:repeat(auto-fit,minmax(175px,1fr));gap:14px;margin:26px 0}} .metric{{padding:18px;border:1px solid #dbe4ef;border-radius:14px;background:#fff}}
.metric-label{{font-size:12px;color:var(--muted);font-weight:700;text-transform:uppercase;letter-spacing:.08em}} .metric-value{{font-size:28px;font-weight:800;margin:5px 0}} .metric-detail{{font-size:13px;color:var(--muted)}}
.trend-up{{color:#087f5b}} .trend-down{{color:#c92a2a}} .trend-info{{color:var(--primary)}} .highlights{{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px;margin:26px 0}}
.highlight{{padding:20px 22px;border-radius:14px;border-top:5px solid #94a3b8;background:#f8fafc}} .highlight h3{{margin:0 0 8px;font-size:17px}} .tone-positive{{border-color:#16a34a;background:#f0fdf4}} .tone-warning{{border-color:#f59e0b;background:#fffbeb}} .tone-negative{{border-color:#dc2626;background:#fef2f2}} .tone-info{{border-color:var(--accent);background:var(--surface)}}
.section{{padding:24px 0;border-top:1px solid #e2e8f0}} .section h2{{font-size:22px;margin:0 0 10px}} .section ul{{padding-left:22px;margin:12px 0 0}} .section li{{margin:6px 0}}
.sources{{margin-top:10px;padding:22px 24px;background:#f8fafc;border-radius:14px}} .sources h2{{font-size:18px;margin:0 0 12px}} .sources ol{{padding-left:22px;margin:0}} .sources li{{margin:10px 0}} .sources span,.sources time{{display:block;color:var(--muted);font-size:13px;overflow-wrap:anywhere}}
.disclaimer{{margin-top:22px;padding:16px 18px;border:1px dashed #cbd5e1;border-radius:12px;color:var(--muted);font-size:12px}} .footer{{padding:16px 52px;background:#0f172a;color:#cbd5e1;font-size:11px;display:flex;justify-content:space-between;gap:16px}}
@media(max-width:680px){{.hero,.content{{padding:28px 24px}}.footer{{padding:16px 24px;flex-direction:column}}}}
@media print{{body{{background:#fff}}.page{{width:100%;margin:0;border-radius:0;box-shadow:none}}.hero{{print-color-adjust:exact;-webkit-print-color-adjust:exact}}.content{{padding-bottom:24px}}}}
</style>
</head>
<body><main class="page">
<header class="hero"><div class="eyebrow">InsightSphere Visual Brief</div><h1>{_escape(brief.title)}</h1>{subtitle}{as_of}</header>
<div class="content"><section class="summary">{_paragraphs(brief.summary)}</section>
{f'<section class="metrics">{metrics}</section>' if metrics else ''}
{f'<section class="highlights">{highlights}</section>' if highlights else ''}
{sections}
{f'<section class="sources"><h2>Evidence &amp; sources</h2><ol>{sources}</ol></section>' if sources else ''}
{disclaimer}</div>
<footer class="footer"><span>Generated from validated Run Workspace data</span><span>Renderer v{VISUAL_BRIEF_RENDERER_VERSION}</span></footer>
</main></body></html>"""
    return document.encode("utf-8")
