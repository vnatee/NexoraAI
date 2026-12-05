from __future__ import annotations

import hashlib
import html
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from email_connectors import send_message
from mongo_table_connecters.mail_connections import (
    decrypt_mail_secrets,
    get_mail_connection,
    mail_owner_scope,
)
from mongo_table_connecters.mongo_connector import get_database
from mongo_table_connecters.operational_alerts import (
    claim_operational_alert_delivery,
    count_recent_application_errors,
    finish_operational_alert_delivery,
    get_operational_alert_state,
    list_active_operational_alert_states,
    save_operational_alert_state,
)

db = get_database()
EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def authorized_operational_alert_recipients(
    policy: dict[str, Any],
) -> list[dict[str, str]]:
    requested = [str(item) for item in policy.get("recipient_user_ids") or []]
    if not requested:
        return []
    users = db["users"].find(
        {
            "_id": {"$in": requested},
            "delete_at": None,
            "active": True,
            "is_sys_admin": True,
        },
        {"_id": 1, "first_name": 1, "last_name": 1, "email": 1, "ad_email": 1},
    )
    recipients: list[dict[str, str]] = []
    for user in users:
        address = str(user.get("email") or user.get("ad_email") or "").strip()
        if not EMAIL_PATTERN.fullmatch(address):
            continue
        name = " ".join(
            item
            for item in (
                str(user.get("first_name") or "").strip(),
                str(user.get("last_name") or "").strip(),
            )
            if item
        ) or address
        recipients.append(
            {"_id": str(user.get("_id") or ""), "name": name, "email": address}
        )
    return recipients


def operational_alert_mail_connection(
    policy: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, str]]:
    connection = get_mail_connection(str(policy.get("mail_connection_id") or ""))
    if not connection or connection.get("enabled") is False:
        raise ValueError("Operational alert System Mail Profile is unavailable")
    if str(connection.get("account_mode") or "shared") != "shared":
        raise ValueError("Operational alerts require a shared mail profile")
    if mail_owner_scope(connection) != "system":
        raise ValueError("Operational alerts require a System Mail Profile")
    return connection, decrypt_mail_secrets(connection)


def validate_operational_alert_policy(policy: dict[str, Any]) -> None:
    if policy.get("enabled") is not True:
        return
    operational_alert_mail_connection(policy)
    if not authorized_operational_alert_recipients(policy):
        raise ValueError(
            "Select at least one active System Admin with a valid email address"
        )


