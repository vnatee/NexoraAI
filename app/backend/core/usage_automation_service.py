from __future__ import annotations

import html
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from email_connectors import send_message
from mongo_table_connecters.mail_connections import (
    decrypt_mail_secrets,
    get_mail_connection,
    mail_owner_scope,
)
from mongo_table_connecters.mongo_connector import get_database
from mongo_table_connecters.usage_analytics import (
    get_usage_analytics,
    usage_cost_xlsx,
    usage_report_pdf,
)
from mongo_table_connecters.usage_automation import (
    claim_due_usage_automation_policy,
    claim_usage_automation_run,
    finish_usage_automation_run,
    insert_usage_automation_alert,
    mark_usage_automation_alert_delivery,
    next_report_time,
    release_usage_automation_policy,
)
from mongo_table_connecters.usage_chargeback import (
    build_chargeback_summary,
    get_chargeback_settings,
)

db = get_database()
EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
XLSX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _report_period(
    policy: dict[str, Any], *, now: datetime
) -> tuple[datetime, datetime, str]:
    zone = ZoneInfo(str(policy.get("timezone") or "UTC"))
    local_now = now.astimezone(zone)
    end_local = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    frequency = str(policy.get("frequency") or "weekly")
    if frequency == "daily":
        start_local = end_local - timedelta(days=1)
    elif frequency == "weekly":
        start_local = end_local - timedelta(days=7)
    else:
        first_this_month = end_local.replace(day=1)
        previous_day = first_this_month - timedelta(days=1)
        start_local = previous_day.replace(day=1)
        end_local = first_this_month
    start = start_local.astimezone(timezone.utc)
    end = (end_local - timedelta(microseconds=1)).astimezone(timezone.utc)
    return start, end, f"{start_local.date()} to {(end_local - timedelta(days=1)).date()}"


def _query(policy: dict[str, Any], start: datetime, end: datetime) -> dict[str, Any]:
    query: dict[str, Any] = {
        "delete_at": None,
        "create_at": {"$gte": start, "$lte": end},
    }
    if str(policy.get("scope") or "system") == "team":
        query["group._id"] = str(policy.get("team_id") or "")
    return query


def _permission_id(name: str) -> str:
    item = db["permissions"].find_one({"name": name, "delete_at": None}, {"_id": 1})
    return str((item or {}).get("_id") or "")


def authorized_report_recipients(policy: dict[str, Any]) -> list[str]:
    requested_ids = [str(item) for item in (policy.get("recipient_user_ids") or [])]
    users = list(db["users"].find(
        {"_id": {"$in": requested_ids}, "delete_at": None, "active": True},
        {"_id": 1, "email": 1, "ad_email": 1, "is_sys_admin": 1},
    ))
    scope = str(policy.get("scope") or "system")
    team_id = str(policy.get("team_id") or "")
    permission_name = "View system dashboard" if scope == "system" else "View team dashboard"
    permission_id = _permission_id(permission_name)
    team = db["teams"].find_one({"_id": team_id, "delete_at": None}, {"user_id": 1}) if team_id else None
    team_members = {str(item) for item in ((team or {}).get("user_id") or [])}
    recipients: list[str] = []
    for user in users:
        user_id = str(user.get("_id") or "")
        allowed = user.get("is_sys_admin") is True
        if not allowed and scope == "team" and user_id not in team_members:
            continue
        if not allowed and permission_id:
            allowed = db["user_permission"].count_documents({
                "user_id": user_id,
                "team_id": "" if scope == "system" else team_id,
                "permission_id": permission_id,
                "delete_at": None,
            }) > 0
        if not allowed:
            continue
        address = str(user.get("email") or user.get("ad_email") or "").strip()
        if EMAIL_PATTERN.fullmatch(address) and address not in recipients:
            recipients.append(address)
    return recipients


