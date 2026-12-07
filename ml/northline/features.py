"""Causal features and globally chronological, purged Northline partitions."""

import numpy as np
import pandas as pd

from ml.northline import HORIZONS_MINUTES
from ml.northline.config import load_config
from ml.northline.data import (
    SENSOR_INPUT_COLUMNS,
    apply_causal_imputation,
    apply_iqr_bounds,
    fit_iqr_bounds,
)

TARGETS = ("traffic_volume", "avg_speed", "travel_time", "congestion_level", "accident_risk")


def build_features(
    observations: pd.DataFrame,
    horizon_minutes: int,
    causal_ffill_windows: int | None = None,
    iqr_bounds: dict[str, tuple[float, float]] | None = None,
):
    """Issue time is the end of the latest completed 30-minute observation.

    Target time denotes the START of a future window at issue + horizon. Target
    availability is target + 30min. Missing windows stay in the grid, so shifts
    represent elapsed time rather than the next available observation. Optional
    causal imputation and training-fitted IQR caps act strictly on past input
    features and never modify ground-truth target labels.
    """
    if horizon_minutes not in HORIZONS_MINUTES:
        raise ValueError(f"Unsupported horizon: {horizon_minutes}")
    cfg_root = load_config()
    clean_cfg = cfg_root["cleaning"]
    if causal_ffill_windows is None:
        imp_cfg = clean_cfg["causal_imputation"]
        causal_ffill_windows = int(imp_cfg["max_gap_windows"]) if imp_cfg["enabled"] else 0
    data = observations.copy()
    data["timestamp"] = pd.to_datetime(data.timestamp)
    data = data.sort_values(["road_id", "timestamp"]).reset_index(drop=True)
    if data.duplicated(["road_id", "timestamp"]).any():
        raise ValueError("Duplicate segment timestamps")
    spacing = data.groupby("road_id").timestamp.diff().dropna()
    if not spacing.eq(pd.Timedelta(minutes=30)).all():
        raise ValueError("Features require the complete half-hour segment grid")
    sensor_data = data.copy()
    if iqr_bounds is not None:
        sensor_data, _ = apply_iqr_bounds(sensor_data, iqr_bounds)
    if causal_ffill_windows > 0:
        sensor_data, _ = apply_causal_imputation(
            sensor_data, max_gap_windows=causal_ffill_windows
        )
    sensor_group = sensor_data.groupby("road_id", sort=False)
    group = data.groupby("road_id", sort=False)
    result = data[["road_id"]].copy()
    result["issue_time"] = data.timestamp + pd.Timedelta(minutes=30)
    result["target_time"] = result.issue_time + pd.Timedelta(minutes=horizon_minutes)
    result["target_available_time"] = result.target_time + pd.Timedelta(minutes=30)
    result["horizon_minutes"] = horizon_minutes
    features = ["road_id"]
    for column in ("traffic_volume", "avg_speed", "occupancy", "travel_time", "accident_count"):
        for lag in (0, 1, 2, 48, 336):
            name = f"{column}_lag_{lag}"
            result[name] = sensor_group[column].shift(lag)
            features.append(name)
        for window in (4, 8):
            name = f"{column}_mean_{window}"
            result[name] = sensor_group[column].transform(
                lambda values, size=window: values.rolling(size, min_periods=1).mean()
            )
            features.append(name)
            if column in ("traffic_volume", "avg_speed"):
                std_name = f"{column}_std_{window}"
                result[std_name] = sensor_group[column].transform(
                    lambda values, size=window: values.rolling(size, min_periods=2).std()
                )
                features.append(std_name)
    if causal_ffill_windows > 0:
        for column in SENSOR_INPUT_COLUMNS:
            flag = f"{column}_imputed_flag"
            if flag in sensor_data.columns:
                result[flag] = sensor_data[flag].to_numpy()
                features.append(flag)
    for column in ("road_capacity", "public_holiday", "event_flag", "roadwork_flag"):
        result[column] = data[column]
        features.append(column)
    for column in ("share_2w", "share_car", "share_lcv", "share_hcv", "signal_timing"):
        result[column] = (
            pd.to_numeric(data[column], errors="coerce") if column in data.columns else np.nan
        )
        features.append(column)
    vc_ratio = sensor_data.traffic_volume / (sensor_data.road_capacity / 2)
    result["volume_capacity_ratio"] = vc_ratio
    features.append("volume_capacity_ratio")
    vc_group = vc_ratio.groupby(sensor_data["road_id"], sort=False)
    for lag in (0, 1, 2, 48, 336):
        name = f"vc_ratio_lag_{lag}"
        result[name] = vc_group.shift(lag)
        features.append(name)
    for window in (4, 8):
        name = f"vc_ratio_mean_{window}"
        result[name] = vc_group.transform(
            lambda values, size=window: values.rolling(size, min_periods=1).mean()
        )
        features.append(name)
    result["vc_ratio_std_4"] = vc_group.transform(
        lambda values: values.rolling(4, min_periods=2).std()
    )
    result["vc_diff_1"] = result["vc_ratio_lag_0"] - result["vc_ratio_lag_1"]
    result["vc_diff_48"] = result["vc_ratio_lag_0"] - result["vc_ratio_lag_48"]
    result["speed_drop_1"] = result["avg_speed_lag_0"] - result["avg_speed_lag_1"]
    result["speed_drop_48"] = result["avg_speed_lag_0"] - result["avg_speed_lag_48"]
    result["occupancy_diff_1"] = result["occupancy_lag_0"] - result["occupancy_lag_1"]
    # Same issue-time cross-segment corridor state never reads future timestamps.
    result["corridor_mean_vc"] = result.groupby("issue_time")["volume_capacity_ratio"].transform(
        "mean"
    )
    result["corridor_mean_speed"] = result.groupby("issue_time")["avg_speed_lag_0"].transform(
        "mean"
    )
    result["corridor_accident_rate"] = result.groupby("issue_time")[
        "accident_count_lag_0"
    ].transform("mean")
    result["accident_count_mean_48"] = sensor_group["accident_count"].transform(
        lambda values: values.rolling(48, min_periods=1).mean()
    )
    result["speed_anomaly_z"] = (
        result["avg_speed_lag_0"] - result["avg_speed_mean_8"]
    ) / result["avg_speed_std_8"].clip(lower=1.0)
    features += [
        "vc_ratio_std_4",
        "vc_diff_1",
        "vc_diff_48",
        "speed_drop_1",
        "speed_drop_48",
        "occupancy_diff_1",
        "corridor_mean_vc",
        "corridor_mean_speed",
        "corridor_accident_rate",
        "accident_count_mean_48",
        "speed_anomaly_z",
    ]
    # Hourly accumulated weather is unavailable until the following clock hour.
    weather_columns = [
        "weather_station_id",
        "weather_timestamp",
        "temperature",
        "rainfall",
        "visibility",
        "weather_condition",
    ]
    weather = (
        data[weather_columns].drop_duplicates(["weather_station_id", "weather_timestamp"]).copy()
    )
    cfg = load_config()["features"]
    weather["weather_available_time"] = pd.to_datetime(weather.weather_timestamp) + pd.Timedelta(
        hours=int(cfg["weather_delay_hours"])
    )
    left = result[["issue_time"]].assign(
        weather_station_id=data.weather_station_id, row_id=np.arange(len(data))
    )
    joined = pd.merge_asof(
        left.sort_values("issue_time"),
        weather.sort_values("weather_available_time"),
        left_on="issue_time",
        right_on="weather_available_time",
        by="weather_station_id",
        tolerance=pd.Timedelta(hours=int(cfg["weather_tolerance_hours"])),
        direction="backward",
    ).sort_values("row_id")
    for column in ("temperature", "rainfall", "visibility", "weather_condition"):
        result[column] = joined[column].to_numpy()
        features.append(column)
    result["weather_available_time"] = joined.weather_available_time.to_numpy()
    res_group = result.groupby("road_id", sort=False)
    result["rainfall_mean_4"] = res_group["rainfall"].transform(
        lambda values: values.rolling(4, min_periods=1).mean()
    )
    result["visibility_min_4"] = res_group["visibility"].transform(
        lambda values: values.rolling(4, min_periods=1).min()
    )
    result["vc_x_rainfall"] = result["volume_capacity_ratio"] * result["rainfall"].fillna(0.0)
    result["speed_vc_ratio"] = result["avg_speed_lag_0"] / result[
        "volume_capacity_ratio"
    ].clip(lower=0.05)
    result["severe_vc_lag0"] = (
        result["volume_capacity_ratio"].ge(1.0).astype(float).where(
            result["volume_capacity_ratio"].notna()
        )
    )
    result["rain_flag"] = result.rainfall.gt(0).astype(float).where(result.rainfall.notna())
    result["low_visibility"] = (
        result.visibility.lt(1000).astype(float).where(result.visibility.notna())
    )
    result["weekend"] = result.target_time.dt.dayofweek.ge(5).astype(float)
    result["peak_period"] = result.target_time.dt.hour.isin(cfg["peak_hours"]).astype(float)
    result["target_hour"] = result.target_time.dt.hour + result.target_time.dt.minute / 60.0
    result["holiday_peak"] = result.public_holiday * result.peak_period
    result["vc_x_peak"] = result["volume_capacity_ratio"] * result["peak_period"]
    result["rain_x_vc"] = result["rain_flag"] * result["volume_capacity_ratio"]
    result["low_vis_x_peak"] = result["low_visibility"] * result["peak_period"]
    result["rain_x_hcv"] = result["rain_flag"] * result["share_hcv"]
    result["capacity_headroom"] = sensor_data.road_capacity / 2 - sensor_data.traffic_volume
    features += [
        "rainfall_mean_4",
        "visibility_min_4",
        "vc_x_rainfall",
        "speed_vc_ratio",
        "severe_vc_lag0",
        "rain_flag",
        "low_visibility",
        "weekend",
        "peak_period",
        "target_hour",
        "holiday_peak",
        "vc_x_peak",
        "rain_x_vc",
        "low_vis_x_peak",
        "rain_x_hcv",
        "capacity_headroom",
    ]
    calendar = {}
    for period, values in (
        (24, result.target_time.dt.hour + result.target_time.dt.minute / 60),
        (7, result.target_time.dt.dayofweek),
    ):
        for operation, function in (("sin", np.sin), ("cos", np.cos)):
            name = f"calendar_{period}_{operation}"
            calendar[name] = function(2 * np.pi * values / period)
            features.append(name)
    result = pd.concat([result.copy(), pd.DataFrame(calendar, index=result.index)], axis=1)
    steps = horizon_minutes // 30 + 1
    if 48 - steps < 1:
        raise ValueError("Target-aligned diurnal lag requires at least 1 step of lookback")
    # Target-aligned same-hour lags from >=21.5h / ~7d before issue_time are strictly past-only.
    diurnal = pd.DataFrame(
        {
            "target_yesterday_volume": sensor_group["traffic_volume"].shift(48 - steps),
            "target_yesterday_speed": sensor_group["avg_speed"].shift(48 - steps),
            "target_yesterday_vc": vc_group.shift(48 - steps),
            "target_lastweek_volume": sensor_group["traffic_volume"].shift(336 - steps),
            "target_lastweek_speed": sensor_group["avg_speed"].shift(336 - steps),
            "target_lastweek_vc": vc_group.shift(336 - steps),
            "diurnal_vc_ramp": vc_group.shift(48 - steps) - vc_group.shift(48),
            "lastweek_vc_ramp": vc_group.shift(336 - steps) - vc_group.shift(336),
        },
        index=result.index,
    )
    diurnal["expected_vc_from_ramp"] = (
        result["volume_capacity_ratio"] + diurnal["diurnal_vc_ramp"]
    )
    diurnal["expected_vc_from_week_ramp"] = (
        result["volume_capacity_ratio"] + diurnal["lastweek_vc_ramp"]
    )
    diurnal["diurnal_vc_avg"] = 0.5 * (
        diurnal["target_yesterday_vc"] + diurnal["target_lastweek_vc"]
    )
    diurnal["diurnal_expected_avg_ramp"] = 0.5 * (
        diurnal["expected_vc_from_ramp"] + diurnal["expected_vc_from_week_ramp"]
    )
    result = pd.concat([result, diurnal], axis=1)
    features += list(diurnal.columns)
    for column in TARGETS:
        raw_column = "accident_count" if column == "accident_risk" else column
        target = group[raw_column].shift(-steps)
        if column == "accident_risk":
            target = target.gt(0).astype(float).where(target.notna())
        result[f"target_{column}"] = target
        result[f"persistence_{column}"] = data[raw_column]
        if column == "accident_risk":
            result[f"persistence_{column}"] = (
                data.accident_count.gt(0).astype(float).where(data.accident_count.notna())
            )
        seasonal = group[raw_column].shift(336 - steps)
        if column == "accident_risk":
            seasonal = seasonal.gt(0).astype(float).where(seasonal.notna())
        result[f"seasonal_{column}"] = seasonal
    return result, features


