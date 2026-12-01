"""Leakage-safe traffic anomaly scoring.

The detector is fitted on feature rows available during the training period
only.  It flags inputs that are unusual relative to that historical operating
envelope; it does not claim to identify the cause of an incident.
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
) -> list[dict[str, Any]]:
    """Score feature rows and label unusually low normality as anomalies."""
    if features.empty:
        return []
    matrix = features[ANOMALY_FEATURES]
    reference = feature_reference or {feature: 0.0 for feature in ANOMALY_FEATURES}
    normality = detector.decision_function(matrix)
    labels = detector.predict(matrix)
    results: list[dict[str, Any]] = []
    for row, score, label in zip(matrix.to_dict("records"), normality, labels, strict=True):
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
        results.append(
            {
                "is_anomaly": bool(label == -1),
                "normality_score": round(float(score), 4),
                "severity": "high" if score < -0.1 else "medium" if label == -1 else "none",
                "signals": deviation,
            }
        )
    return results
