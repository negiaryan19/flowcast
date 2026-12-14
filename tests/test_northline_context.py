"""Analysis requests must describe the volume model currently displayed."""

import pytest
from fastapi.testclient import TestClient

from api.main import app
from ml.northline import service


@pytest.mark.parametrize("kind", ["explanation", "scenario", "monitoring"])
def test_sequence_analysis_never_returns_classical_evidence(monkeypatch, kind):
    context = {"model_family": "sequence", "model": "bilstm",
               "model_version": "northline-1-h30-seq", "target_time": "2025-05-31T23:30:00"}
    monkeypatch.setattr(service, "forecast", lambda *args, **kwargs: {
        "analysis_context": context,
        "analysis_capabilities": {"explanation": False, "scenario": False, "monitoring": False},
    })
    monkeypatch.setattr(service, "explanation", lambda *args: pytest.fail("Classical SHAP called"))
    monkeypatch.setattr(service, "monitoring", lambda *args: pytest.fail("Classical errors called"))
    params = {"road_id": "NL-001", "horizon": 30, "issue_time": "2025-05-31T23:00:00",
              "as_of": "2025-05-31T23:00:00", **context,
              "temperature": 20, "rainfall": 5, "visibility": 5000}
    response = TestClient(app).get(f"/api/v1/northline/{kind}", params=params)
    assert response.status_code == 200
    assert response.json()["available"] is False
    assert response.json()["analysis_context"] == context
    assert "prediction" not in response.json()


@pytest.mark.parametrize("field,value", [
    ("model_version", "old-version"), ("model", "random_forest"),
    ("target_time", "2025-05-31T22:30:00"), ("model_family", "sequence"),
])
def test_stale_or_fallback_analysis_context_is_rejected(monkeypatch, field, value):
    context = {"model_family": "classical", "model": "gradient_boosting",
               "model_version": "northline-1-h30", "target_time": "2025-05-31T23:30:00"}
    monkeypatch.setattr(service, "forecast", lambda *args, **kwargs: {
        "analysis_context": context, "analysis_capabilities": {"explanation": True},
    })
    monkeypatch.setattr(service, "explanation", lambda *args: pytest.fail("Stale analysis ran"))
    params = {"road_id": "NL-001", "horizon": 30, "issue_time": "2025-05-31T23:00:00",
              **context, field: value}
    response = TestClient(app).get("/api/v1/northline/explanation", params=params)
    assert response.status_code == 409


def test_classical_analysis_returns_validated_identity(monkeypatch):
    context = {"model_family": "classical", "model": "gradient_boosting",
               "model_version": "northline-1-h30", "target_time": "2025-05-31T23:30:00"}
    monkeypatch.setattr(service, "forecast", lambda *args, **kwargs: {
        "analysis_context": context, "analysis_capabilities": {"explanation": True},
    })
    monkeypatch.setattr(service, "explanation", lambda *args: {
        "prediction": 112.8239, "base_value": 100, "contributions": [{"contribution": 12.8239}],
    })
    result = service.analyze("explanation", "NL-001", 30, "2025-05-31T23:00:00", **context)
    assert result["analysis_context"] == context
    assert result["base_value"] + sum(v["contribution"] for v in result["contributions"]) == (
        pytest.approx(result["prediction"])
    )