def fit_causal_features(observations: pd.DataFrame, horizon_minutes: int):
    """Build causal features using config-driven cleaning fitted strictly on training dates."""
    clean_cfg = load_config()["cleaning"]
    iqr_bounds = None
    if clean_cfg["outlier_capping"]["iqr_cap_features"]:
        prelim, _ = build_features(observations, horizon_minutes)
        prelim_parts, _ = split_partitions(prelim)
        train_end = prelim.loc[prelim_parts["train"], "issue_time"].max()
        iqr_bounds = fit_iqr_bounds(
            observations.loc[pd.to_datetime(observations.timestamp).lt(train_end)],
            multiplier=float(clean_cfg["iqr_multiplier"]),
        )
    return build_features(observations, horizon_minutes, iqr_bounds=iqr_bounds)


def split_partitions(frame: pd.DataFrame):
    """70/10/10/10 by common issue timestamps; purge unavailable future labels."""
    times = np.sort(frame.issue_time.unique())
    if len(times) < 20:
        raise ValueError("At least 20 issue timestamps required")
    splits = load_config()["splits"]
    ratios = (splits["train_end"], splits["validation_end"], splits["calibration_end"])
    boundaries = [pd.Timestamp(times[int(len(times) * ratio)]) for ratio in ratios]
    partitions = {}
    lower = pd.Timestamp(times[0])
    for name, upper in zip(("train", "validation", "calibration"), boundaries, strict=True):
        partitions[name] = frame.index[
            frame.issue_time.ge(lower)
            & frame.issue_time.lt(upper)
            & frame.target_available_time.lt(upper)
        ].to_numpy()
        lower = upper
    partitions["test"] = frame.index[frame.issue_time.ge(lower)].to_numpy()
    return partitions, {
        name: value.isoformat()
        for name, value in zip(
            ("validation_start", "calibration_start", "test_start"), boundaries, strict=True
        )
    }


def sequence_indices(frame: pd.DataFrame, length: int = 48):
    """Index windows within one segment only; never concatenate segment boundaries."""
    if length < 1:
        raise ValueError("Sequence length must be positive")
    windows = []
    for _, segment in frame.groupby("road_id", sort=False):
        indices = segment.sort_values("issue_time").index.to_numpy()
        times = segment.loc[indices, "issue_time"]
        if not times.diff().dropna().eq(pd.Timedelta(minutes=30)).all():
            raise ValueError("Sequence contains missing or duplicate timestamps")
        if len(indices) >= length:
            windows.append(np.lib.stride_tricks.sliding_window_view(indices, length))
    return np.concatenate(windows) if windows else np.empty((0, length), dtype=int)
