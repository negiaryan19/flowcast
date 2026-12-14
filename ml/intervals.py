"""Split-conformal and CQR prediction intervals for non-negative traffic forecasts."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

INTERVAL_LEVELS = (0.80, 0.90, 0.95)
CQR_QUANTILES: tuple[float, ...] = (0.025, 0.05, 0.10, 0.50, 0.90, 0.95, 0.975)
CQR_LEVEL_PAIRS: dict[float, tuple[float, float]] = {
    0.80: (0.10, 0.90),
    0.90: (0.05, 0.95),
    0.95: (0.025, 0.975),
}


def active_interval_calibration(artifact: Mapping[str, Any]) -> dict[str, Any]:
    """Expose evaluation for the exact interval method that serving will use."""
    has_models = bool(artifact.get("quantile_models"))
    has_calibration = bool(artifact.get("cqr_intervals"))
    if has_models != has_calibration:
        raise ValueError("Incomplete CQR artifact: quantile models and calibration are required")
    method = "cqr" if has_models else "residual_conformal"
    return {
        "method": method,
        "levels": artifact.get("cqr_intervals" if has_models else "prediction_intervals", {}),
    }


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


def train_quantile_models(
    train_features: pd.DataFrame,
    train_target: pd.Series,
    *,
    quantiles: Sequence[float] = CQR_QUANTILES,
    random_state: int = 42,
) -> dict[str, HistGradientBoostingRegressor]:
    """Fit quantile gradient-boosted regressors for adaptive CQR intervals."""
    if train_features.empty or len(train_features) != len(train_target):
        raise ValueError("Quantile training requires aligned non-empty features and target")
    models: dict[str, HistGradientBoostingRegressor] = {}
    for q in quantiles:
        if not 0.0 < float(q) < 1.0:
            raise ValueError(f"Quantile must lie in (0, 1): {q}")
        regressor = HistGradientBoostingRegressor(
            loss="quantile",
            quantile=float(q),
            learning_rate=0.08,
            max_iter=150,
            max_leaf_nodes=31,
            l2_regularization=1.0,
            random_state=random_state,
        )
        regressor.fit(train_features, train_target)
        models[f"{float(q):g}"] = regressor
    return models


def predict_quantile_bounds(
    quantile_models: Mapping[str, Any],
    features: pd.DataFrame,
    *,
    feature_columns: Sequence[str] | None = None,
) -> dict[str, np.ndarray]:
    """Predict non-negative, non-crossing quantile curves for every fitted level."""
    matrix = features[list(feature_columns)] if feature_columns is not None else features
    ordered_keys = sorted(quantile_models, key=lambda key: float(key))
    if not ordered_keys:
        raise ValueError("No quantile models supplied")
    stacked = np.column_stack(
        [
            np.maximum(0.0, np.asarray(quantile_models[k].predict(matrix), dtype=float))
            for k in ordered_keys
        ]
    )
    # Sort across quantiles per sample so empirical quantile predictions cannot cross.
    non_crossing = np.sort(stacked, axis=1)
    return {key: non_crossing[:, idx] for idx, key in enumerate(ordered_keys)}


def calibrate_cqr_intervals(
    calibration_actual: pd.Series,
    calibration_quantiles: Mapping[str, np.ndarray],
    test_actual: pd.Series,
    test_quantiles: Mapping[str, np.ndarray],
) -> dict[str, dict[str, float]]:
    """Calibrate Conformalized Quantile Regression (Romano et al., 2019) bands."""
    cal_y = np.asarray(calibration_actual, dtype=float)
    test_y = np.asarray(test_actual, dtype=float)
    if not len(cal_y) or not len(test_y):
        raise ValueError("CQR calibration requires non-empty calibration and test targets")
    p50_mae = None
    if "0.5" in test_quantiles:
        p50_mae = round(float(np.mean(np.abs(test_y - test_quantiles["0.5"]))), 2)
    result: dict[str, dict[str, float]] = {}
    for level, (q_low, q_high) in CQR_LEVEL_PAIRS.items():
        low_key, high_key = f"{q_low:g}", f"{q_high:g}"
        cal_low = np.asarray(calibration_quantiles[low_key], dtype=float)
        cal_high = np.asarray(calibration_quantiles[high_key], dtype=float)
        if len(cal_low) != len(cal_y) or len(cal_high) != len(cal_y):
            raise ValueError("Calibration quantiles must align with calibration targets")
        scores = np.maximum(cal_low - cal_y, cal_y - cal_high)
        rank = min(len(scores), int(np.ceil((len(scores) + 1) * level)))
        adjustment = float(np.sort(scores)[rank - 1])

        test_low = np.maximum(0.0, np.asarray(test_quantiles[low_key], dtype=float) - adjustment)
        test_high = np.maximum(
            test_low, np.asarray(test_quantiles[high_key], dtype=float) + adjustment
        )
        covered = (test_y >= test_low) & (test_y <= test_high)
        entry: dict[str, float] = {
            "level": level,
            "lower_quantile": q_low,
            "upper_quantile": q_high,
            "quantile_adjustment": round(adjustment, 4),
            "calibration_count": int(len(scores)),
            "test_count": int(len(test_y)),
            "test_coverage": round(float(covered.mean() * 100), 2),
            "mean_width": round(float(np.mean(test_high - test_low)), 2),
        }
        if p50_mae is not None:
            entry["p50_mae"] = p50_mae
        result[str(int(level * 100))] = entry
    return result


def forecast_intervals(
    prediction: float,
    calibration: dict[str, dict[str, float]],
    *,
    feature_row: Mapping[str, float] | pd.DataFrame | None = None,
    quantile_models: Mapping[str, Any] | None = None,
    cqr_calibration: Mapping[str, Mapping[str, float]] | None = None,
    feature_columns: Sequence[str] | None = None,
) -> dict[str, dict[str, float]]:
    """Apply CQR quantile bands when available, else fallback to symmetric residual bands."""
    if bool(quantile_models) != bool(cqr_calibration):
        raise ValueError("Incomplete CQR artifact: quantile models and calibration are required")
    if quantile_models and cqr_calibration:
        if feature_row is None:
            raise ValueError("CQR intervals require forecast features")
        columns = list(feature_columns) if feature_columns else None
        frame = (
            feature_row
            if isinstance(feature_row, pd.DataFrame)
            else pd.DataFrame([feature_row], columns=columns)
        )
        predicted = predict_quantile_bounds(
            quantile_models, frame, feature_columns=feature_columns
        )
        median = float(predicted["0.5"][0]) if "0.5" in predicted else None
        bands: dict[str, dict[str, float]] = {}
        for level_key, item in cqr_calibration.items():
            low_key = f"{float(item['lower_quantile']):g}"
            high_key = f"{float(item['upper_quantile']):g}"
            adj = float(item["quantile_adjustment"])
            lower = max(0.0, float(predicted[low_key][0]) - adj)
            upper = max(lower, float(predicted[high_key][0]) + adj)
            entry = {
                "level": float(item["level"]),
                "lower": round(lower, 1),
                "upper": round(upper, 1),
            }
            if median is not None:
                entry["median"] = round(max(0.0, median), 1)
            bands[level_key] = entry
        return bands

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
    *,
    quantiles: Mapping[str, np.ndarray] | None = None,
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
        if quantiles is not None:
            adjustment = float(item["quantile_adjustment"])
            lower = np.maximum(0.0, quantiles[f"{item['lower_quantile']:g}"] - adjustment)
            upper = np.maximum(lower, quantiles[f"{item['upper_quantile']:g}"] + adjustment)
        else:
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
