"""Held-out residual diagnostics and historical drift monitoring helpers."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error

from ml.benchmark import regression_metrics


def replay_monitoring(artifact: dict[str, Any], selected: dict[str, Any]) -> dict[str, Any]:
    """Score only targets observed by the selected forecast's issue timestamp."""
    cutoff = selected["issue_time"]
    issued = [
        p for p in artifact.get("history", []) if p.get("issue_time", p["timestamp"]) <= cutoff
    ]
    matched = [p for p in issued if p["timestamp"] <= cutoff and p.get("actual") is not None]
    count = len(matched)
    return {
        "as_of": cutoff,
        "time_basis": "source local time",
        "window_start": matched[0]["timestamp"] if matched else None,
        "window_end": matched[-1]["timestamp"] if matched else None,
        "sample_count": count,
        "issued_count": len(issued),
        "pending_observations": len(issued) - count,
        "minimum_samples": 10,
        "status": "ok" if count >= 10 else "insufficient_data",
        "metrics": regression_metrics(
            pd.Series([p["actual"] for p in matched]), np.array([p["predicted"] for p in matched])
        )
        if count >= 10
        else None,
        "scope": (
            "Trailing replay forecasts with observed targets at or before issue time; "
            "not live monitoring."
        ),
    }


def _bucket_metrics(actual: pd.Series, predicted: pd.Series) -> dict[str, float | int]:
    return {
        "observations": int(len(actual)),
        "mae": round(float(mean_absolute_error(actual, predicted)), 2),
        "rmse": round(float(mean_squared_error(actual, predicted) ** 0.5), 2),
    }


def model_diagnostics(frame: pd.DataFrame, predictions: np.ndarray) -> dict[str, Any]:
    """Compute held-out residual summaries, time/regime errors, and worst cases."""
    if len(frame) != len(predictions) or frame.empty:
        raise ValueError("Diagnostics require non-empty aligned evaluation frames.")

    actual = frame["target"]
    pred = pd.Series(predictions, index=frame.index, dtype=float)
    residuals = actual - pred
    abs_err = residuals.abs()
    target_times = (
        pd.DatetimeIndex(frame["target_time"])
        if "target_time" in frame.columns
        else pd.DatetimeIndex(frame.index)
    )

    hourly_error = [
        {"hour": int(hour), **_bucket_metrics(actual[mask], pred[mask])}
        for hour in range(24)
        if (mask := (target_times.hour == hour)).any()
    ]
    weekday_error = [
        {"weekday": int(day), **_bucket_metrics(actual[mask], pred[mask])}
        for day in range(7)
        if (mask := (target_times.dayofweek == day)).any()
    ]

    holiday_mask = frame["is_holiday"] == 1
    holiday_error = {}
    if holiday_mask.any():
        holiday_error["holiday"] = _bucket_metrics(actual[holiday_mask], pred[holiday_mask])
    if (~holiday_mask).any():
        holiday_error["non_holiday"] = _bucket_metrics(actual[~holiday_mask], pred[~holiday_mask])

    regimes = {
        "low_volume": actual < 2000,
        "moderate_volume": (actual >= 2000) & (actual <= 4500),
        "high_volume": actual > 4500,
    }
    volume_regime_error = {
        name: _bucket_metrics(actual[mask], pred[mask])
        for name, mask in regimes.items()
        if mask.any()
    }

    worst_indices = abs_err.nlargest(min(8, len(abs_err))).index
    worst_cases = [
        {
            "timestamp": (
                frame.loc[idx, "target_time"].isoformat()
                if "target_time" in frame.columns
                else idx.isoformat()
            ),
            "actual": round(float(actual.loc[idx]), 1),
            "predicted": round(float(pred.loc[idx]), 1),
            "error": round(float(residuals.loc[idx]), 1),
            "abs_error": round(float(abs_err.loc[idx]), 1),
        }
        for idx in worst_indices
    ]

    return {
        "residual_summary": {
            "mean_residual": round(float(residuals.mean()), 2),
            "median_residual": round(float(residuals.median()), 2),
            "p95_abs_error": round(float(np.quantile(abs_err, 0.95)), 2),
            "underprediction_rate_pct": round(float((residuals > 0).mean() * 100), 1),
            "overprediction_rate_pct": round(float((residuals < 0).mean() * 100), 1),
        },
        "hourly_error": hourly_error,
        "weekday_error": weekday_error,
        "holiday_error": holiday_error,
        "volume_regime_error": volume_regime_error,
        "worst_cases": worst_cases,
    }


def _population_stability_index(expected: np.ndarray, actual: np.ndarray, bins: int = 8) -> float:
    quantiles = np.linspace(0, 1, bins + 1)
    edges = np.unique(np.quantile(expected, quantiles))
    if len(edges) < 3:
        return 0.0
    edges[0] = -np.inf
    edges[-1] = np.inf
    exp_counts, _ = np.histogram(expected, bins=edges)
    act_counts, _ = np.histogram(actual, bins=edges)
    exp_pct = np.clip(exp_counts / max(1, len(expected)), 1e-4, 1.0)
    act_pct = np.clip(act_counts / max(1, len(actual)), 1e-4, 1.0)
    psi = float(np.sum((act_pct - exp_pct) * np.log(act_pct / exp_pct)))
    return round(0.0 if math.isnan(psi) else psi, 4)


def historical_drift_report(
    train_frame: pd.DataFrame,
    test_frame: pd.DataFrame,
    train_predictions: np.ndarray,
    test_predictions: np.ndarray,
    validation_mae: float,
    test_mae: float,
) -> dict[str, Any]:
    """Compare historical training vs. held-out test distributions without claiming live feeds."""
    tracked_features = ["volume_now", "volume_mean_24h", "temp", "rain_1h", "clouds_all"]
    feature_drift: list[dict[str, float | str]] = []
    for feature in tracked_features:
        if feature not in train_frame.columns or feature not in test_frame.columns:
            continue
        tr = train_frame[feature].to_numpy(dtype=float)
        te = test_frame[feature].to_numpy(dtype=float)
        tr_std = float(np.std(tr))
        z_shift = (float(np.mean(te)) - float(np.mean(tr))) / max(tr_std, 1e-6)
        psi = _population_stability_index(tr, te)
        status = (
            "elevated"
            if psi >= 0.25 or abs(z_shift) >= 0.5
            else "moderate"
            if psi >= 0.1
            else "stable"
        )
        feature_drift.append(
            {
                "feature": feature,
                "train_mean": round(float(np.mean(tr)), 2),
                "test_mean": round(float(np.mean(te)), 2),
                "z_shift": round(z_shift, 3),
                "psi": psi,
                "status": status,
            }
        )

    pred_z_shift = (float(np.mean(test_predictions)) - float(np.mean(train_predictions))) / max(
        float(np.std(train_predictions)), 1e-6
    )
    return {
        "monitoring_mode": "historical_replay",
        "prediction_drift": {
            "train_mean": round(float(np.mean(train_predictions)), 1),
            "test_mean": round(float(np.mean(test_predictions)), 1),
            "z_shift": round(pred_z_shift, 3),
            "psi": _population_stability_index(
                np.asarray(train_predictions, dtype=float),
                np.asarray(test_predictions, dtype=float),
            ),
        },
        "error_drift": {
            "validation_mae": round(float(validation_mae), 2),
            "test_mae": round(float(test_mae), 2),
            "delta_mae": round(float(test_mae - validation_mae), 2),
        },
        "feature_drift": feature_drift,
        "disclaimer": (
            "Measured by comparing chronological training and held-out historical test periods; "
            "live production drift requires a connected real-time feed."
        ),
    }
