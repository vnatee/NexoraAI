from datetime import datetime, timezone
from io import BytesIO

import pytest
from openpyxl import load_workbook

import mongo_table_connecters.usage_chargeback as chargeback


class Cursor(list):
    def sort(self, *args, **kwargs):
        if args and isinstance(args[0], str):
            key = args[0]
            reverse = len(args) > 1 and args[1] == -1
            return Cursor(sorted(self, key=lambda item: item.get(key) or datetime.min.replace(tzinfo=timezone.utc), reverse=reverse))
        return self


class Collection:
    def __init__(self, items=None):
        self.items = list(items or [])

    @staticmethod
    def _matches(item, query):
        for key, expected in query.items():
            actual = item.get(key)
            if isinstance(expected, dict):
                if "$gte" in expected and actual < expected["$gte"]:
                    return False
                if "$lte" in expected and actual > expected["$lte"]:
                    return False
                if "$lt" in expected and actual >= expected["$lt"]:
                    return False
            elif actual != expected:
                return False
        return True

    def find(self, query=None, *_args, **_kwargs):
        return Cursor([item.copy() for item in self.items if self._matches(item, query or {})])

    def find_one(self, query, *_args, sort=None, **_kwargs):
        items = [item for item in self.items if self._matches(item, query)]
        if sort:
            for key, direction in reversed(sort):
                items.sort(key=lambda item: item.get(key, 0), reverse=direction == -1)
        return items[0].copy() if items else None

    def insert_one(self, document):
        self.items.append(document.copy())

    def replace_one(self, query, document, upsert=False):
        for index, item in enumerate(self.items):
            if self._matches(item, query):
                self.items[index] = document.copy()
                return
        if upsert:
            self.items.append(document.copy())

    def update_one(self, query, update):
        class Result:
            modified_count = 0

        result = Result()
        for item in self.items:
            if self._matches(item, query):
                item.update(update.get("$set") or {})
                result.modified_count = 1
                break
        return result

    def create_index(self, *_args, **_kwargs):
        return None


class Database:
    def __init__(self, teams=None):
        self.collections = {"teams": Collection(teams)}

    def __getitem__(self, key):
        return self.collections.setdefault(key, Collection())


def test_settings_are_versioned_and_team_rules_are_validated(monkeypatch):
    monkeypatch.setattr(chargeback, "get_chargeback_settings", lambda: {"version": 4})
    result = chargeback.normalize_chargeback_settings(
        {
            "timezone": "Asia/Bangkok",
            "display_currency": "THB",
            "shared_monthly_cost_usd": 100,
            "allocation_method": "proportional_tokens",
            "default_markup_percent": 10,
            "team_rules": [{"team_id": "team-1", "monthly_budget_usd": 500, "markup_percent": 5}],
        },
        actor_id="admin",
        known_team_ids={"team-1"},
    )

    assert result["version"] == 5
    assert result["timezone"] == "Asia/Bangkok"
    assert result["team_rules"][0]["monthly_budget_usd"] == 500
    with pytest.raises(ValueError, match="active Team"):
        chargeback.normalize_chargeback_settings(
            {"team_rules": [{"team_id": "missing"}]},
            actor_id="admin",
            known_team_ids={"team-1"},
        )


def test_chargeback_timezone_options_are_safe_and_searchable():
    options = chargeback.list_chargeback_timezones()

    assert options[0] == "UTC"
    assert "Asia/Bangkok" in options
    assert "localtime" not in options
    assert not any(item.startswith(("posix/", "right/", "SystemV/")) for item in options)