def _mail_connection(policy: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    connection = get_mail_connection(str(policy.get("mail_connection_id") or ""))
    if not connection or connection.get("enabled") is False:
        raise ValueError("Automation mail profile is unavailable")
    if str(connection.get("account_mode") or "shared") != "shared":
        raise ValueError("Automation requires a shared mail profile")
    policy_scope = str(policy.get("scope") or "system")
    if policy_scope == "system" and mail_owner_scope(connection) != "system":
        raise ValueError("System automation requires a System Mail Profile")
    if policy_scope == "team" and (
        mail_owner_scope(connection) != "team"
        or str(connection.get("team_id") or "") != str(policy.get("team_id") or "")
    ):
        raise ValueError("Automation mail profile does not belong to this Team")
    return connection, decrypt_mail_secrets(connection)


def _report_html(
    policy: dict[str, Any], analytics: dict[str, Any], period_label: str
) -> str:
    overview = analytics.get("overview") or {}
    model_calls = int(overview.get("model_calls") or 0)
    priced_calls = int(overview.get("priced_model_calls") or 0)
    audio_successes = int(overview.get("audio_successful_requests") or 0)
    unpriced_audio = int(overview.get("unpriced_audio_requests") or 0)

    def table(title: str, rows: list[tuple[str, str]]) -> str:
        body = "".join(
            "<tr>"
            f"<td style='padding:6px;border:1px solid #cbd5e1'>{html.escape(label)}</td>"
            f"<td style='padding:6px;border:1px solid #cbd5e1;text-align:right'>{html.escape(value)}</td>"
            "</tr>"
            for label, value in rows
        )
        return (
            f"<h3>{html.escape(title)}</h3>"
            "<table cellpadding='0' cellspacing='0' style='border-collapse:collapse;min-width:420px'>"
            f"{body}</table>"
        )

    if model_calls and priced_calls == 0:
        llm_cost = "Unpriced — no model call matched the Price Catalog"
    elif model_calls and priced_calls < model_calls:
        llm_cost = (
            f"${float(overview.get('estimated_cost_usd') or 0):,.6f} "
            f"(partial: {priced_calls:,} of {model_calls:,} calls priced)"
        )
    else:
        llm_cost = f"${float(overview.get('estimated_cost_usd') or 0):,.6f}"

    sections = [
        table(
            "LLM usage and estimated cost",
            [
                ("Requests", f"{int(overview.get('requests') or 0):,}"),
                ("Model calls", f"{model_calls:,}"),
                ("Calls with reported usage", f"{int(overview.get('reported_model_calls') or 0):,}"),
                ("Calls without reported usage", f"{int(overview.get('unavailable_model_calls') or 0):,}"),
                ("Input tokens", f"{int(overview.get('input_tokens') or 0):,}"),
                ("Output tokens", f"{int(overview.get('output_tokens') or 0):,}"),
                ("Reasoning tokens (included in output)", f"{int(overview.get('reasoning_tokens') or 0):,}"),
                ("Total tokens", f"{int(overview.get('total_tokens') or 0):,}"),
                ("Usage coverage", f"{float(overview.get('usage_coverage_percent') or 0):.2f}%"),
                ("Estimated cost (USD)", llm_cost),
                ("Pricing coverage", f"{float(overview.get('pricing_coverage_percent') or 0):.2f}%"),
                ("Unpriced calls", f"{int(overview.get('unpriced_model_calls') or 0):,}"),
                ("Unpriced tokens", f"{int(overview.get('unpriced_tokens') or 0):,}"),
            ],
        )
    ]

    document_count = int(overview.get("documents") or 0)
    if document_count:
        sections.append(table("Document processing", [
            ("Documents", f"{document_count:,}"),
            ("Processed pages", f"{int(overview.get('processed_pages') or 0):,}"),
            ("Processing time", f"{float(overview.get('processing_duration_ms') or 0) / 1000:,.2f} seconds"),
        ]))

    audio_requests = int(overview.get("audio_requests") or 0)
    if audio_requests:
        priced_audio = max(0, audio_successes - unpriced_audio)
        if audio_successes and priced_audio == 0:
            audio_cost = "Unpriced — no successful audio request has a configured rate"
        elif audio_successes and priced_audio < audio_successes:
            audio_cost = (
                f"${float(overview.get('audio_estimated_cost_usd') or 0):,.6f} "
                f"(partial: {priced_audio:,} of {audio_successes:,} successful requests priced)"
            )
        else:
            audio_cost = f"${float(overview.get('audio_estimated_cost_usd') or 0):,.6f}"
        sections.append(table("Audio usage and estimated cost", [
            ("Audio requests", f"{audio_requests:,}"),
            ("Successful requests", f"{audio_successes:,}"),
            ("Failed requests", f"{int(overview.get('audio_failed_requests') or 0):,}"),
            ("Failure rate", f"{float(overview.get('audio_failure_rate_percent') or 0):.2f}%"),
            ("Measured transcription minutes", f"{float(overview.get('transcription_seconds') or 0) / 60:,.2f}"),
            ("Billed transcription minutes", f"{float(overview.get('billed_transcription_seconds') or 0) / 60:,.2f}"),
            ("Duration coverage", f"{float(overview.get('duration_coverage_percent') or 0):.2f}%"),
            ("Speech characters", f"{int(overview.get('speech_characters') or 0):,}"),
            ("Estimated audio cost (USD)", audio_cost),
            ("Unpriced successful requests", f"{unpriced_audio:,}"),
        ]))

    breakdowns = analytics.get("breakdowns") or {}
    for kind, title in (
        ("teams", "Teams"),
        ("users", "Users"),
        ("agents", "Agents"),
        ("modes", "Agent modes"),
        ("routes", "LLM routes"),
        ("providers", "LLM providers"),
        ("models", "Models"),
        ("profiles", "LLM profiles"),
    ):
        rows = list(breakdowns.get(kind) or [])
        if not rows:
            continue
        displayed = rows[:10]
        sections.append(table(title, [
            (
                str(row.get("label") or "Unknown"),
                (
                    f"{int(row.get('requests') or 0):,} requests · "
                    f"{int(row.get('total_tokens') or 0):,} tokens · "
                    f"{float(row.get('usage_coverage_percent') or 0):.2f}% usage coverage"
                ),
            )
            for row in displayed
        ]))
        if len(rows) > len(displayed):
            sections.append(
                f"<p><small>{len(rows) - len(displayed):,} additional {html.escape(title.lower())} are included in the Excel attachment.</small></p>"
            )

    for kind, title in (
        ("providers", "Document providers"),
        ("profiles", "Document profiles"),
        ("file_types", "Document file types"),
        ("scopes", "Document scopes"),
        ("teams", "Document Teams"),
        ("users", "Document Users"),
    ):
        rows = list((analytics.get("document_breakdowns") or {}).get(kind) or [])
        if rows:
            sections.append(table(title, [
                (
                    str(row.get("label") or "Unknown"),
                    f"{int(row.get('documents') or 0):,} documents · {int(row.get('processed_pages') or 0):,} pages",
                )
                for row in rows[:10]
            ]))
            if len(rows) > 10:
                sections.append(
                    f"<p><small>{len(rows) - 10:,} additional {html.escape(title.lower())} are included in the Excel attachment.</small></p>"
                )

    for kind, title in (
        ("operations", "Audio operations"),
        ("providers", "Audio providers"),
        ("models", "Audio models"),
        ("profiles", "Audio profiles"),
        ("teams", "Audio Teams"),
        ("users", "Audio Users"),
    ):
        rows = list((analytics.get("audio_breakdowns") or {}).get(kind) or [])
        if rows:
            sections.append(table(title, [
                (
                    str(row.get("label") or "Unknown"),
                    (
                        f"{int(row.get('requests') or 0):,} requests · "
                        f"{int(row.get('failed_requests') or 0):,} failed · "
                        f"{float(row.get('transcription_seconds') or 0) / 60:,.2f} measured minutes"
                    ),
                )
                for row in rows[:10]
            ]))
            if len(rows) > 10:
                sections.append(
                    f"<p><small>{len(rows) - 10:,} additional {html.escape(title.lower())} are included in the Excel attachment.</small></p>"
                )

    frequency = str(policy.get("frequency") or "weekly").title()
    return (
        f"<h2>{html.escape(f'{frequency} usage and cost report')}</h2>"
        f"<p><strong>Schedule:</strong> {html.escape(frequency)}<br>"
        f"<strong>Scope:</strong> {html.escape(str(policy.get('scope') or 'system').title())}<br>"
        f"<strong>Period:</strong> {html.escape(period_label)} "
        f"({html.escape(str(policy.get('timezone') or 'UTC'))})</p>"
        + "".join(sections)
        + "<p><small>Unpriced means no matching rate was available; it does not mean the service was free. Costs are estimates from the effective Price Catalog, not provider invoices or closed chargeback amounts. Full ledgers and breakdowns are provided in the attachments. This report contains no prompts, responses, transcripts, tool output, or credentials.</small></p>"
    )


async def send_scheduled_usage_report(
    policy: dict[str, Any], *, now: datetime, run_kind: str = "report",
    period_key_suffix: str = "",
) -> bool:
    start, end, period_label = _report_period(policy, now=now)
    period_key = f"{start.isoformat()}:{end.isoformat()}{period_key_suffix}"
    run = claim_usage_automation_run(
        {
            "policy_id": str(policy["_id"]),
            "run_kind": run_kind,
            "period_key": period_key,
            "period_start": start,
            "period_end": end,
        },
        now=now,
    )
    if not run:
        return False
    try:
        query = _query(policy, start, end)
        analytics = get_usage_analytics(query, bucket="day")
        recipients = authorized_report_recipients(policy)
        if not recipients:
            raise ValueError("No currently authorized report recipient has a valid email address")
        connection, secrets = _mail_connection(policy)
        frequency = str(policy.get("frequency") or "weekly").title()
        title = f"NexoraAI — {frequency} usage and cost report"
        attachments: list[dict[str, Any]] = []
        safe_name = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(policy.get("name") or "usage-report")).strip("-") or "usage-report"
        if policy.get("attach_pdf", True):
            attachments.append({
                "name": f"{safe_name}-{start.date()}-{end.date()}.pdf",
                "content_type": "application/pdf",
                "content": usage_report_pdf(analytics, title=title, period_label=period_label),
            })
        if policy.get("attach_xlsx", True):
            attachments.append({
                "name": f"{safe_name}-{start.date()}-{end.date()}.xlsx",
                "content_type": XLSX_CONTENT_TYPE,
                "content": usage_cost_xlsx(query),
            })
        attachment_bytes = sum(len(item["content"]) for item in attachments)
        attachment_limit = (
            2_500_000 if connection.get("provider") == "microsoft365" else 20 * 1024 * 1024
        )
        if attachment_bytes > attachment_limit:
            raise ValueError(
                "Generated report attachments exceed the selected mail provider limit"
            )
        await send_message(
            connection,
            secrets,
            to=recipients,
            cc=[],
            bcc=[],
            subject=title,
            body=_report_html(policy, analytics, period_label),
            is_html=True,
            attachments=attachments,
        )
        finish_usage_automation_run(
            str(run["_id"]), status="completed", recipient_count=len(recipients)
        )
        return True
    except Exception as error:
        finish_usage_automation_run(
            str(run["_id"]),
            status="failed",
            error_code=type(error).__name__,
            retry_after=now + timedelta(minutes=5),
        )
        raise


