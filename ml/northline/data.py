"""Reproducible Northline ingestion. Never impute evaluation ground truth.

Sensor timestamps denote window starts. A reading is available 30 minutes later;
hourly weather is conservatively available one hour after its timestamp.
"""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

FILES = ("traffic_sensor_log.csv", "weather_observations.csv", "calendar_events.csv")
CLASSES = ("Free-flow", "Moderate", "Heavy", "Severe")
STATIC = ["road_name", "latitude", "longitude", "weather_station_id", "road_capacity"]


def _require(frame, columns, name):
    missing = sorted(set(columns) - set(frame.columns))
    if missing:
        raise ValueError(f"{name}: missing columns {missing}")


def _timestamp(frame, date_format):
    return pd.to_datetime(
        frame["date"] + " " + frame["time"], format=date_format + " %H:%M", errors="coerce"
    )


def prepare(source: Path):
    """Return complete segment grid, quality report and auditable rejected records."""
    traffic, weather, calendar = [pd.read_csv(source / name) for name in FILES]
    _require(
        traffic,
        [
            "road_id",
            "date",
            "time",
            "traffic_volume",
            "avg_speed",
            "occupancy",
            "congestion_level",
            "travel_time",
            "accident_count",
            "vehicle_type_dist",
            *STATIC,
        ],
        FILES[0],
    )
    _require(
        weather,
        [
            "station_id",
            "date",
            "time",
            "weather_condition",
            "temperature",
            "rainfall",
            "visibility",
        ],
        FILES[1],
    )
    _require(calendar, ["date", "public_holiday", "event_flag", "roadwork_flag"], FILES[2])
    report = {
        "schema_version": 1,
        "sources": {
            name: {
                "sha256": hashlib.sha256((source / name).read_bytes()).hexdigest(),
                "rows": len(frame),
            }
            for name, frame in zip(FILES, (traffic, weather, calendar), strict=True)
        },
        "missing_before": {column: int(value) for column, value in traffic.isna().sum().items()},
    }
    rejected = []
    traffic["source_row"] = np.arange(len(traffic)) + 2
    traffic["timestamp"] = _timestamp(traffic, "%Y-%m-%d")
    bad = (
        traffic.timestamp.isna()
        | traffic.road_id.isna()
        | traffic.timestamp.dt.minute.mod(30).ne(0)
    )
    for row in traffic.loc[bad, "source_row"]:
        rejected.append({"source_row": int(row), "reason": "invalid traffic key"})
    traffic = traffic.loc[~bad].copy()
    # Stable most-complete record wins, original file order breaks ties.
    traffic["completeness"] = traffic.notna().sum(axis=1)
    traffic = traffic.sort_values("completeness", ascending=False, kind="stable")
    duplicates = traffic.duplicated(["road_id", "timestamp"])
    report["duplicates_removed"] = int(duplicates.sum())
    for row in traffic.loc[duplicates, "source_row"]:
        rejected.append({"source_row": int(row), "reason": "duplicate segment timestamp"})
    traffic = traffic.loc[~duplicates].sort_values(["road_id", "timestamp"]).copy()
    if traffic.empty:
        raise ValueError("No valid traffic observations")
    metadata = traffic.groupby("road_id")[STATIC]
    if (metadata.nunique(dropna=False) > 1).any().any():
        raise ValueError("Conflicting segment metadata; resolve before modelling")
    report["invalid_values"] = {}
    rules = {
        "traffic_volume": (0, np.inf),
        "avg_speed": (0, 200),
        "occupancy": (0, 100),
        "travel_time": (0.000001, np.inf),
        "accident_count": (0, np.inf),
        "road_capacity": (0.000001, np.inf),
    }
    for column, (low, high) in rules.items():
        values = pd.to_numeric(traffic[column], errors="coerce")
        invalid = traffic[column].notna() & (~values.between(low, high) | ~np.isfinite(values))
        if column == "accident_count":
            invalid |= values.notna() & values.mod(1).ne(0)
        report["invalid_values"][column] = int(invalid.sum())
        for row in traffic.loc[invalid, "source_row"]:
            rejected.append({"source_row": int(row), "reason": f"invalid {column}"})
        traffic[column] = values.mask(invalid)
    shares = []
    for row in traffic.itertuples():
        try:
            value = json.loads(row.vehicle_type_dist)
            parts = [float(value[key]) for key in ("2W", "Car", "LCV", "HCV")]
            if not all(0 <= item <= 1 for item in parts) or abs(sum(parts) - 1) > 0.02:
                raise ValueError("invalid shares")
        except (TypeError, ValueError, KeyError):
            rejected.append({"source_row": int(row.source_row), "reason": "invalid vehicle shares"})
            parts = [np.nan] * 4
        shares.append(parts)
    traffic[["share_2w", "share_car", "share_lcv", "share_hcv"]] = shares
    traffic["congestion_level"] = traffic.congestion_level.astype(object)
    invalid_label = traffic.congestion_level.notna() & ~traffic.congestion_level.isin(CLASSES)
    for row in traffic.loc[invalid_label, "source_row"]:
        rejected.append({"source_row": int(row), "reason": "unknown congestion category"})
    traffic.loc[invalid_label, "congestion_level"] = np.nan
    ratio = traffic.traffic_volume / (traffic.road_capacity / 2)
    derived = pd.cut(ratio, [-np.inf, 0.5, 0.8, 1, np.inf], labels=CLASSES, right=False)
    missing = traffic.congestion_level.isna()
    traffic["congestion_label_source"] = np.where(missing, "unavailable", "supplied")
    fill = missing & derived.notna()
    traffic.loc[fill, "congestion_level"] = derived[fill].astype(str)
    traffic.loc[fill, "congestion_label_source"] = "derived_from_recorded_volume"
    report["congestion_labels_derived"] = int(fill.sum())
    report["congestion_label_disagreements"] = int(
        ((~missing) & derived.notna() & traffic.congestion_level.ne(derived)).sum()
    )
    segments = traffic.road_id.unique()
    timestamps = pd.date_range(traffic.timestamp.min(), traffic.timestamp.max(), freq="30min")
    grid = pd.MultiIndex.from_product([segments, timestamps], names=["road_id", "timestamp"])
    meta = traffic.groupby("road_id")[STATIC].first()
    frame = traffic.set_index(["road_id", "timestamp"]).reindex(grid).reset_index()
    frame["observed_window"] = frame.source_row.notna()
    for column in STATIC:
        frame[column] = frame.road_id.map(meta[column])
    frame["date"] = frame.timestamp.dt.strftime("%Y-%m-%d")
    frame["time"] = frame.timestamp.dt.strftime("%H:%M")
    weather["weather_timestamp"] = _timestamp(weather, "%d/%m/%Y")
    weather["weather_source_row"] = np.arange(len(weather)) + 2
    if (
        weather.weather_timestamp.isna().any()
        or weather.station_id.isna().any()
        or weather.weather_timestamp.dt.minute.ne(0).any()
        or weather.duplicated(["station_id", "weather_timestamp"]).any()
    ):
        raise ValueError("Invalid or duplicate weather keys; cannot safely join")
    normalized = (
        weather.weather_condition.str.strip()
        .str.lower()
        .replace({"rainy": "rain", "foggy": "fog", "overcast": "cloudy"})
    )
    report["unknown_weather_categories"] = int(
        (~normalized.isin(["clear", "cloudy", "rain", "fog"])).sum()
    )
    weather["weather_condition"] = normalized.where(
        normalized.isin(["clear", "cloudy", "rain", "fog"])
    )
    for row in weather.loc[weather.weather_condition.isna(), "weather_source_row"]:
        rejected.append(
            {"source_row": int(row), "source_file": FILES[1], "reason": "unknown weather category"}
        )
    report["weather_missing_before"] = {
        key: int(value) for key, value in weather.isna().sum().items()
    }
    for column in ("temperature", "rainfall", "visibility"):
        values = pd.to_numeric(weather[column], errors="coerce")
        valid = np.isfinite(values)
        if column != "temperature":
            valid &= values.ge(0)
        else:
            valid &= values.between(-90, 60)
        for row in weather.loc[~valid & weather[column].notna(), "weather_source_row"]:
            rejected.append(
                {"source_row": int(row), "source_file": FILES[1], "reason": f"invalid {column}"}
            )
        weather[column] = values.where(valid)
    # Observation join is for analysis only. Features use a separate availability join.
    weather = weather.drop(columns=["date", "time", "weather_source_row"])
    frame["weather_timestamp"] = frame.timestamp.dt.floor("h")
    frame = frame.merge(
        weather,
        left_on=["weather_station_id", "weather_timestamp"],
        right_on=["station_id", "weather_timestamp"],
        how="left",
        validate="many_to_one",
        indicator="weather_join",
    )
    calendar["date"] = pd.to_datetime(calendar.date, format="%Y-%m-%d", errors="raise").dt.strftime(
        "%Y-%m-%d"
    )
    if calendar.date.duplicated().any():
        raise ValueError("Duplicate calendar dates")
    if not calendar[["public_holiday", "event_flag", "roadwork_flag"]].isin([0, 1]).all().all():
        raise ValueError("Calendar flags must be zero or one")
    frame = frame.merge(
        calendar, on="date", how="left", validate="many_to_one", indicator="calendar_join"
    )
    report.update(
        {
            "segments": len(segments),
            "grid_rows": len(frame),
            "missing_windows": int((~frame.observed_window).sum()),
            "range": [str(timestamps.min()), str(timestamps.max())],
            "weather_join_coverage": float(frame.weather_join.eq("both").mean()),
            "calendar_join_coverage": float(frame.calendar_join.eq("both").mean()),
            "missing_after": {key: int(value) for key, value in frame.isna().sum().items()},
            "policy": {
                "targets": "Never imputed; missing labels excluded per task",
                "congestion": "Only missing labels derived using documented V/C bands",
                "weather": "EDA joins same hour; forecasting waits until hour end",
                "sensor": "Window-start observation available at window end",
                "outliers": "Physical range rejection; statistical extremes retained",
                "provenance": "Supplied assignment data; real-world provenance unverified",
            },
        }
    )
    report["descriptive_outliers"] = {}
    for column in ("traffic_volume", "avg_speed", "occupancy", "travel_time"):
        values = frame[column]
        q1, q3 = values.quantile([0.25, 0.75])
        iqr = q3 - q1
        report["descriptive_outliers"][column] = {
            "iqr_flags": int((values.lt(q1 - 1.5 * iqr) | values.gt(q3 + 1.5 * iqr)).sum()),
            "zscore_flags": int(((values - values.mean()).abs() > 3 * values.std()).sum()),
            "policy": "Descriptive audit only; extremes retained, never used as model features",
        }
    for entry in rejected:
        entry.setdefault("source_file", FILES[0])
    return frame, report, pd.DataFrame(rejected, columns=["source_file", "source_row", "reason"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("data/processed/northline"))
    args = parser.parse_args()
    frame, report, rejected = prepare(args.source)
    args.output.mkdir(parents=True, exist_ok=True)
    frame.to_csv(args.output / "observations.csv", index=False)
    rejected.to_csv(args.output / "rejected.csv", index=False)
    (args.output / "quality.json").write_text(json.dumps(report, indent=2) + "\n")
    summary = ("segments", "grid_rows", "missing_windows", "duplicates_removed")
    print(json.dumps({key: report[key] for key in summary}, indent=2))


if __name__ == "__main__":
    main()
