"""Split-conformal prediction intervals for non-negative traffic forecasts."""

from __future__ import annotations

import numpy as np
import pandas as pd

INTERVAL_LEVELS = (0.80, 0.90, 0.95)


def calibrate_intervals(
    validation_actual: pd.Series,
    validation_predicted: np.ndarray,
    test_actual: pd.Series,
    test_predicted: np.ndarray,
) -> dict[str, dict[str, float]]:
    """Calibrate on a separate past window; test labels only measure coverage.

    Uses the finite-sample residual rank. Temporal dependence means empirical
    coverage is reported, not a guaranteed coverage claim for future traffic.
    """
    if len(validation_actual) != len(validation_predicted):
        raise ValueError("Calibration requires aligned observations and predictions")
    validation_errors = np.abs(validation_actual.to_numpy() - validation_predicted)
    if not len(validation_errors) or not np.isfinite(validation_errors).all():
        raise ValueError("Calibration requires finite non-empty aligned residuals")
    if len(test_actual) != len(test_predicted) or not len(test_actual):
        raise ValueError("Coverage requires non-empty aligned test observations")
    result: dict[str, dict[str, float]] = {}
    for level in INTERVAL_LEVELS:
        rank = min(len(validation_errors), int(np.ceil((len(validation_errors) + 1) * level)))
        quantile = float(np.sort(validation_errors)[rank - 1])
        lower = np.maximum(0, test_predicted - quantile)
        upper = test_predicted + quantile
        covered = (test_actual.to_numpy() >= lower) & (test_actual.to_numpy() <= upper)
        result[str(int(level * 100))] = {
            "level": level,
            "quantile": quantile,
            "calibration_count": int(len(validation_errors)),
            "test_count": int(len(test_actual)),
            "test_coverage": round(float(covered.mean() * 100), 2),
            "mean_width": round(float(np.mean(upper - lower)), 2),
        }
    return result


def forecast_intervals(
    prediction: float, calibration: dict[str, dict[str, float]]
) -> dict[str, dict[str, float]]:
    """Apply stored calibration widths to one non-negative point forecast."""
    return {
        level: {
            "level": item["level"],
            "lower": round(max(0.0, prediction - item["quantile"]), 1),
            "upper": round(prediction + item["quantile"], 1),
        }
        for level, item in calibration.items()
    }


def interval_subgroup_coverage(
    frame: pd.DataFrame,
    predicted: np.ndarray,
    calibration: dict[str, dict[str, float]],
) -> dict[str, dict[str, dict[str, float | int]]]:
    """Audit empirical interval coverage across traffic volumes and target hours."""
    if len(frame) != len(predicted) or frame.empty:
        raise ValueError("Coverage evaluation requires non-empty aligned observations")
    actual = frame["target"].to_numpy(dtype=float)
    pred = np.asarray(predicted, dtype=float)
    target_times = (
        pd.DatetimeIndex(frame["target_time"])
        if "target_time" in frame.columns
        else pd.DatetimeIndex(frame.index)
    )
    is_weekday = target_times.dayofweek < 5
    is_peak_weekday = is_weekday & target_times.hour.isin([7, 8, 9, 15, 16, 17, 18])
    is_night = target_times.hour.isin([0, 1, 2, 3, 4, 5])
    masks = {
        "low_volume": actual < 2000,
        "moderate_volume": (actual >= 2000) & (actual <= 4500),
        "high_volume": actual > 4500,
        "peak_weekday": np.asarray(is_peak_weekday, dtype=bool),
        "night": np.asarray(is_night, dtype=bool),
        "daytime_other": ~np.asarray(is_peak_weekday | is_night, dtype=bool),
    }
    report: dict[str, dict[str, dict[str, float | int]]] = {}
    for level, item in calibration.items():
        quantile = float(item["quantile"])
        lower = np.maximum(0.0, pred - quantile)
        upper = pred + quantile
        covered = (actual >= lower) & (actual <= upper)
        report[level] = {
            name: {
                "observations": int(mask.sum()),
                "coverage": round(float(covered[mask].mean() * 100), 2),
            }
            for name, mask in masks.items()
            if mask.any()
        }
    return report