async def run_usage_automation_policy_now(
    policy: dict[str, Any], *, now: datetime | None = None
) -> bool:
    """Send one policy report without claiming or waking unrelated policies."""
    current = now or datetime.now(timezone.utc)
    return await send_scheduled_usage_report(
        policy,
        now=current,
        run_kind="manual_report",
        period_key_suffix=f":{uuid.uuid4()}",
    )


def _alert_candidates(
    policy: dict[str, Any], *, now: datetime
) -> tuple[list[dict[str, Any]], str]:
    zone = ZoneInfo(str(policy.get("timezone") or "UTC"))
    local_now = now.astimezone(zone)
    month_start = local_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    recent_start = now - timedelta(hours=24)
    monthly = get_usage_analytics(_query(policy, month_start, now), bucket="day")
    recent = get_usage_analytics(_query(policy, recent_start, now), bucket="day")
    monthly_overview = monthly.get("overview") or {}
    recent_overview = recent.get("overview") or {}
    rules = policy.get("alerts") or {}
    cooldown = max(1, int(float(rules.get("cooldown_hours") or 24)))
    bucket = int(now.timestamp()) // (cooldown * 3600)
    period_key = f"cooldown:{bucket}"
    candidates: list[dict[str, Any]] = []
    budget = rules.get("monthly_budget_usd")
    if budget:
        percentage = float(monthly_overview.get("estimated_cost_usd") or 0) * 100 / float(budget)
        warning = float(rules.get("budget_warning_percent") or 80)
        if percentage >= 100:
            candidates.append({"alert_type": "monthly_budget", "level": "critical", "value": percentage, "threshold": 100})
        elif percentage >= warning:
            candidates.append({"alert_type": "monthly_budget", "level": "warning", "value": percentage, "threshold": warning})
    if int(recent_overview.get("model_calls") or 0) >= int(rules.get("minimum_model_calls") or 10):
        usage = float(recent_overview.get("usage_coverage_percent") or 0)
        usage_min = float(rules.get("usage_coverage_min_percent") or 95)
        if usage < usage_min:
            candidates.append({"alert_type": "usage_coverage", "level": "warning", "value": usage, "threshold": usage_min})
        pricing = float(recent_overview.get("pricing_coverage_percent") or 0)
        pricing_min = float(rules.get("pricing_coverage_min_percent") or 100)
        if pricing < pricing_min:
            candidates.append({"alert_type": "pricing_coverage", "level": "warning", "value": pricing, "threshold": pricing_min})
    try:
        chargeback_settings = get_chargeback_settings()
        if chargeback_settings.get("team_rules"):
            chargeback_zone = ZoneInfo(str(chargeback_settings.get("timezone") or "UTC"))
            chargeback_month = now.astimezone(chargeback_zone).strftime("%Y-%m")
            chargeback = build_chargeback_summary(
                chargeback_month,
                now=now,
                settings=chargeback_settings,
            )
            policy_team_id = str(policy.get("team_id") or "")
            warning = float(chargeback_settings.get("budget_warning_percent") or 80)
            for row in chargeback.get("teams") or []:
                team_id = str(row.get("team_id") or "")
                if str(policy.get("scope") or "system") == "team" and team_id != policy_team_id:
                    continue
                percentage = row.get("forecast_budget_percent")
                if percentage is None:
                    continue
                value = float(percentage)
                if value >= 100:
                    level, threshold = "critical", 100.0
                elif value >= warning:
                    level, threshold = "warning", warning
                else:
                    continue
                candidates.append({
                    "alert_type": f"chargeback_budget_{team_id or 'unknown'}",
                    "alert_label": f"{row.get('team_name') or 'Unknown Team'} forecast budget",
                    "level": level,
                    "value": value,
                    "threshold": threshold,
                    "chargeback_team_id": team_id,
                    "forecast_chargeback_usd": float(row.get("forecast_chargeback_usd") or 0),
                    "budget_usd": float(row.get("budget_usd") or 0),
                })
    except Exception:
        # Existing usage-quality alerts must remain available when the optional
        # chargeback control plane is not configured or temporarily unavailable.
        pass
    return candidates, period_key