def _alert_key(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _candidate(
    *, category: str, identity: str, label: str, severity: str, value: str
) -> dict[str, str]:
    return {
        "alert_key": _alert_key(f"{category}:{identity}"),
        "category": category,
        "label": label[:160],
        "severity": severity,
        "value": value[:200],
    }


def operational_alert_candidates(
    policy: dict[str, Any],
    snapshot: dict[str, Any],
    *,
    now: datetime,
) -> list[dict[str, str]]:
    categories = policy.get("categories") or {}
    candidates: list[dict[str, str]] = []
    if categories.get("service_health", True):
        for service in snapshot.get("services") or []:
            status = str(service.get("status") or "unknown")
            if status not in {"degraded", "unavailable", "stopped"}:
                continue
            candidates.append(
                _candidate(
                    category="service_health",
                    identity=str(service.get("id") or service.get("name") or "unknown"),
                    label=f"{service.get('name') or service.get('id') or 'Service'} is {status}",
                    severity="critical" if status == "unavailable" else "warning",
                    value=status,
                )
            )
    if categories.get("resource_pressure", True):
        resources = snapshot.get("resources") or {}
        status = str(resources.get("status") or "unavailable")
        if status in {"warning", "critical"}:
            details = []
            for name in ("cpu", "memory", "disk"):
                value = (resources.get(name) or {}).get("usage_percent")
                if value is not None:
                    details.append(f"{name.upper()} {float(value):.1f}%")
            candidates.append(
                _candidate(
                    category="resource_pressure",
                    identity="runtime_resources",
                    label=f"Runtime resources are {status}",
                    severity=status,
                    value=" · ".join(details) or status,
                )
            )
    if categories.get("background_jobs", True):
        for job_name, job in (snapshot.get("jobs") or {}).items():
            failed = int((job or {}).get("failed") or 0)
            worker_status = str((job or {}).get("worker_status") or "unknown")
            if failed <= 0 and worker_status not in {"degraded", "unavailable", "stopped"}:
                continue
            label = str(job_name).replace("_", " ").title()
            candidates.append(
                _candidate(
                    category="background_jobs",
                    identity=str(job_name),
                    label=f"{label} needs attention",
                    severity="critical" if worker_status == "unavailable" else "warning",
                    value=f"{failed} failed · worker {worker_status}",
                )
            )
    if categories.get("application_errors", True):
        window = int(policy.get("window_minutes") or 5)
        threshold = int(policy.get("application_error_threshold") or 5)
        count = count_recent_application_errors(since=now - timedelta(minutes=window))
        if count >= threshold:
            candidates.append(
                _candidate(
                    category="application_errors",
                    identity="application_error_rate",
                    label="Application error threshold reached",
                    severity="critical" if count >= threshold * 2 else "warning",
                    value=f"{count} errors in {window} minutes (threshold {threshold})",
                )
            )
    return candidates


def _aware_utc(value: Any) -> datetime | None:
    if not isinstance(value, datetime):
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _email_body(
    alerts: list[dict[str, str]], *, notification_kind: str, checked_at: datetime
) -> str:
    title = {
        "active": "Operational alert",
        "recovery": "Operational recovery",
        "test": "Operational alert test",
    }.get(notification_kind, "Operational alert")
    rows = "".join(
        "<tr>"
        f"<td style='padding:7px;border:1px solid #cbd5e1'>{html.escape(item['severity'].title())}</td>"
        f"<td style='padding:7px;border:1px solid #cbd5e1'>{html.escape(item['label'])}</td>"
        f"<td style='padding:7px;border:1px solid #cbd5e1'>{html.escape(item['value'])}</td>"
        "</tr>"
        for item in alerts
    )
    return (
        f"<h2>InsightSphere {title}</h2>"
        "<table cellpadding='0' cellspacing='0' style='border-collapse:collapse'>"
        "<tr><th style='padding:7px;border:1px solid #cbd5e1'>Level</th>"
        "<th style='padding:7px;border:1px solid #cbd5e1'>Condition</th>"
        "<th style='padding:7px;border:1px solid #cbd5e1'>Observed value</th></tr>"
        f"{rows}</table>"
        f"<p><small>Checked at {html.escape(checked_at.isoformat())}. "
        "Review System operations for authorized details. This notification contains metadata only; "
        "raw logs, prompts, tool output and credentials are excluded.</small></p>"
    )


async def _send_operational_email(
    policy: dict[str, Any],
    alerts: list[dict[str, str]],
    *,
    notification_kind: str,
    now: datetime,
) -> int:
    recipients = authorized_operational_alert_recipients(policy)
    if not recipients:
        raise ValueError("No active System Admin recipient has a valid email address")
    connection, secrets = operational_alert_mail_connection(policy)
    level = (
        "TEST"
        if notification_kind == "test"
        else "RECOVERED"
        if notification_kind == "recovery"
        else "CRITICAL"
        if any(item["severity"] == "critical" for item in alerts)
        else "WARNING"
    )
    await send_message(
        connection,
        secrets,
        to=[item["email"] for item in recipients],
        cc=[],
        bcc=[],
        subject=f"InsightSphere operational alert — {level}",
        body=_email_body(alerts, notification_kind=notification_kind, checked_at=now),
        is_html=True,
    )
    return len(recipients)


async def evaluate_operational_alerts(
    policy: dict[str, Any],
    snapshot: dict[str, Any],
    *,
    now: datetime | None = None,
) -> int:
    if policy.get("enabled") is not True:
        return 0
    checked_at = now or datetime.now(timezone.utc)
    candidates = operational_alert_candidates(policy, snapshot, now=checked_at)
    current = {item["alert_key"]: item for item in candidates}
    cooldown = timedelta(minutes=int(policy.get("cooldown_minutes") or 60))
    due: list[dict[str, str]] = []
    for item in candidates:
        state = get_operational_alert_state(item["alert_key"]) or {}
        last_notified = _aware_utc(state.get("last_notified_at"))
        if state.get("active") is not True or last_notified is None or last_notified + cooldown <= checked_at:
            due.append(item)
        save_operational_alert_state(
            item["alert_key"],
            active=True,
            category=item["category"],
            label=item["label"],
            severity=item["severity"],
            value=item["value"],
            now=checked_at,
        )

    enabled_categories = {
        name for name, enabled in (policy.get("categories") or {}).items() if enabled is not False
    }
    recoveries: list[dict[str, str]] = []
    for state in list_active_operational_alert_states():
        key = str(state.get("_id") or "")
        if key in current:
            continue
        category = str(state.get("category") or "")
        recovery = {
            "alert_key": key,
            "category": category,
            "label": str(state.get("label") or "Condition") + " — recovered",
            "severity": "info",
            "value": "Recovered",
        }
        if category in enabled_categories:
            recoveries.append(recovery)
        else:
            save_operational_alert_state(
                key,
                active=False,
                category=category,
                label=recovery["label"],
                severity="info",
                value="Monitoring disabled",
                now=checked_at,
            )

    sent = 0
    for kind, alerts in (("active", due), ("recovery", recoveries)):
        if not alerts:
            continue
        minute_bucket = int(checked_at.timestamp()) // 60
        keys = ":".join(sorted(item["alert_key"] for item in alerts))
        delivery_id = claim_operational_alert_delivery(
            deduplication_key=f"{kind}:{minute_bucket}:{hashlib.sha256(keys.encode()).hexdigest()}",
            notification_kind=kind,
            alerts=[
                {
                    "alert_key": item["alert_key"],
                    "category": item["category"],
                    "severity": item["severity"],
                    "label": item["label"],
                    "value": item["value"],
                }
                for item in alerts
            ],
            now=checked_at,
        )
        if not delivery_id:
            continue
        try:
            recipient_count = await _send_operational_email(
                policy, alerts, notification_kind=kind, now=checked_at
            )
            finish_operational_alert_delivery(
                delivery_id, status="sent", recipient_count=recipient_count
            )
            for item in alerts:
                save_operational_alert_state(
                    item["alert_key"],
                    active=kind == "active",
                    category=item["category"],
                    label=item["label"],
                    severity=item["severity"],
                    value=item["value"],
                    now=checked_at,
                    notified_at=checked_at,
                )
            sent += len(alerts)
        except Exception as error:
            finish_operational_alert_delivery(
                delivery_id,
                status="failed",
                error_code=type(error).__name__,
            )
            raise
    return sent


async def send_operational_alert_test(
    policy: dict[str, Any], *, now: datetime | None = None
) -> int:
    checked_at = now or datetime.now(timezone.utc)
    validate_operational_alert_policy({**policy, "enabled": True})
    alerts = [
        {
            "alert_key": "test",
            "category": "test",
            "label": "Operational alert test",
            "severity": "info",
            "value": "Configuration and email delivery test",
        }
    ]
    delivery_id = claim_operational_alert_delivery(
        deduplication_key=f"test:{uuid_key(checked_at)}",
        notification_kind="test",
        alerts=alerts,
        now=checked_at,
    )
    if not delivery_id:
        raise ValueError("A test notification is already being sent")
    try:
        count = await _send_operational_email(
            policy, alerts, notification_kind="test", now=checked_at
        )
        finish_operational_alert_delivery(delivery_id, status="sent", recipient_count=count)
        return count
    except Exception as error:
        finish_operational_alert_delivery(
            delivery_id, status="failed", error_code=type(error).__name__
        )
        raise


def uuid_key(now: datetime) -> str:
    return hashlib.sha256(f"{now.isoformat()}".encode()).hexdigest()
