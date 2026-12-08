from __future__ import annotations

from pathlib import Path

import joblib
import pandas as pd
from fastapi.testclient import TestClient
from sklearn.dummy import DummyRegressor

from api import main
from api.auth import User
from api.db import DatabaseBackend, ScenarioLogStore, StorageUnavailableError


def baseline_artifact() -> dict:
    return {
        "schema_version": 1,
        "model_version": "test",
        "champion": "persistence",
        "feature_columns": ["volume_now"],
        "horizon_hours": 1,
        "target": "traffic_volume",
        "units": "vehicles/hour",
        "data_mode": "historical",
        "source": "test source",
        "source_period": {"start": "2024-01-01", "end": "2024-02-01"},
        "location": {
            "id": "test-road",
            "name": "Test Road",
            "region": "Test Region",
            "latitude": 10.0,
            "longitude": 20.0,
            "coordinate_note": "Approximate test anchor",
        },
        "latest_features": {"volume_now": 1234.0},
        "latest_baselines": {"persistence": 1234.0, "seasonal": 1200.0},
        "latest_issue_time": "2024-01-31T10:00:00",
        "latest_target_time": "2024-01-31T11:00:00",
        "evaluation": {"validation": {}, "test": {}},
        "error_analysis": {
            "peak_weekday": {"observations": 10, "mae": 42.0, "rmse": 55.0}
        },
        "history": [
            {"timestamp": "2024-01-31T11:00:00", "actual": 1200.0, "predicted": 1234.0}
        ],
    }


def use_artifact(monkeypatch, path: Path) -> None:
    monkeypatch.setattr(main, "store", main.ModelStore(path))


def seeded_backend(tmp_path: Path, *user_ids: str) -> DatabaseBackend:
    backend = DatabaseBackend(path=tmp_path / "logs.sqlite3")
    with backend.session() as db:
        for user_id in user_ids:
            db.execute(
                "INSERT INTO users (id, name, email, salt, password_hash, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (user_id, "Analyst", f"{user_id}@example.test", bytes(16), bytes(32), 0),
            )
    return backend


def scenario_log_store(tmp_path: Path, *user_ids: str) -> ScenarioLogStore:
    return ScenarioLogStore(seeded_backend(tmp_path, *user_ids), enabled=True)


def test_health_reports_missing_artifact(monkeypatch, tmp_path: Path) -> None:
    use_artifact(monkeypatch, tmp_path / "missing.joblib")
    response = TestClient(main.app).get("/health")
    assert response.status_code == 200
    assert response.json()["model_ready"] is False


def test_api_responses_include_security_headers() -> None:
    response = TestClient(main.app).get("/health")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert "geolocation=()" in response.headers["Permissions-Policy"]
    assert response.headers["X-Request-ID"]
    assert response.headers["X-FlowCast-Version"] == "0.4.0"
    assert response.headers["Server-Timing"].startswith("app;dur=")


def test_request_id_and_commit_metadata_are_sanitized(monkeypatch) -> None:
    monkeypatch.delenv("RENDER_GIT_COMMIT", raising=False)
    monkeypatch.delenv("GITHUB_SHA", raising=False)
    monkeypatch.setenv("FLOWCAST_GIT_SHA", "abcdef1234567890")
    client = TestClient(main.app)
    response = client.get("/health", headers={"X-Request-ID": "mentor-demo-123"})
    assert response.headers["X-Request-ID"] == "mentor-demo-123"
    assert response.headers["X-FlowCast-Commit"] == "abcdef123456"
    assert response.json()["commit_sha"] == "abcdef1234567890"

    monkeypatch.setenv("FLOWCAST_GIT_SHA", "not-a-sha-or-secret")
    invalid = client.get("/health", headers={"X-Request-ID": "bad id!"})
    assert invalid.headers["X-Request-ID"] != "bad id!"
    assert "X-FlowCast-Commit" not in invalid.headers
    assert invalid.json()["commit_sha"] is None


def test_latest_forecast_and_history(monkeypatch, tmp_path: Path) -> None:
    artifact_path = tmp_path / "model.joblib"
    joblib.dump(baseline_artifact(), artifact_path)
    use_artifact(monkeypatch, artifact_path)
    client = TestClient(main.app)

    health = client.get("/health")
    forecast = client.get("/api/v1/forecast/latest")
    history = client.get("/api/v1/history?limit=1")

    assert health.json()["service_version"] == "0.4.0"
    assert health.json()["model_version"] == "test"
    assert health.json()["model_loaded_at"] is not None
    assert forecast.status_code == 200
    assert forecast.json()["predicted_volume"] == 1234.0
    assert forecast.json()["data_mode"] == "historical"
    assert history.status_code == 200
    assert history.json()[0]["actual"] == 1200.0