async def evaluate_usage_alerts(policy: dict[str, Any], *, now: datetime) -> int:
    rules = policy.get("alerts") or {}
    if rules.get("enabled", True) is False:
        return 0
    candidates, period_key = _alert_candidates(policy, now=now)
    inserted: list[dict[str, Any]] = []
    for candidate in candidates:
        document = {
            "policy_id": str(policy["_id"]),
            "policy_name": str(policy.get("name") or ""),
            "scope": str(policy.get("scope") or "system"),
            "team_id": str(policy.get("team_id") or ""),
            "period_key": period_key,
            "created_at": now,
            "delivery_status": "pending",
            **candidate,
        }
        if insert_usage_automation_alert(document):
            inserted.append(document)
    if not inserted:
        return 0
    try:
        recipients = authorized_report_recipients(policy)
        if not recipients:
            raise ValueError("No currently authorized alert recipient has a valid email address")
        connection, secrets = _mail_connection(policy)
        rows = "".join(
            f"<li><strong>{html.escape(str(item.get('alert_label') or item['alert_type'].replace('_', ' ').title()))}</strong>: {float(item['value']):.2f}% (threshold {float(item['threshold']):.2f}%)</li>"
            for item in inserted
        )
        await send_message(
            connection,
            secrets,
            to=recipients,
            cc=[],
            bcc=[],
            subject=f"NexoraAI usage alert — {policy.get('name')}",
            body=f"<h2>Usage alert</h2><ul>{rows}</ul><p>Review Usage Analytics for authorized details.</p>",
            is_html=True,
        )
        mark_usage_automation_alert_delivery(
            policy_id=str(policy["_id"]), period_key=period_key, status="sent"
        )
    except Exception as error:
        mark_usage_automation_alert_delivery(
            policy_id=str(policy["_id"]),
            period_key=period_key,
            status="failed",
            error_code=type(error).__name__,
        )
        raise
    return len(inserted)


