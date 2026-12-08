"""Traffic detector, speed-flow parsing, and live prediction audit helpers."""

from __future__ import annotations

import math
import sqlite3
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def _parse_iso(timestamp: datetime | str) -> datetime:
    if isinstance(timestamp, datetime):
        return timestamp if timestamp.tzinfo is not None else timestamp.replace(tzinfo=UTC)
    parsed = datetime.fromisoformat(str(timestamp).replace("Z", "+00:00"))
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def compute_congestion_score(current_speed: float, free_flow_speed: float) -> tuple[float, str]:
    """Compute bounded speed-based congestion indicator and tier cleanly."""
    if not (math.isfinite(current_speed) and math.isfinite(free_flow_speed)):
        raise ValueError("Speed inputs must be finite")
    if free_flow_speed <= 0 or current_speed < 0:
        raise ValueError("free_flow_speed must be positive and current_speed non-negative")
    score = round(min(1.0, max(0.0, 1.0 - (current_speed / free_flow_speed))), 4)
    if score < 0.25:
        tier = "Low"
    elif score < 0.50:
        tier = "Moderate"
    elif score < 0.75:
        tier = "Heavy"
    else:
        tier = "Severe"
    return score, tier


def parse_mndot_stat_sample_xml(
    xml_text: str,
    *,
    received_at: datetime | str | None = None,
    stale_after_seconds: int = 300,
) -> dict[str, Any]:
    """Parse an MnDOT IRIS stat_sample XML document with explicit staleness metadata."""
    cleaned = xml_text.strip()
    if not cleaned:
        raise ValueError("Empty MnDOT XML payload")
    upper = cleaned[:512].upper()
    if "<!DOCTYPE" in upper or "<!ENTITY" in upper:
        raise ValueError("Unsafe XML document type declaration rejected")
    try:
        root = ET.fromstring(cleaned)
    except ET.ParseError as exc:
        raise ValueError("Malformed MnDOT XML payload") from exc

    raw_ts = root.attrib.get("time_stamp") or root.attrib.get("timestamp")
    if not raw_ts:
        raise ValueError("MnDOT XML payload is missing time_stamp")
    observed_dt = _parse_iso(raw_ts)
    received_dt = _parse_iso(received_at) if received_at is not None else datetime.now(UTC)
    latency_seconds = round(max(0.0, (received_dt - observed_dt).total_seconds()), 1)

    samples: list[dict[str, Any]] = []
    for elem in root.findall(".//sample"):
        sensor_id = elem.attrib.get("sensor") or elem.attrib.get("id")
        if not sensor_id:
            continue
        flow_raw = elem.attrib.get("flow")
        speed_raw = elem.attrib.get("speed")
        occ_raw = elem.attrib.get("occ")
        flow = float(flow_raw) if flow_raw not in (None, "", "UNKNOWN") else None
        speed = float(speed_raw) if speed_raw not in (None, "", "UNKNOWN") else None
        occ = float(occ_raw) if occ_raw not in (None, "", "UNKNOWN") else None
        if flow is not None and flow < 0:
            flow = None
        if speed is not None and speed < 0:
            speed = None
        if occ is not None and not 0.0 <= occ <= 100.0:
            occ = None
        samples.append(
            {
                "sensor_id": str(sensor_id),
                "volume_veh_per_hour": flow,
                "speed_mph": speed,
                "occupancy_pct": occ,
            }
        )

    return {
        "source": "mndot_iris",
        "observed_at": observed_dt.isoformat(),
        "received_at": received_dt.isoformat(),
        "feed_latency_seconds": latency_seconds,
        "is_stale": latency_seconds > stale_after_seconds,
        "sample_count": len(samples),
        "samples": samples,
    }


def parse_tomtom_flow_segment(
    payload: Mapping[str, Any],
    *,
    observed_at: datetime | str | None = None,
    received_at: datetime | str | None = None,
    stale_after_seconds: int = 300,
) -> dict[str, Any]:
    """Parse TomTom flowSegmentData strictly as speed/travel-time telemetry (no volume)."""
    segment = payload.get("flowSegmentData") if "flowSegmentData" in payload else payload
    if not isinstance(segment, Mapping):
        raise ValueError("TomTom payload is missing flowSegmentData")
    current_speed = float(segment["currentSpeed"])
    free_flow_speed = float(segment["freeFlowSpeed"])
    congestion_score, tier = compute_congestion_score(current_speed, free_flow_speed)
    received_dt = _parse_iso(received_at) if received_at is not None else datetime.now(UTC)
    observed_dt = _parse_iso(observed_at) if observed_at is not None else received_dt
    latency_seconds = round(max(0.0, (received_dt - observed_dt).total_seconds()), 1)

    return {
        "source": "tomtom_flow",
        "data_semantics": "speed_and_travel_time_only",
        "observed_at": observed_dt.isoformat(),
        "received_at": received_dt.isoformat(),
        "feed_latency_seconds": latency_seconds,
        "is_stale": latency_seconds > stale_after_seconds,
        "current_speed_kmh": round(current_speed, 2),
        "free_flow_speed_kmh": round(free_flow_speed, 2),
        "congestion_score": congestion_score,
        "congestion_tier": tier,
        "current_travel_seconds": float(segment.get("currentTravelTime", 0.0)),
        "free_flow_travel_seconds": float(segment.get("freeFlowTravelTime", 0.0)),
        "confidence": float(segment.get("confidence", 0.0)),
        "road_closure": bool(segment.get("roadClosure", False)),
        "volume_veh_per_hour": None,
    }


