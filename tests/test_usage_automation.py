from datetime import datetime, timezone

import pytest

import core.usage_automation_service as service
from mongo_table_connecters.usage_automation import (
    next_report_time,
    normalize_usage_automation_policy,
)


@pytest.fixture(autouse=True)
def no_chargeback_alerts(monkeypatch):
    monkeypatch.setattr(service, "get_chargeback_settings", lambda: {"team_rules": []})


def _payload(**overrides):
    payload = {
        "name": "Weekly chargeback",
        "scope": "system",
        "frequency": "weekly",
        "timezone": "Asia/Bangkok",
        "delivery_hour": 8,
        "delivery_minute": 30,
        "day_of_week": 0,
        "day_of_month": 1,
        "mail_connection_id": "mail-1",
        "recipient_user_ids": ["user-1"],
        "attach_pdf": True,
        "attach_xlsx": True,
        "alerts": {
            "enabled": True,
            "monthly_budget_usd": 100,
            "budget_warning_percent": 80,
            "usage_coverage_min_percent": 95,
            "pricing_coverage_min_percent": 100,
            "minimum_model_calls": 10,
            "cooldown_hours": 24,
        },
        "enabled": True,
    }
    payload.update(overrides)
    return payload


def test_policy_normalization_validates_scope_schedule_and_thresholds():
    document = normalize_usage_automation_policy(_payload(), actor_id="admin")

    assert document["scope"] == "system"
    assert document["timezone"] == "Asia/Bangkok"
    assert document["alerts"]["monthly_budget_usd"] == 100
    assert document["next_report_at"].tzinfo is not None

    with pytest.raises(ValueError, match="team_id"):
        normalize_usage_automation_policy(_payload(scope="team"), actor_id="admin")
    with pytest.raises(ValueError, match="IANA"):
        normalize_usage_automation_policy(_payload(timezone="Mars/Olympus"), actor_id="admin")


def test_next_weekly_report_uses_policy_timezone():
    policy = _payload()
    result = next_report_time(
        policy,
        after=datetime(2026, 11, 29, 23, 0, tzinfo=timezone.utc),
    )

    # Monday 08:30 Asia/Bangkok is Monday 01:30 UTC.
    assert result == datetime(2026, 11, 30, 1, 30, tzinfo=timezone.utc)


def test_report_email_is_complete_and_does_not_present_unpriced_usage_as_free():
    body = service._report_html(
        {"name": "Weekly usage and cost report", "frequency": "daily", "scope": "system", "timezone": "Asia/Bangkok"},
        {
            "overview": {
                "requests": 23,
                "model_calls": 23,
                "reported_model_calls": 18,
                "unavailable_model_calls": 5,
                "input_tokens": 19_810,
                "output_tokens": 1_056,
                "total_tokens": 20_866,
                "usage_coverage_percent": 78.26,
                "priced_model_calls": 0,
                "unpriced_model_calls": 23,
                "unpriced_tokens": 20_866,
                "pricing_coverage_percent": 0,
                "documents": 1,
                "processed_pages": 9,
                "audio_requests": 20,
                "audio_successful_requests": 20,
                "unpriced_audio_requests": 20,
            },
            "breakdowns": {},
            "document_breakdowns": {},
            "audio_breakdowns": {},
        },
        "2026-11-29 to 2026-11-29",
    )

    assert "<h2>Daily usage and cost report</h2>" in body
    assert "<h2>Weekly usage and cost report</h2>" not in body
    assert "Schedule:</strong> Daily" in body
    assert "Calls without reported usage" in body
    assert "19,810" in body
    assert "Unpriced — no model call matched" in body
    assert "Document processing" in body
    assert "Audio usage and estimated cost" in body
    assert "does not mean the service was free" in body


@pytest.mark.asyncio
async def test_manual_report_has_unique_run_and_contains_no_content(monkeypatch):
    captured = {}
    claimed = []
    policy = {"_id": "policy-1", **_payload()}
    overview = {
        "requests": 3,
        "model_calls": 4,
        "total_tokens": 123,
        "estimated_cost_usd": 0.25,
        "usage_coverage_percent": 100,
        "pricing_coverage_percent": 100,
    }

    def claim(document, *, now):
        claimed.append(document)
        return {"_id": "run-1", **document}

    monkeypatch.setattr(service, "claim_usage_automation_run", claim)
    monkeypatch.setattr(service, "get_usage_analytics", lambda *_args, **_kwargs: {"overview": overview, "breakdowns": {}})
    monkeypatch.setattr(service, "authorized_report_recipients", lambda _policy: ["owner@example.com"])
    monkeypatch.setattr(service, "_mail_connection", lambda _policy: ({"provider": "generic"}, {}))
    monkeypatch.setattr(service, "usage_report_pdf", lambda *_args, **_kwargs: b"pdf")
    monkeypatch.setattr(service, "usage_cost_xlsx", lambda *_args, **_kwargs: b"xlsx")
    monkeypatch.setattr(service, "finish_usage_automation_run", lambda *_args, **_kwargs: None)

    async def send(_connection, _secrets, **kwargs):
        captured.update(kwargs)
        return {"accepted": True}

    monkeypatch.setattr(service, "send_message", send)

    sent = await service.run_usage_automation_policy_now(
        policy,
        now=datetime(2026, 11, 30, 2, tzinfo=timezone.utc),
    )

    assert sent is True
    assert claimed[0]["run_kind"] == "manual_report"
    assert len(captured["attachments"]) == 2
    assert captured["subject"] == "NexoraAI — Weekly usage and cost report"
    assert "private prompt text" not in captured["body"].lower()
    assert captured["to"] == ["owner@example.com"]