def test_history_rejects_unsupported_limit(monkeypatch, tmp_path: Path) -> None:
    artifact_path = tmp_path / "model.joblib"
    joblib.dump(baseline_artifact(), artifact_path)
    use_artifact(monkeypatch, artifact_path)
    response = TestClient(main.app).get("/api/v1/history?limit=100")
    assert response.status_code == 422


def test_forecast_rejects_unsupported_horizon(monkeypatch, tmp_path: Path) -> None:
    artifact_path = tmp_path / "model.joblib"
    joblib.dump(baseline_artifact(), artifact_path)
    use_artifact(monkeypatch, artifact_path)

    response = TestClient(main.app).get("/api/v1/forecast/latest?horizon=2")

    assert response.status_code == 422
    assert "1, 3, 6, 12, 24" in response.json()["detail"]


def test_explanation_requires_an_explainable_artifact(monkeypatch, tmp_path: Path) -> None:
    artifact_path = tmp_path / "model.joblib"
    joblib.dump(baseline_artifact(), artifact_path)
    use_artifact(monkeypatch, artifact_path)

    response = TestClient(main.app).get("/api/v1/forecast/explain")

    assert response.status_code == 409


def test_model_metadata_exposes_error_analysis(monkeypatch, tmp_path: Path) -> None:
    artifact_path = tmp_path / "model.joblib"
    joblib.dump(baseline_artifact(), artifact_path)
    use_artifact(monkeypatch, artifact_path)

    response = TestClient(main.app).get("/api/v1/model")

    assert response.status_code == 200
    assert response.json()["error_analysis"]["peak_weekday"]["mae"] == 42.0


def test_anomalies_require_anomaly_ready_artifact(monkeypatch, tmp_path: Path) -> None:
    artifact_path = tmp_path / "model.joblib"
    joblib.dump(baseline_artifact(), artifact_path)
    use_artifact(monkeypatch, artifact_path)

    response = TestClient(main.app).get("/api/v1/intelligence/anomalies")

    assert response.status_code == 409


def test_alerts_evaluate_configurable_volume_threshold(monkeypatch, tmp_path: Path) -> None:
    artifact_path = tmp_path / "model.joblib"
    joblib.dump(baseline_artifact(), artifact_path)
    use_artifact(monkeypatch, artifact_path)

    response = TestClient(main.app).get("/api/v1/intelligence/alerts?volume_threshold=100")

    assert response.status_code == 200
    assert response.json()["alerts"][0]["kind"] == "volume_threshold"


def test_alerts_reject_invalid_thresholds(monkeypatch, tmp_path: Path) -> None:
    artifact_path = tmp_path / "model.joblib"
    joblib.dump(baseline_artifact(), artifact_path)
    use_artifact(monkeypatch, artifact_path)

    response = TestClient(main.app).get("/api/v1/intelligence/alerts?volume_threshold=-1")

    assert response.status_code == 422


def test_alerts_trigger_wide_uncertainty_warning(monkeypatch, tmp_path: Path) -> None:
    artifact_path = tmp_path / "model.joblib"
    artifact = baseline_artifact()
    artifact["prediction_intervals"] = {
        "95": {"level": 0.95, "quantile": 600.0, "test_coverage": 95.0, "mean_width": 1200.0}
    }
    joblib.dump(artifact, artifact_path)
    use_artifact(monkeypatch, artifact_path)

    response = TestClient(main.app).get(
        "/api/v1/intelligence/alerts?volume_threshold=99999&uncertainty_width_threshold=1000"
    )

    assert response.status_code == 200
    assert [alert["kind"] for alert in response.json()["alerts"]] == ["forecast_uncertainty"]


def test_weather_scenario_scores_valid_weather_override(monkeypatch, tmp_path: Path) -> None:
    artifact_path = tmp_path / "model.joblib"
    artifact = baseline_artifact()
    artifact["champion"] = "gradient_boosting"
    model = DummyRegressor(strategy="constant", constant=1010.0)
    model.fit(pd.DataFrame({"volume_now": [1.0]}), [1010.0])
    artifact["model"] = model
    joblib.dump(artifact, artifact_path)
    use_artifact(monkeypatch, artifact_path)

    response = TestClient(main.app).post(
        "/api/v1/scenarios/weather", json={"rain_1h": 10, "clouds_all": 80}
    )

    assert response.status_code == 200
    assert response.json()["scenario_prediction"] == 1010.0
    assert response.json()["difference"] == 0.0
    assert response.json()["overrides"] == {"rain_1h": 10.0, "clouds_all": 80.0}


