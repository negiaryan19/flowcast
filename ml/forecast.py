"""One canonical forecast selection shared by HTTP routes and Copilot tools."""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Any

import pandas as pd

from ml.intervals import forecast_intervals

IDENTITY_FIELDS = ("issue_time", "target_time", "horizon_hours", "model_version")


class ForecastSelectionError(ValueError):
    """A requested replay row is absent or inconsistent with its model."""


def identity(record: dict[str, Any]) -> dict[str, Any]:
    return {key: record[key] for key in IDENTITY_FIELDS}


def validate_identity(record: dict[str, Any], artifact: dict[str, Any]) -> None:
    try:
        issue, target = (
            datetime.fromisoformat(record["issue_time"]),
            datetime.fromisoformat(record["target_time"]),
        )
        if target - issue != timedelta(hours=artifact["horizon_hours"]):
            raise ValueError
        if (
            record["horizon_hours"] != artifact["horizon_hours"]
            or record["model_version"] != artifact["model_version"]
        ):
            raise ValueError
        if record.get("timestamp", record["target_time"]) != record["target_time"]:
            raise ValueError
    except (ValueError, TypeError, KeyError) as exc:
        raise ForecastSelectionError(
            "Replay row does not belong to this model and horizon or has misaligned timestamps."
        ) from exc


def select_forecast(artifact: dict[str, Any], target_time: str | None = None) -> dict[str, Any]:
    """Resolve an exact historical target; never silently substitute the latest row."""
    target = target_time or artifact["latest_target_time"]
    point = next((p for p in artifact["history"] if p["timestamp"] == target), None)
    latest = target == artifact["latest_target_time"]
    if point is None and not latest:
        raise ForecastSelectionError("Selected replay timestamp is not available for this horizon.")
    point = point or {}
    features = point.get("features")
    baselines = point.get("baselines")
    if features is None and latest:
        features = artifact["latest_features"]
        baselines = artifact["latest_baselines"]
    if features is None:
        raise ForecastSelectionError(
            "Replay features are unavailable. Retrain this model artifact."
        )
    issue = point.get("issue_time", artifact["latest_issue_time"] if latest else None)
    horizon = artifact["horizon_hours"]
    validate_identity(
        {
            "issue_time": issue,
            "target_time": target,
            "horizon_hours": horizon,
            "model_version": artifact["model_version"],
            **{key: point[key] for key in (*IDENTITY_FIELDS, "timestamp") if key in point},
        },
        artifact,
    )
    if artifact.get("model") is not None:
        columns = artifact.get("feature_columns", list(features))
        prediction = float(artifact["model"].predict(pd.DataFrame([features], columns=columns))[0])
    else:
        if baselines is None or artifact["champion"] not in baselines:
            raise ForecastSelectionError("Selected baseline input is unavailable.")
        prediction = float(baselines[artifact["champion"]])
    if not math.isfinite(prediction):
        raise ForecastSelectionError("The selected model returned an invalid prediction.")
    prediction = max(0.0, prediction)
    return {
        "issue_time": issue,
        "target_time": target,
        "horizon_hours": horizon,
        "model_version": artifact["model_version"],
        "model_name": artifact["champion"],
        "predicted_volume": round(prediction, 1),
        "actual": point.get("actual"),
        "absolute_error": round(abs(float(point["actual"]) - round(prediction, 1)), 1)
        if point.get("actual") is not None
        else None,
        "prediction_intervals": forecast_intervals(
            prediction,
            artifact.get("prediction_intervals", {}),
            feature_row=features,
            quantile_models=artifact.get("quantile_models"),
            cqr_calibration=artifact.get("cqr_intervals"),
            feature_columns=artifact.get("feature_columns"),
        ),
        "features": features,
        "baselines": baselines,
        "anomaly": point.get("anomaly"),
        "units": artifact["units"],
        "data_mode": "historical",
        "value_kind": "forecast",
    }