def test_missing_price_mapping_groups_safe_model_metadata(monkeypatch):
    created = datetime(2026, 11, 29, tzinfo=timezone.utc)
    monkeypatch.setattr(chargeback, "usage_collection", Collection([{
        "create_at": created,
        "metadata": {"provider": "azure_openai", "profile_id": "profile-1", "profile_name": "Azure", "route_type": "built_in"},
        "model_calls": [{"model": "gpt-4.1", "prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}],
    }]))
    monkeypatch.setattr(chargeback, "list_price_profiles", lambda: [])

    rows = chargeback.list_missing_price_mappings(
        start=datetime(2026, 11, 1, tzinfo=timezone.utc),
        end=datetime(2026, 12, 1, tzinfo=timezone.utc),
    )

    assert rows == [{
        "provider": "azure_openai",
        "provider_id": "",
        "model": "gpt-4.1",
        "profile_id": "profile-1",
        "profile_name": "Azure",
        "route_type": "built_in",
        "calls": 1,
        "tokens": 120,
        "unavailable_calls": 0,
        "first_seen": created,
        "last_seen": created,
    }]


def test_summary_forecasts_and_allocates_shared_cost(monkeypatch):
    settings = {
        "version": 2,
        "timezone": "UTC",
        "display_currency": "THB",
        "shared_monthly_cost_usd": 100,
        "allocation_method": "proportional_tokens",
        "default_markup_percent": 10,
        "team_rules": [{"team_id": "team-1", "monthly_budget_usd": 300, "markup_percent": None}],
    }
    analytics = {
        "overview": {
            "requests": 2, "model_calls": 2, "total_tokens": 1_000,
            "usage_coverage_percent": 100, "pricing_coverage_percent": 100,
            "estimated_cost_usd": 10, "audio_estimated_cost_usd": 0,
            "unpriced_model_calls": 0, "unpriced_audio_requests": 0,
        },
        "breakdowns": {"teams": [{
            "key": "team-1", "label": "Team One", "requests": 2, "model_calls": 2,
            "total_tokens": 1_000, "estimated_cost_usd": 10, "unpriced_model_calls": 0,
        }]},
        "audio_breakdowns": {"teams": []},
    }
    monkeypatch.setattr(chargeback, "get_usage_analytics", lambda *_args, **_kwargs: analytics)
    monkeypatch.setattr(chargeback, "effective_fx_rate", lambda _when: {
        "_id": "fx-1", "rate": 35, "effective_from": datetime(2026, 1, 1, tzinfo=timezone.utc), "source_reference": "Contract"
    })
    monkeypatch.setattr(chargeback, "db", Database([{"_id": "team-1", "name": "Team One", "delete_at": None}]))

    result = chargeback.build_chargeback_summary(
        "2026-01",
        now=datetime(2026, 1, 16, tzinfo=timezone.utc),
        settings=settings,
    )

    team = result["teams"][0]
    assert result["period"]["is_current"] is True
    assert team["forecast_chargeback_usd"] > team["chargeback_usd"]
    assert team["forecast_shared_cost_usd"] == 100
    assert team["markup_percent"] == 10
    assert team["forecast_chargeback_thb"] == round(team["forecast_chargeback_usd"] * 35, 2)
    assert team["forecast_budget_percent"] is not None


def test_effective_fx_rate_normalizes_naive_mongodb_dates(monkeypatch):
    class FxCollection:
        def find(self, _query):
            return Cursor([
                {
                    "_id": "expired",
                    "rate": 34,
                    "effective_from": datetime(2026, 1, 1),
                    "effective_to": datetime(2026, 1, 10),
                    "created_at": datetime(2026, 1, 1),
                },
                {
                    "_id": "current",
                    "rate": 35,
                    "effective_from": datetime(2026, 1, 10),
                    "effective_to": None,
                    "created_at": datetime(2026, 1, 10),
                },
            ])

    monkeypatch.setattr(chargeback, "fx_collection", FxCollection())

    result = chargeback.effective_fx_rate(
        datetime(2026, 1, 16, tzinfo=timezone.utc)
    )

    assert result["_id"] == "current"
    assert result["effective_from"].tzinfo == timezone.utc
    assert result["created_at"].tzinfo == timezone.utc


def test_close_period_is_fail_closed_and_snapshot_is_immutable(monkeypatch):
    periods = Collection()
    audit = Collection()
    settings = {
        "version": 3, "timezone": "UTC", "display_currency": "USD",
        "shared_monthly_cost_usd": 0, "allocation_method": "equal_active_teams",
        "default_markup_percent": 0, "team_rules": [],
    }
    complete = {
        "period": {
            "key": "2026-01", "start": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "end": datetime(2026, 2, 1, tzinfo=timezone.utc), "effective_end": datetime(2026, 2, 1, tzinfo=timezone.utc),
            "days": 31, "progress_percent": 100, "is_current": False, "is_complete": True,
        },
        "overview": {
            "model_calls": 2, "total_tokens": 100, "usage_coverage_percent": 100,
            "pricing_coverage_percent": 100, "unpriced_audio_requests": 0,
            "variable_cost_usd": 1, "shared_cost_usd": 0, "chargeback_usd": 1,
            "forecast_chargeback_usd": 1, "chargeback_thb": None, "forecast_chargeback_thb": None,
        },
        "fx_rate": None, "settings_version": 3, "allocation_method": "equal_active_teams", "teams": [],
    }
    monkeypatch.setattr(chargeback, "period_collection", periods)
    monkeypatch.setattr(chargeback, "audit_collection", audit)
    monkeypatch.setattr(chargeback, "get_chargeback_settings", lambda: settings)
    monkeypatch.setattr(chargeback, "build_chargeback_summary", lambda *_args, **_kwargs: complete)

    document = chargeback.close_chargeback_period(
        "2026-01", confirmation="CLOSE 2026-01", actor_id="admin",
        now=datetime(2026, 2, 2, tzinfo=timezone.utc),
    )

    assert document["status"] == "closed"
    assert len(document["snapshot_sha256"]) == 64
    assert periods.items[0]["summary"]["overview"]["chargeback_usd"] == 1
    with pytest.raises(ValueError, match="already has"):
        chargeback.close_chargeback_period(
            "2026-01", confirmation="CLOSE 2026-01", actor_id="admin",
            now=datetime(2026, 2, 2, tzinfo=timezone.utc),
        )


def test_close_period_rejects_incomplete_usage_coverage(monkeypatch):
    monkeypatch.setattr(chargeback, "period_collection", Collection())
    monkeypatch.setattr(chargeback, "get_chargeback_settings", lambda: {
        "version": 1, "timezone": "UTC", "display_currency": "USD",
    })
    monkeypatch.setattr(chargeback, "build_chargeback_summary", lambda *_args, **_kwargs: {
        "overview": {"model_calls": 2, "usage_coverage_percent": 50, "pricing_coverage_percent": 100, "unpriced_audio_requests": 0}
    })
    with pytest.raises(ValueError, match="Usage coverage must be 100%"):
        chargeback.close_chargeback_period(
            "2026-01", confirmation="CLOSE 2026-01", actor_id="admin",
            now=datetime(2026, 2, 2, tzinfo=timezone.utc),
        )


def test_void_retains_period_and_finance_export(monkeypatch):
    period = {
        "_id": "period-1", "period_key": "2026-01", "revision": 1, "status": "closed",
        "timezone": "UTC", "display_currency": "USD", "snapshot_sha256": "a" * 64,
        "summary": {
            "overview": {
                "model_calls": 1, "total_tokens": 10, "usage_coverage_percent": 100,
                "pricing_coverage_percent": 100, "variable_cost_usd": 1,
                "shared_cost_usd": 2, "chargeback_usd": 3, "chargeback_thb": None,
                "unpriced_model_calls": 0, "unpriced_audio_requests": 0,
            },
            "teams": [{
                "team_id": "t1", "team_name": "=HYPERLINK(\"bad\")", "requests": 1, "model_calls": 1,
                "total_tokens": 10, "llm_cost_usd": 1, "audio_cost_usd": 0,
                "shared_cost_usd": 2, "markup_percent": 0, "markup_usd": 0,
                "chargeback_usd": 3, "chargeback_thb": None, "budget_usd": 5,
                "forecast_budget_percent": 60,
            }],
            "fx_rate": None, "settings_version": 1, "allocation_method": "equal_active_teams",
            "users": [{
                "key": "u1", "label": "User", "requests": 1, "model_calls": 1,
                "total_tokens": 10, "estimated_variable_cost_usd": 1,
                "estimated_variable_cost_thb": None, "usage_coverage_percent": 100,
                "pricing_coverage_percent": 100,
            }],
            "agents": [],
        },
    }
    periods = Collection([period])
    audit = Collection()
    monkeypatch.setattr(chargeback, "period_collection", periods)
    monkeypatch.setattr(chargeback, "audit_collection", audit)

    assert chargeback.void_chargeback_period(
        "period-1", reason="Finance correction", confirmation="VOID 2026-01", actor_id="admin"
    ) is True
    assert periods.items[0]["status"] == "voided"
    workbook = load_workbook(BytesIO(chargeback.chargeback_finance_xlsx(period)))
    assert workbook.sheetnames == [
        "Summary", "Team Chargeback", "User Usage Allocation",
        "Agent Usage Allocation", "Data Quality",
    ]
    assert workbook["Team Chargeback"]["B2"].value == "'=HYPERLINK(\"bad\")"
    assert workbook["User Usage Allocation"]["B2"].value == "User"