class LiveEvaluationStore:
    """Persist issued live predictions and score them only after observations arrive."""

    def __init__(self, db_path: Path | str = ":memory:") -> None:
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS live_predictions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                issue_time TEXT NOT NULL,
                target_time TEXT NOT NULL,
                horizon_hours INTEGER NOT NULL,
                model_version TEXT NOT NULL,
                predicted_volume REAL NOT NULL,
                lower_bound REAL,
                upper_bound REAL,
                source TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS live_observations (
                observed_time TEXT PRIMARY KEY,
                actual_volume REAL NOT NULL,
                source TEXT NOT NULL,
                feed_latency_seconds REAL NOT NULL
            );
            """
        )
        self._conn.commit()

    def record_prediction(
        self,
        issue_time: datetime | str,
        target_time: datetime | str,
        horizon_hours: int,
        model_version: str,
        predicted_volume: float,
        *,
        lower_bound: float | None = None,
        upper_bound: float | None = None,
        source: str = "live",
    ) -> None:
        issue_dt = _parse_iso(issue_time)
        target_dt = _parse_iso(target_time)
        if issue_dt >= target_dt:
            raise ValueError("issue_time must strictly precede target_time")
        self._conn.execute(
            """
            INSERT INTO live_predictions (
                issue_time, target_time, horizon_hours, model_version,
                predicted_volume, lower_bound, upper_bound, source
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                issue_dt.isoformat(),
                target_dt.isoformat(),
                int(horizon_hours),
                model_version,
                max(0.0, float(predicted_volume)),
                lower_bound,
                upper_bound,
                source,
            ),
        )
        self._conn.commit()

    def record_observation(
        self,
        observed_time: datetime | str,
        actual_volume: float,
        *,
        source: str = "mndot",
        feed_latency_seconds: float = 0.0,
    ) -> None:
        obs_dt = _parse_iso(observed_time)
        self._conn.execute(
            """
            INSERT INTO live_observations (
                observed_time, actual_volume, source, feed_latency_seconds
            ) VALUES (?, ?, ?, ?)
            ON CONFLICT(observed_time) DO UPDATE SET
                actual_volume=excluded.actual_volume,
                source=excluded.source,
                feed_latency_seconds=excluded.feed_latency_seconds
            """,
            (
                obs_dt.isoformat(),
                max(0.0, float(actual_volume)),
                source,
                float(feed_latency_seconds),
            ),
        )
        self._conn.commit()

    def evaluate_recent(self, limit: int = 200) -> dict[str, Any]:
        rows = self._conn.execute(
            """
            SELECT p.issue_time, p.target_time, p.predicted_volume, p.lower_bound,
                   p.upper_bound, o.actual_volume, o.feed_latency_seconds
            FROM live_predictions p
            JOIN live_observations o ON p.target_time = o.observed_time
            ORDER BY p.target_time DESC
            LIMIT ?
            """,
            (int(limit),),
        ).fetchall()
        total_predictions = self._conn.execute(
            "SELECT COUNT(*) FROM live_predictions"
        ).fetchone()[0]
        latest_latency = self._conn.execute(
            "SELECT feed_latency_seconds FROM live_observations ORDER BY observed_time DESC LIMIT 1"
        ).fetchone()
        matched = len(rows)
        if not matched:
            return {
                "matched_count": 0,
                "pending_count": int(total_predictions),
                "mae": None,
                "rmse": None,
                "bias": None,
                "interval_coverage_pct": None,
                "latest_feed_latency_seconds": (
                    float(latest_latency[0]) if latest_latency is not None else None
                ),
            }
        errors = [float(r["predicted_volume"]) - float(r["actual_volume"]) for r in rows]
        bounded = [
            r for r in rows if r["lower_bound"] is not None and r["upper_bound"] is not None
        ]
        coverage = (
            round(
                sum(
                    float(r["lower_bound"]) <= float(r["actual_volume"]) <= float(r["upper_bound"])
                    for r in bounded
                )
                / len(bounded)
                * 100.0,
                2,
            )
            if bounded
            else None
        )
        return {
            "matched_count": matched,
            "pending_count": max(0, int(total_predictions) - matched),
            "mae": round(sum(abs(e) for e in errors) / matched, 2),
            "rmse": round((sum(e * e for e in errors) / matched) ** 0.5, 2),
            "bias": round(sum(errors) / matched, 2),
            "interval_coverage_pct": coverage,
            "latest_feed_latency_seconds": (
                float(latest_latency[0]) if latest_latency is not None else None
            ),
        }

    def close(self) -> None:
        self._conn.close()
