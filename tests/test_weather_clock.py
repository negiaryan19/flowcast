"""The production default must select future hours using an unambiguous clock."""

from datetime import UTC, datetime

import pytest

from api import main
from ml.ingestion import weather


def test_default_clock_selects_afternoon_not_midnight(monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 14, 15, 30, tzinfo=UTC)
    monkeypatch.setattr(weather, "datetime", Clock)
    rows = weather.normalize_open_meteo_hourly({"hourly": {
        "time": [f"2026-12-14T{hour:02d}:00" for hour in range(24)],
        "temperature_2m": list(range(24)),
    }}, max_horizon_hours=6)
    assert [r["target_time"] for r in rows] == [
        f"2026-12-14T{hour:02d}:00:00+00:00" for hour in range(16, 22)
    ]
    assert rows[0]["horizon_hours"] == .5


@pytest.mark.parametrize("issue,times,expected", [
    ("2026-12-14T23:30:00Z", ["2026-12-14T23:00:00Z", "2026-12-15T00:00:00Z"],
     "2026-12-15T00:00:00+00:00"),
    ("2026-11-01T01:30:00-05:00", ["2026-11-01T01:00:00-05:00", "2026-11-01T01:00:00-06:00"],
     "2026-11-01T07:00:00+00:00"),
    ("2026-03-08T01:30:00-06:00", ["2026-03-08T01:00:00-06:00", "2026-03-08T03:00:00-05:00"],
     "2026-03-08T08:00:00+00:00"),
])
def test_midnight_and_dst_use_elapsed_utc_hours(issue, times, expected):
    rows = weather.normalize_open_meteo_hourly({"hourly": {"time": times}}, issued_at=issue)
    assert len(rows) == 1
    assert rows[0]["target_time"] == expected
    assert rows[0]["horizon_hours"] == .5


def test_ambiguous_naive_local_hour_is_rejected():
    with pytest.raises(ValueError, match="Ambiguous"):
        weather.normalize_open_meteo_hourly({
            "timezone": "America/Chicago", "hourly": {"time": ["2026-11-01T01:00:00"]},
        }, issued_at="2026-11-01T00:00:00-05:00")


def test_no_upcoming_weather_is_unavailable_and_cached(monkeypatch):
    calls = []
    monkeypatch.setattr(main, "_LIVE_FEED_CACHE", {"expires": 0., "value": None})
    def empty(**kwargs):
        calls.append(kwargs)
        return []
    monkeypatch.setattr(main, "fetch_open_meteo_forecast", empty)
    first = main._cached_open_meteo_feed()
    assert first["status"] == "unavailable"
    assert first["next_hours"] == []
    assert calls[0]["issued_at"] == first["fetched_at"]
    assert main._cached_open_meteo_feed() == first
    assert len(calls) == 1


def test_weather_cache_expires_when_first_target_becomes_past(monkeypatch):
    class Clock(datetime):
        instant = datetime(2026, 12, 14, 15, 59, tzinfo=UTC)

        @classmethod
        def now(cls, tz=None):
            return cls.instant

    ticks = [100.0]
    calls = []
    monkeypatch.setattr(main, "datetime", Clock)
    monkeypatch.setattr(main.time, "monotonic", lambda: ticks[0])
    monkeypatch.setattr(main, "_LIVE_FEED_CACHE", {"expires": 0., "value": None})

    def fetch(**kwargs):
        calls.append(kwargs)
        hour = 16 if len(calls) == 1 else 17
        return [{"target_time": f"2026-12-14T{hour}:00:00+00:00"}]

    monkeypatch.setattr(main, "fetch_open_meteo_forecast", fetch)
    first = main._cached_open_meteo_feed(ttl_seconds=600)
    assert main._LIVE_FEED_CACHE["expires"] == 160.0
    assert main._cached_open_meteo_feed() == first
    Clock.instant = datetime(2026, 12, 14, 16, 0, 1, tzinfo=UTC)
    ticks[0] = 161.0
    refreshed = main._cached_open_meteo_feed()
    assert refreshed["next_hours"][0]["target_time"] == "2026-12-14T17:00:00+00:00"
    assert len(calls) == 2
