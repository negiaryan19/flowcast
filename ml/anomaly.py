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
    return IsolationForest(
        contamination="auto", n_estimators=100, random_state=42, n_jobs=1
    ).fit(training_features[ANOMALY_FEATURES])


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
    reference = feature_reference or {feature: 0.0 for feature in ANOMALY_FEATURES}
    normality = detector.decision_function(matrix)
    labels = detector.predict(matrix)
    scale = volume_scale if volume_scale and volume_scale > 0 else max(
        1.0, float(features["volume_now"].std(ddof=0) or 1.0)
    )
    has_mean_24h = "volume_mean_24h" in features.columns
    results: list[dict[str, Any]] = []
    for idx, (row, score, label) in enumerate(
        zip(matrix.to_dict("records"), normality, labels, strict=True)
    ):
        baseline_24h = (
            float(features["volume_mean_24h"].iloc[idx])
            if has_mean_24h
            else float(reference.get("volume_now", 0.0))
        )
        z_score = round((float(row["volume_now"]) - baseline_24h) / scale, 2)
        is_if_anomaly = bool(label == -1)
        is_z_anomaly = abs(z_score) >= 2.5
        is_anomaly = is_if_anomaly or is_z_anomaly
        if is_if_anomaly and is_z_anomaly:
            method = "isolation_forest+z_score"
        elif is_if_anomaly:
            method = "isolation_forest"
        elif is_z_anomaly:
            method = "z_score"
        else:
            method = "normal"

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
            if score < -0.1 or abs(z_score) >= 3.2
            else "medium"
            if is_anomaly
            else "none"
        )
        results.append(
            {
                "is_anomaly": is_anomaly,
                "normality_score": round(float(score), 4),
                "z_score": z_score,
                "method": method,
                "severity": severity,
                "signals": deviation,
            }
        )
    return results