def test_sequence_fallback_exposes_resolved_classical_context(monkeypatch):
    import pandas as pd

    fake_row = pd.DataFrame(
        [
            {
                "road_id": "NL-001",
                "issue_time": pd.Timestamp("2025-05-31T23:00:00"),
                "target_time": pd.Timestamp("2025-05-31T23:30:00"),
                "target_available_time": pd.Timestamp("2025-06-01T00:00:00"),
                **{f"target_{t}": 100.0 for t in service.TARGETS},
            }
        ]
    )

    def fake_artifact(h, t):
        return {
            "target": t,
            "champion": "gradient_boosting",
            "version": "northline-1-h30",
            "model": object(),
            "classification": t in ("congestion_level", "accident_risk"),
            "interval_radii": {"0.9": 25.0} if t == "traffic_volume" else {},
        }

    monkeypatch.setattr(service, "selected_row", lambda *a, **kw: fake_row)
    monkeypatch.setattr(service, "artifact", fake_artifact)
    monkeypatch.setattr(
        service,
        "evaluate_row",
        lambda row, bundle: (1, [0.1, 0.7, 0.2, 0.0])
        if bundle["target"] == "congestion_level"
        else (0.02, [0.98, 0.02])
        if bundle["target"] == "accident_risk"
        else (112.8239, None),
    )

    def broken_sequence(*args, **kwargs):
        raise RuntimeError("PyTorch weights unavailable")

    monkeypatch.setattr(service, "sequence_forecast", broken_sequence)
    payload = service.forecast("NL-001", 30, "2025-05-31T23:00:00", model_family="sequence")
    assert payload["fallback_used"] is True
    assert "PyTorch weights unavailable" in payload["sequence_fallback_reason"]
    assert payload["analysis_context"]["model_family"] == "classical"
    assert payload["analysis_context"]["model"] == "gradient_boosting"
    assert payload["analysis_context"]["model_version"] == "northline-1-h30"
    assert payload["analysis_capabilities"] == {
        "explanation": True,
        "scenario": True,
        "monitoring": True,
    }


def test_monitoring_identifies_evaluated_classical_model(monkeypatch, tmp_path):
    import pandas as pd

    horizon_dir = tmp_path / "h30"
    horizon_dir.mkdir(parents=True)
    pd.DataFrame(
        {
            "road_id": ["NL-001"] * 40,
            "target": ["traffic_volume"] * 40,
            "target_time": pd.date_range("2025-05-30", periods=40, freq="30min"),
            "observed": [120.0] * 40,
            "forecast": [110.0] * 40,
        }
    ).to_csv(horizon_dir / "test_predictions.csv", index=False)
    monkeypatch.setattr(service, "ARTIFACTS", tmp_path)
    monkeypatch.setattr(
        service,
        "artifact",
        lambda h, t: {"champion": "persistence", "version": "northline-1-h30", "model": None},
    )
    monkeypatch.setattr(service, "feature_table", lambda h: pd.DataFrame({
        "road_id": ["NL-001"] * 40,
        "target_time": pd.date_range("2025-05-30", periods=40, freq="30min"),
        "issue_time": pd.date_range("2025-05-29T23:30", periods=40, freq="30min"),
        "persistence_traffic_volume": [110.] * 40,
        "target_traffic_volume": [120.] * 40,
    }))
    mon = service.monitoring("NL-001", 30, "2025-05-31T23:00:00")
    assert mon["status"] == "available"
    assert mon["model"] == "persistence"
    assert mon["model_version"] == "northline-1-h30"
    path = horizon_dir / "test_predictions.csv"
    replaced = pd.read_csv(path)
    replaced["forecast"] = 999.
    replaced.to_csv(path, index=False)
    with pytest.raises(service.AnalysisContextError, match="does not match"):
        service.monitoring("NL-001", 30, "2025-05-31T23:00:00")


def test_monitoring_preserves_between_slot_cutoff(monkeypatch):
    import pandas as pd

    monkeypatch.setattr(service, "feature_table", lambda h: pd.DataFrame({
        "road_id": ["NL-001", "NL-001"],
        "issue_time": pd.to_datetime(["2025-05-31T23:00", "2025-05-31T23:30"]),
    }))
    monkeypatch.setattr(service, "analyze", lambda *args, **kwargs: (args, kwargs))
    args, kwargs = service.analyze_monitoring("NL-001", 30, "2025-05-31T23:15:00")
    assert args[-1] == "2025-05-31T23:00:00"
    assert kwargs["as_of"] == "2025-05-31T23:15:00"