def test_weather_scenario_requires_an_override(monkeypatch, tmp_path: Path) -> None:
    artifact_path = tmp_path / "model.joblib"
    artifact = baseline_artifact()
    artifact["champion"] = "gradient_boosting"
    model = DummyRegressor(strategy="constant", constant=1010.0)
    model.fit(pd.DataFrame({"volume_now": [1.0]}), [1010.0])
    artifact["model"] = model
    joblib.dump(artifact, artifact_path)
    use_artifact(monkeypatch, artifact_path)

    response = TestClient(main.app).post("/api/v1/scenarios/weather", json={})

    assert response.status_code == 422
    assert "at least one" in response.json()["detail"]


def test_weather_scenario_logs_and_lists_recent_runs(monkeypatch, tmp_path: Path) -> None:
    artifact_path = tmp_path / "model.joblib"
    artifact = baseline_artifact()
    artifact["champion"] = "gradient_boosting"
    model = DummyRegressor(strategy="constant", constant=1010.0)
    model.fit(pd.DataFrame({"volume_now": [1.0]}), [1010.0])
    artifact["model"] = model
    joblib.dump(artifact, artifact_path)
    use_artifact(monkeypatch, artifact_path)
    monkeypatch.setattr(
        main,
        "scenario_logs",
        scenario_log_store(tmp_path, "user-1"),
    )
    monkeypatch.setattr(
        main.auth_store,
        "current_user",
        lambda _token: User(id="user-1", name="Analyst", email="analyst@example.test"),
    )

    client = TestClient(main.app)
    post_response = client.post("/api/v1/scenarios/weather", json={"rain_1h": 8})
    recent_response = client.get("/api/v1/scenarios/recent?limit=5")

    assert post_response.status_code == 200
    assert recent_response.status_code == 200
    assert len(recent_response.json()) == 1
    assert recent_response.json()[0]["overrides"] == {"rain_1h": 8.0}


def test_weather_scenario_survives_scenario_log_outage(monkeypatch, tmp_path: Path) -> None:
    artifact_path = tmp_path / "model.joblib"
    artifact = baseline_artifact()
    artifact["champion"] = "gradient_boosting"
    model = DummyRegressor(strategy="constant", constant=1010.0)
    model.fit(pd.DataFrame({"volume_now": [1.0]}), [1010.0])
    artifact["model"] = model
    joblib.dump(artifact, artifact_path)
    use_artifact(monkeypatch, artifact_path)

    class BrokenLogStore:
        def record(self, **_kwargs) -> None:
            raise StorageUnavailableError("offline")

        def recent(self, *, user_id: str, limit: int = 10):
            raise StorageUnavailableError("offline")

    monkeypatch.setattr(main, "scenario_logs", BrokenLogStore())
    monkeypatch.setattr(
        main.auth_store,
        "current_user",
        lambda _token: User(id="user-1", name="Analyst", email="analyst@example.test"),
    )
    client = TestClient(main.app)

    assert client.post("/api/v1/scenarios/weather", json={"rain_1h": 8}).status_code == 200
    assert client.get("/api/v1/scenarios/recent").status_code == 503


def test_recent_scenarios_are_isolated_by_authenticated_user(
    monkeypatch, tmp_path: Path
) -> None:
    artifact_path = tmp_path / "model.joblib"
    artifact = baseline_artifact()
    artifact["champion"] = "gradient_boosting"
    model = DummyRegressor(strategy="constant", constant=1010.0)
    model.fit(pd.DataFrame({"volume_now": [1.0]}), [1010.0])
    artifact["model"] = model
    joblib.dump(artifact, artifact_path)
    use_artifact(monkeypatch, artifact_path)
    monkeypatch.setattr(
        main,
        "scenario_logs",
        scenario_log_store(tmp_path, "user-a", "user-b"),
    )
    active_user = {"id": "user-a"}
    monkeypatch.setattr(
        main.auth_store,
        "current_user",
        lambda _token: User(
            id=active_user["id"], name="Analyst", email=f"{active_user['id']}@example.test"
        ),
    )
    client = TestClient(main.app)

    assert client.post("/api/v1/scenarios/weather", json={"rain_1h": 8}).status_code == 200
    active_user["id"] = "user-b"
    assert client.get("/api/v1/scenarios/recent").json() == []
    assert client.post("/api/v1/scenarios/weather", json={"clouds_all": 90}).status_code == 200
    assert client.get("/api/v1/scenarios/recent").json()[0]["overrides"] == {"clouds_all": 90.0}