async def process_due_usage_automation_policy(
    policy: dict[str, Any], *, worker_id: str, now: datetime
) -> None:
    def utc_datetime(value: Any) -> datetime | None:
        if not isinstance(value, datetime):
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    # PyMongo decodes BSON datetimes as naive UTC unless tz-aware decoding is
    # explicitly enabled. Normalize scheduler values before comparing them with
    # the aware worker clock.
    next_report = utc_datetime(policy.get("next_report_at"))
    next_alert = utc_datetime(policy.get("next_alert_at"))
    report_due = isinstance(next_report, datetime) and next_report <= now
    alert_due = isinstance(next_alert, datetime) and next_alert <= now
    error_code: str | None = None
    report_retry = False
    try:
        if report_due:
            try:
                await send_scheduled_usage_report(policy, now=now)
            except Exception as error:
                error_code = type(error).__name__
                report_retry = True
        if alert_due:
            try:
                await evaluate_usage_alerts(policy, now=now)
            except Exception as error:
                error_code = error_code or type(error).__name__
    finally:
        release_usage_automation_policy(
            str(policy["_id"]),
            worker_id=worker_id,
            next_report_at=(now + timedelta(minutes=5)) if report_retry else next_report_time(policy, after=now),
            next_alert_at=now + timedelta(hours=1),
            error_code=error_code,
        )


async def run_usage_automation_cycle(*, worker_id: str | None = None) -> int:
    owner = worker_id or str(uuid.uuid4())
    processed = 0
    while True:
        now = datetime.now(timezone.utc)
        policy = claim_due_usage_automation_policy(worker_id=owner, now=now)
        if not policy:
            return processed
        await process_due_usage_automation_policy(policy, worker_id=owner, now=now)
        processed += 1
