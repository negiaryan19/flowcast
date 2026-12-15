"""Open-Meteo weather forecast adapter aligned with FlowCast model features."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
KELVIN_OFFSET = 273.15


def _as_float(value: Any, default: float = 0.0) -> float:
    return default if value is None else float(value)


def _utc_time(value: datetime | str | int | float, timezone: str = "UTC") -> datetime:
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, UTC)
    parsed = datetime.fromisoformat(value) if isinstance(value, str) else value
    if parsed.tzinfo is None:
        zone = ZoneInfo(timezone)
        # Naive repeated/skipped DST hours cannot identify an instant reliably.
        first, second = parsed.replace(tzinfo=zone, fold=0), parsed.replace(tzinfo=zone, fold=1)
        if first.utcoffset() != second.utcoffset():
            raise ValueError("Ambiguous local weather timestamp; use UTC or an explicit offset")
        parsed = first
    return parsed.astimezone(UTC)


def normalize_open_meteo_hourly(
    payload: Mapping[str, Any],
    *,
    issued_at: datetime | str | None = None,
    max_horizon_hours: int = 24,
) -> list[dict[str, Any]]:
    """Normalize Open-Meteo hourly arrays into leakage-free issue/target forecast rows."""
    if max_horizon_hours < 0:
        raise ValueError("max_horizon_hours must be non-negative")
    hourly = payload.get("hourly")
    if not isinstance(hourly, Mapping):
        raise ValueError("Open-Meteo payload is missing an hourly object")
    times = hourly.get("time") or []
    if not times:
        raise ValueError("Open-Meteo payload contains no hourly timestamps")

    source_timezone = str(payload.get("timezone") or "UTC")
    parsed_times = [_utc_time(item, source_timezone) for item in times]
    issue_dt = _utc_time(issued_at, source_timezone) if issued_at is not None else datetime.now(UTC)

    temps = hourly.get("temperature_2m") or []
    rains = hourly.get("rain") or []
    snows = hourly.get("snowfall") or []
    clouds = hourly.get("cloud_cover") or []
    winds = hourly.get("wind_speed_10m") or []

    rows: list[dict[str, Any]] = []
    for idx, target_dt in enumerate(parsed_times):
        horizon_hours = (target_dt - issue_dt).total_seconds() / 3600.0
        if horizon_hours < 0 or horizon_hours > max_horizon_hours:
            continue
        temp_c = _as_float(temps[idx] if idx < len(temps) else None)
        rain_mm = max(0.0, _as_float(rains[idx] if idx < len(rains) else None))
        # Snow depth converted cm -> mm; this is not liquid-water equivalent.
        snow_mm = max(0.0, _as_float(snows[idx] if idx < len(snows) else None) * 10.0)
        cloud_pct = min(100.0, max(0.0, _as_float(clouds[idx] if idx < len(clouds) else None)))
        wind_kmh = max(0.0, _as_float(winds[idx] if idx < len(winds) else None))
        rows.append(
            {
                "source": "open-meteo",
                "issued_at": issue_dt.isoformat(),
                "target_time": target_dt.isoformat(),
                "timezone": "UTC",
                "snow_units": "mm snow depth",
                "horizon_hours": round(horizon_hours, 2),
                "temp": round(temp_c + KELVIN_OFFSET, 2),
                "temp_celsius": round(temp_c, 2),
                "rain_1h": round(rain_mm, 3),
                "snow_1h": round(snow_mm, 3),
                "clouds_all": round(cloud_pct, 1),
                "wind_speed_kmh": round(wind_kmh, 2),
            }
        )
    return rows


def fetch_open_meteo_forecast(
    latitude: float = 44.9537,
    longitude: float = -93.0900,
    *,
    forecast_days: int = 2,
    max_horizon_hours: int = 24,
    timeout: float = 15.0,
    timezone: str = "America/Chicago",
    issued_at: datetime | str | None = None,
) -> list[dict[str, Any]]:
    """Fetch hourly forecast weather for the target corridor without target-hour leakage."""
    issue_time = _utc_time(issued_at, timezone) if issued_at is not None else datetime.now(UTC)
    query = urlencode(
        {
            "latitude": latitude,
            "longitude": longitude,
            "hourly": "temperature_2m,rain,snowfall,cloud_cover,wind_speed_10m",
            "forecast_days": forecast_days,
            "timezone": "UTC",
            "timeformat": "unixtime",
        }
    )
    request = Request(
        f"{OPEN_METEO_FORECAST_URL}?{query}",
        headers={"Accept": "application/json", "User-Agent": "FlowCast/0.4.0"},
    )
    with urlopen(request, timeout=timeout) as response:
        payload = json.load(response)
    return normalize_open_meteo_hourly(
        payload,
        issued_at=issue_time,
        max_horizon_hours=max_horizon_hours,
    )