def test_recent_scenarios_requires_a_signed_in_user(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(
        main,
        "scenario_logs",
        scenario_log_store(tmp_path, "user-1"),
    )
    monkeypatch.setattr(main.auth_store, "current_user", lambda _token: None)

    response = TestClient(main.app).get("/api/v1/scenarios/recent")

    assert response.status_code == 401


def test_scenario_rename_delete_and_ood_warnings_enforce_user_ownership(
    monkeypatch, tmp_path: Path
) -> None:
    artifact_path = tmp_path / "model.joblib"
    artifact = baseline_artifact()
    artifact["champion"] = "gradient_boosting"
    model = DummyRegressor(strategy="constant", constant=1010.0)
    model.fit(pd.DataFrame({"volume_now": [1.0]}), [1010.0])
    artifact["model"] = model
    joblib.dump(artifact, artifact_path)
    use_artifact(monkeypatch, artifact_path)
    monkeypatch.setattr(main, "scenario_logs", scenario_log_store(tmp_path, "owner-1"))

    active = {"id": "owner-1"}
    monkeypatch.setattr(
        main.auth_store,
        "current_user",
        lambda _token: User(id=active["id"], name="Owner", email=f"{active['id']}@example.test"),
    )
    client = TestClient(main.app)

    created = client.post(
        "/api/v1/scenarios/weather", json={"name": "Monsoon test", "rain_1h": 120}
    )
    assert created.status_code == 200
    assert created.json()["warnings"]

    saved_id = client.get("/api/v1/scenarios/recent").json()[0]["id"]
    assert (
        client.patch(f"/api/v1/scenarios/{saved_id}", json={"name": "Heavy storm"}).status_code
        == 200
    )

    active["id"] = "other-2"
    assert client.patch(f"/api/v1/scenarios/{saved_id}", json={"name": "Hijack"}).status_code == 404
    assert client.delete(f"/api/v1/scenarios/{saved_id}").status_code == 404

    active["id"] = "owner-1"
    assert client.delete(f"/api/v1/scenarios/{saved_id}").status_code == 200
    assert client.get("/api/v1/scenarios/recent").json() == []


def test_alert_preferences_acknowledge_and_system_monitoring(
    monkeypatch, tmp_path: Path
) -> None:
    artifact_path = tmp_path / "model.joblib"
    artifact = baseline_artifact()
    artifact["monitoring"] = {"monitoring_mode": "historical_replay", "feature_drift": []}
    joblib.dump(artifact, artifact_path)
    use_artifact(monkeypatch, artifact_path)

    from api.db import AlertPreferenceStore

    monkeypatch.setattr(main, "alert_prefs", AlertPreferenceStore(seeded_backend(tmp_path, "u1")))
    monkeypatch.setattr(
        main.auth_store,
        "current_user",
        lambda _token: User(id="u1", name="Analyst", email="analyst@example.test"),
    )
    client = TestClient(main.app)

    assert (
        client.put(
            "/api/v1/intelligence/alerts/preferences",
            json={"volume_threshold": 500, "uncertainty_width_threshold": 500},
        ).status_code
        == 200
    )
    alerts = client.get("/api/v1/intelligence/alerts").json()
    assert alerts["unread_count"] == 1
    alert_id = alerts["alerts"][0]["id"]

    assert (
        client.post(
            "/api/v1/intelligence/alerts/acknowledge", json={"alert_ids": [alert_id]}
        ).status_code
        == 200
    )
    assert client.get("/api/v1/intelligence/alerts").json()["unread_count"] == 0

    monitoring = client.get("/api/v1/system/monitoring").json()
    assert monitoring["monitoring"]["monitoring_mode"] == "historical_replay"

    probe_calls = 0
    original_probe = main.auth_store.backend.probe

    def tracked_probe():
        nonlocal probe_calls
        probe_calls += 1
        return original_probe()

    main._PROBE_CACHE.update({"key": None, "expires": 0.0, "value": None})
    monkeypatch.setattr(main.auth_store.backend, "probe", tracked_probe)
    assert client.get("/api/v1/system/monitoring").status_code == 200
    assert client.get("/api/v1/system/monitoring").status_code == 200
    assert probe_calls == 1
