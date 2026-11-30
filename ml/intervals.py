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
    """Calibrate absolute-residual intervals on validation, then measure test coverage."""
    validation_errors = np.abs(validation_actual.to_numpy() - validation_predicted)
    result: dict[str, dict[str, float]] = {}
    for level in INTERVAL_LEVELS:
        quantile = float(np.quantile(validation_errors, level))
        lower = np.maximum(0, test_predicted - quantile)
        upper = test_predicted + quantile
        covered = (test_actual.to_numpy() >= lower) & (test_actual.to_numpy() <= upper)
        result[str(int(level * 100))] = {
            "level": level,
            "quantile": round(quantile, 2),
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
