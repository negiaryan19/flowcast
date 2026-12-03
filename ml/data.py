"""Cleaning and leakage-safe feature preparation for one-hour forecasts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from numbers import Integral
from pathlib import Path

import numpy as np
import pandas as pd

REQUIRED_COLUMNS = {
    "holiday",
    "temp",
    "rain_1h",
    "snow_1h",
    "clouds_all",
    "date_time",
    "traffic_volume",
}

FEATURE_COLUMNS = [
    "temp",
    "rain_1h",
    "snow_1h",
    "clouds_all",
    "is_holiday",
    "hour_sin",
    "hour_cos",
    "dow_sin",
    "dow_cos",
    "month_sin",
    "month_cos",
    "volume_now",
    "volume_lag_24h",
    "volume_lag_168h",
    "volume_mean_6h",
    "volume_mean_24h",
]


@dataclass(frozen=True)
class SplitData:
    train: pd.DataFrame
    validation: pd.DataFrame
    test: pd.DataFrame
    calibration: pd.DataFrame | None = None

    def periods(self) -> dict[str, pd.DataFrame]:
        periods = {"train": self.train, "validation": self.validation}
        if self.calibration is not None:
            periods["calibration"] = self.calibration
        return {**periods, "test": self.test}


def load_raw(path: Path | str) -> pd.DataFrame:
    # "None" is the dataset's real non-holiday label, not a missing value.
    frame = pd.read_csv(path, keep_default_na=False)
    missing = REQUIRED_COLUMNS - set(frame.columns)
    if missing:
        raise ValueError(f"Dataset is missing required columns: {sorted(missing)}")
    return frame


def clean_hourly(raw: pd.DataFrame) -> pd.DataFrame:
    """Collapse repeated weather rows and create a regular hourly series."""
    frame = raw.copy()
    frame["date_time"] = pd.to_datetime(frame["date_time"], errors="coerce")
    numeric = ["temp", "rain_1h", "snow_1h", "clouds_all", "traffic_volume"]
    for column in numeric:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame = frame.dropna(subset=["date_time", "traffic_volume"])

    # Reject invalid weather before aggregating duplicate timestamp records.
    weather_ranges = {
        "temp": (180, 330),
        "rain_1h": (0, 300),
        "snow_1h": (0, 100),
        "clouds_all": (0, 100),
    }
    for column, (lower, upper) in weather_ranges.items():
        frame.loc[~frame[column].between(lower, upper), column] = np.nan
    frame["holiday"] = frame["holiday"].fillna("None").replace("", "None")

    hourly = (
        frame.groupby("date_time", sort=True)
        .agg(
            temp=("temp", "mean"),
            rain_1h=("rain_1h", "max"),
            snow_1h=("snow_1h", "max"),
            clouds_all=("clouds_all", "mean"),
            holiday=("holiday", lambda values: next((v for v in values if v != "None"), "None")),
            traffic_volume=("traffic_volume", "median"),
            source_rows=("traffic_volume", "size"),
        )
        .sort_index()
    )

    full_index = pd.date_range(hourly.index.min(), hourly.index.max(), freq="h")
    hourly = hourly.reindex(full_index)
    hourly.index.name = "date_time"
    hourly["observed"] = hourly["traffic_volume"].notna()

    weather = ["temp", "rain_1h", "snow_1h", "clouds_all"]
    # Carry only already-observed weather through short gaps. Leading gaps and
    # gaps longer than three hours remain missing and are excluded by features.
    # Interpolation and backfill would leak observations from after issue time.
    hourly[weather] = hourly[weather].ffill(limit=3)
    hourly["holiday"] = hourly["holiday"].fillna("None")
    hourly["source_rows"] = hourly["source_rows"].fillna(0).astype(int)

    return hourly


def build_features(hourly: pd.DataFrame, horizon: int = 1) -> pd.DataFrame:
    if isinstance(horizon, bool) or not isinstance(horizon, Integral):
        raise ValueError("Forecast horizon must be an integer number of hours")
    if horizon < 1:
        raise ValueError("Forecast horizon must be at least one hour")
    if horizon > 168:
        raise ValueError("Forecast horizon must be at most 168 hours for the weekly baseline")

    if not isinstance(hourly.index, pd.DatetimeIndex) or not hourly.index.is_unique:
        raise ValueError("Features require unique hourly timestamps; clean duplicates first")
    if hourly.empty or not hourly.index.is_monotonic_increasing:
        raise ValueError("Features require non-empty chronologically ordered observations")
    if not (hourly.index == hourly.index.floor("h")).all():
        raise ValueError("Observations must be aligned to whole hours")
    # Shifts represent elapsed hours, never positions in a series with missing hours.
    data = hourly.reindex(pd.date_range(hourly.index.min(), hourly.index.max(), freq="h"))
    data["observed"] = data["traffic_volume"].notna()
    index = data.index
    data["is_holiday"] = (data["holiday"] != "None").astype(int)
    data["hour_sin"] = np.sin(2 * np.pi * index.hour / 24)
    data["hour_cos"] = np.cos(2 * np.pi * index.hour / 24)
    data["dow_sin"] = np.sin(2 * np.pi * index.dayofweek / 7)
    data["dow_cos"] = np.cos(2 * np.pi * index.dayofweek / 7)
    data["month_sin"] = np.sin(2 * np.pi * (index.month - 1) / 12)
    data["month_cos"] = np.cos(2 * np.pi * (index.month - 1) / 12)
    data["volume_now"] = data["traffic_volume"]
    data["volume_lag_24h"] = data["traffic_volume"].shift(24)
    data["volume_lag_168h"] = data["traffic_volume"].shift(168)
    data["volume_mean_6h"] = data["traffic_volume"].rolling(6, min_periods=6).mean()
    data["volume_mean_24h"] = data["traffic_volume"].rolling(24, min_periods=24).mean()
    data["persistence_baseline"] = data["traffic_volume"]
    data["seasonal_baseline"] = data["traffic_volume"].shift(168 - horizon)
    data["target"] = data["traffic_volume"].shift(-horizon)
    data["target_time"] = index + timedelta(hours=int(horizon))
    data["issue_time"] = index

    keep = FEATURE_COLUMNS + [
        "persistence_baseline",
        "seasonal_baseline",
        "target",
        "target_time",
        "issue_time",
        "observed",
    ]
    return data[keep].dropna(
        subset=FEATURE_COLUMNS + ["persistence_baseline", "seasonal_baseline", "target"]
    )


def chronological_split(
    features: pd.DataFrame,
    train_fraction: float = 0.70,
    validation_fraction: float = 0.075,
    calibration_fraction: float = 0.075,
) -> SplitData:
    fractions = (train_fraction, validation_fraction, calibration_fraction)
    if any(not 0 < fraction < 1 for fraction in fractions):
        raise ValueError("Split fractions must be between zero and one")
    if sum(fractions) >= 1:
        raise ValueError("Training, validation and calibration must leave a test period")
    if not features.index.is_unique or not features.index.is_monotonic_increasing:
        raise ValueError("Split requires unique chronologically ordered issue times")
    if "target_time" not in features:
        raise ValueError("Split requires target_time to check label availability")

    train_end = int(len(features) * train_fraction)
    validation_end = int(len(features) * (train_fraction + validation_fraction))
    calibration_end = int(len(features) * sum(fractions))
    partitions = [
        features.iloc[:train_end].copy(),
        features.iloc[train_end:validation_end].copy(),
        features.iloc[validation_end:calibration_end].copy(),
        features.iloc[calibration_end:].copy(),
    ]
    if any(frame.empty for frame in partitions):
        raise ValueError("Not enough data for four chronological partitions")
    for i in range(3):
        # A label equal to the next issue time is also excluded: the fit and
        # calibration must be complete strictly before that forecast is issued.
        cutoff = partitions[i + 1].index.min()
        partitions[i] = partitions[i].loc[partitions[i]["target_time"] < cutoff].copy()
    if any(frame.empty for frame in partitions):
        raise ValueError("Not enough data after purging unavailable future labels")
    return SplitData(
        train=partitions[0],
        validation=partitions[1],
        calibration=partitions[2],
        test=partitions[3],
    )