@pytest.mark.asyncio
async def test_coverage_alerts_use_cooldown_period_and_one_delivery(monkeypatch):
    policy = {"_id": "policy-1", **_payload()}
    analytics = {
        "overview": {
            "model_calls": 20,
            "estimated_cost_usd": 10,
            "usage_coverage_percent": 75,
            "pricing_coverage_percent": 80,
        }
    }
    inserted = []
    delivered = []
    monkeypatch.setattr(service, "get_usage_analytics", lambda *_args, **_kwargs: analytics)
    monkeypatch.setattr(service, "insert_usage_automation_alert", lambda item: inserted.append(item) or True)
    monkeypatch.setattr(service, "authorized_report_recipients", lambda _policy: ["owner@example.com"])
    monkeypatch.setattr(service, "_mail_connection", lambda _policy: ({"provider": "generic"}, {}))
    monkeypatch.setattr(service, "mark_usage_automation_alert_delivery", lambda **kwargs: delivered.append(kwargs))

    async def send(*_args, **_kwargs):
        return {"accepted": True}

    monkeypatch.setattr(service, "send_message", send)

    count = await service.evaluate_usage_alerts(
        policy,
        now=datetime(2026, 11, 30, 2, tzinfo=timezone.utc),
    )

    assert count == 2
    assert {item["alert_type"] for item in inserted} == {"usage_coverage", "pricing_coverage"}
    assert len({item["period_key"] for item in inserted}) == 1
    assert delivered[0]["status"] == "sent"


@pytest.mark.asyncio
async def test_due_policy_accepts_naive_utc_dates_from_mongodb(monkeypatch):
    policy = {
        "_id": "policy-1",
        **_payload(),
        "next_report_at": datetime(2026, 11, 30, 1),
        "next_alert_at": datetime(2026, 11, 30, 1),
    }
    calls = []
    released = []

    async def send_report(_policy, *, now):
        calls.append(("report", now))

    async def evaluate_alerts(_policy, *, now):
        calls.append(("alert", now))
        return 0

    monkeypatch.setattr(service, "send_scheduled_usage_report", send_report)
    monkeypatch.setattr(service, "evaluate_usage_alerts", evaluate_alerts)
    monkeypatch.setattr(
        service,
        "release_usage_automation_policy",
        lambda *args, **kwargs: released.append((args, kwargs)),
    )

    now = datetime(2026, 11, 30, 2, tzinfo=timezone.utc)
    await service.process_due_usage_automation_policy(
        policy,
        worker_id="worker-1",
        now=now,
    )

    assert calls == [("report", now), ("alert", now)]
    assert released[0][0] == ("policy-1",)
    assert released[0][1]["error_code"] is None


def test_chargeback_forecast_budget_creates_team_specific_alert(monkeypatch):
    policy = {"_id": "policy-1", **_payload(scope="system")}
    monkeypatch.setattr(service, "get_usage_analytics", lambda *_args, **_kwargs: {
        "overview": {"model_calls": 0, "estimated_cost_usd": 0}
    })
    monkeypatch.setattr(service, "get_chargeback_settings", lambda: {
        "timezone": "Asia/Bangkok", "budget_warning_percent": 80,
        "team_rules": [{"team_id": "team-1", "monthly_budget_usd": 100}],
    })
    monkeypatch.setattr(service, "build_chargeback_summary", lambda *_args, **_kwargs: {
        "teams": [{
            "team_id": "team-1", "team_name": "DIG",
            "forecast_budget_percent": 125, "forecast_chargeback_usd": 125,
            "budget_usd": 100,
        }]
    })

    candidates, _period_key = service._alert_candidates(
        policy, now=datetime(2026, 11, 30, 2, tzinfo=timezone.utc)
    )

    assert candidates == [{
        "alert_type": "chargeback_budget_team-1",
        "alert_label": "DIG forecast budget",
        "level": "critical",
        "value": 125.0,
        "threshold": 100.0,
        "chargeback_team_id": "team-1",
        "forecast_chargeback_usd": 125.0,
        "budget_usd": 100.0,
    }]


def test_automation_mail_profile_scope_is_fail_closed(monkeypatch):
    team_connection = {
        "_id": "team-mail",
        "owner_scope": "team",
        "team_id": "team-1",
        "account_mode": "shared",
        "enabled": True,
    }
    system_connection = {
        "_id": "system-mail",
        "owner_scope": "system",
        "team_id": "",
        "account_mode": "shared",
        "enabled": True,
    }
    monkeypatch.setattr(service, "decrypt_mail_secrets", lambda _item: {})

    monkeypatch.setattr(service, "get_mail_connection", lambda _item: team_connection)
    with pytest.raises(ValueError, match="System Mail Profile"):
        service._mail_connection({"scope": "system", "mail_connection_id": "team-mail"})

    monkeypatch.setattr(service, "get_mail_connection", lambda _item: system_connection)
    with pytest.raises(ValueError, match="does not belong"):
        service._mail_connection({"scope": "team", "team_id": "team-1", "mail_connection_id": "system-mail"})


