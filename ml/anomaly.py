"""Leakage-safe traffic anomaly scoring.

The detector is fitted on feature rows available during the training period
only.  It combines Isolation Forest scoring with a trailing statistical
Z-score check relative to the training dispersion; it does not claim to
identify the cause of an incident.
"""

from __future__ import annotations

from typing import Any

import pandas as pd
from sklearn.ensemble import IsolationForest

ANOMALY_FEATURES = ["volume_now", "volume_lag_24h", "volume_lag_168h", "rain_1h", "snow_1h"]


def fit_anomaly_detector(training_features: pd.DataFrame) -> IsolationForest:
    """Fit a deterministic detector using only chronologically prior data."""
    if training_features.empty:
        raise ValueError("Cannot fit anomaly detector with no training rows.")
    detector = IsolationForest(
        contamination="auto", n_estimators=100, random_state=42, n_jobs=1
    ).fit(training_features[ANOMALY_FEATURES])
    detector.flowcast_volume_scale_ = max(1.0, float(training_features["volume_now"].std(ddof=0)))
    detector.flowcast_reference_ = training_features[ANOMALY_FEATURES].median().to_dict()
    return detector


def score_anomalies(
    detector: IsolationForest,
    features: pd.DataFrame,
    feature_reference: dict[str, float] | None = None,
    *,
    volume_scale: float | None = None,
) -> list[dict[str, Any]]:
    """Score feature rows using Isolation Forest and trailing volume Z-score."""
    if features.empty:
        return []
    matrix = features[ANOMALY_FEATURES]
    reference = feature_reference or getattr(detector, "flowcast_reference_", None)
    if reference is None:
        raise ValueError("Anomaly scoring requires a training reference")
    normality = detector.decision_function(matrix)
    labels = detector.predict(matrix)
    scale = volume_scale or getattr(detector, "flowcast_volume_scale_", None)
    if scale is None or scale <= 0:
        raise ValueError("Anomaly scoring requires a positive training volume scale")
    has_mean_24h = "volume_mean_24h" in features.columns
    has_mean_6h = "volume_mean_6h" in features.columns
    results: list[dict[str, Any]] = []
    for idx, (row, score, label) in enumerate(
        zip(matrix.to_dict("records"), normality, labels, strict=True)
    ):
        baseline_24h = (
            float(features["volume_mean_24h"].iloc[idx])
            if has_mean_24h
            else float(reference.get("volume_now", 0.0))
        )
        baseline_6h = float(features["volume_mean_6h"].iloc[idx]) if has_mean_6h else baseline_24h
        volume_now = float(row["volume_now"])
        z_score = round((volume_now - baseline_24h) / scale, 2)
        step_change_pct = (
            round((volume_now - baseline_6h) / baseline_6h * 100, 1) if baseline_6h > 0 else 0.0
        )
        is_if_anomaly = bool(label == -1)
        is_z_anomaly = abs(z_score) >= 2.5
        is_sudden_drop = has_mean_6h and baseline_6h >= 500.0 and step_change_pct <= -45.0
        is_anomaly = is_if_anomaly or is_z_anomaly or is_sudden_drop
        methods = [
            name
            for name, active in (
                ("isolation_forest", is_if_anomaly),
                ("z_score", is_z_anomaly),
                ("sudden_drop", is_sudden_drop),
            )
            if active
        ]
        method = "+".join(methods) if methods else "normal"

        deviation = sorted(
            (
                {
                    "feature": feature,
                    "value": round(float(value), 2),
                    "reference": round(float(reference[feature]), 2),
                    "difference": round(float(value - reference[feature]), 2),
                }
                for feature, value in row.items()
            ),
            key=lambda item: abs(item["difference"]),
            reverse=True,
        )[:3]
        severity = (
            "high"
            if score < -0.1 or abs(z_score) >= 3.2 or (is_sudden_drop and step_change_pct <= -60.0)
            else "medium"
            if is_anomaly
            else "none"
        )
        results.append(
            {
                "is_anomaly": is_anomaly,
                "normality_score": round(float(score), 4),
                "z_score": z_score,
                "step_change_pct": step_change_pct,
                "method": method,
                "severity": severity,
                "signals": deviation,
            }
        )
    return results
