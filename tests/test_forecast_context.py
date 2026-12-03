from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sklearn.ensemble import RandomForestRegressor

from api import main
from ml.forecast import ForecastSelectionError, identity, select_forecast
from tests.test_api import baseline_artifact


def replay_artifact(horizon: int = 1) -> dict:
    artifact = baseline_artifact()
    frame = pd.DataFrame(
        {"volume_now": [100.0, 200.0, 300.0, 400.0], "rain_1h": [0.0, 2.0, 0.0, 3.0]}
    )
    model = RandomForestRegressor(n_estimators=8, random_state=42).fit(frame, frame.volume_now * 10)
    artifact.update(
        schema_version=2,
        model=model,
        champion="random_forest",
        horizon_hours=horizon,
        feature_columns=list(frame),
        feature_reference=frame.median().to_dict(),
    )
    artifact["prediction_intervals"] = {"90": {"level": 0.9, "quantile": 100.0}}
    artifact["history"] = []
    for i, issue in [(0, "2024-01-31T08:00:00"), (3, "2024-01-31T10:00:00")]:
        target = (pd.Timestamp(issue) + pd.Timedelta(hours=horizon)).isoformat()
        artifact["history"].append(
            {
                "issue_time": issue,
                "target_time": target,
                "timestamp": target,
                "horizon_hours": horizon,
                "model_version": artifact["model_version"],
                "features": frame.iloc[i].to_dict(),
                "actual": float(frame.volume_now.iloc[i] * 10),
                "predicted": float(model.predict(frame.iloc[[i]])[0]),
            }
        )
    last = artifact["history"][-1]
    artifact.update(
        latest_features=last["features"],
        latest_issue_time=last["issue_time"],
        latest_target_time=last["target_time"],
    )
    return artifact


def test_replay_prediction_interval_and_shap_share_identity(monkeypatch) -> None:
    artifact = replay_artifact()
    monkeypatch.setattr(main.store, "artifacts", {1: artifact})
    target = artifact["history"][0]["target_time"]
    client = TestClient(main.app)
    params = {"horizon": 1, "target_time": target}
    forecast = client.get("/api/v1/forecast/latest", params=params).json()
    explanation = client.get("/api/v1/forecast/explain/shap", params=params).json()
    sensitivity = client.get("/api/v1/forecast/explain", params=params).json()
    assert identity(forecast) == identity(explanation) == identity(sensitivity)
    assert forecast["target_time"] == target
    assert forecast["actual"] == 1000.0
    assert abs(explanation["predicted_volume"] - forecast["predicted_volume"]) < 0.1
    assert explanation["base_value"] + sum(
        c["shap_value"] for c in explanation["contributions"]
    ) == pytest.approx(explanation["predicted_volume"], abs=0.01)
    assert forecast["prediction_intervals"]["90"]["upper"] == forecast["predicted_volume"] + 100
    assert (
        client.get("/api/v1/forecast/latest").json()["predicted_volume"]
        != forecast["predicted_volume"]
    )


def test_unknown_replay_row_never_falls_back_to_latest(monkeypatch) -> None:
    monkeypatch.setattr(main.store, "artifacts", {1: replay_artifact()})
    client = TestClient(main.app)
    for route in ["latest", "explain", "explain/shap"]:
        response = client.get(f"/api/v1/forecast/{route}?target_time=1900-01-01T00:00:00")
        assert response.status_code == 404


def test_mismatched_artifact_identity_is_rejected() -> None:
    artifact = replay_artifact(3)
    artifact["history"][0]["horizon_hours"] = 24
    with pytest.raises(ForecastSelectionError, match="model and horizon"):
        select_forecast(artifact, artifact["history"][0]["target_time"])


def test_clipped_predictions_are_non_negative() -> None:
    artifact = replay_artifact()
    selected = select_forecast(artifact)
    assert selected["predicted_volume"] >= 0
    assert np.isfinite(selected["predicted_volume"])
