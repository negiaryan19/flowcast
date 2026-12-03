from __future__ import annotations

import sqlite3

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api import copilot, main
from api.auth import User
from api.db import DatabaseBackend
from ml.diagnostics import replay_monitoring
from ml.forecast import identity, select_forecast
from ml.scenarios import scenario_distribution_warnings
from tests.test_api import scenario_log_store
from tests.test_forecast_context import replay_artifact


def with_anomalies() -> dict:
    artifact = replay_artifact(3)
    for point in artifact["history"]:
        point["anomaly"] = {
            "timestamp": point["issue_time"],
            "actual": point["features"]["volume_now"],
            "is_anomaly": True,
            "normality_score": -0.2,
            "z_score": 3.0,
            "method": "isolation_forest+z_score",
            "severity": "high",
            "signals": [],
            "value_kind": "observed",
        }
    return artifact


def test_anomalies_and_alerts_use_observed_issue_time_not_forecast_target(monkeypatch) -> None:
    artifact = with_anomalies()
    monkeypatch.setattr(main.store, "artifacts", {3: artifact})
    point = artifact["history"][0]
    selected = select_forecast(artifact, point["timestamp"])
    client = TestClient(main.app)
    params = {"horizon": 3, "target_time": point["timestamp"]}
    anomalies = client.get("/api/v1/intelligence/anomalies", params=params).json()
    assert len(anomalies) == 1
    assert anomalies[0]["timestamp"] == point["issue_time"]
    assert anomalies[0]["actual"] == point["features"]["volume_now"]
    assert anomalies[0]["actual"] != point["actual"]
    alerts = client.get(
        "/api/v1/intelligence/alerts",
        params={**params, "volume_threshold": selected["predicted_volume"]},
    ).json()
    assert alerts["context"] == identity(selected)
    assert {a["value_kind"] for a in alerts["alerts"]} == {"forecast", "observed"}
    assert all(a["timestamp"] == point["issue_time"] for a in alerts["alerts"])


@pytest.mark.parametrize("value", ["nan", "inf", "-1"])
def test_nonfinite_or_negative_alert_thresholds_are_rejected(value) -> None:
    assert (
        TestClient(main.app)
        .get(f"/api/v1/intelligence/alerts?volume_threshold={value}")
        .status_code
        == 422
    )


def test_uncertainty_alert_uses_selected_interval_without_double_rounding(monkeypatch) -> None:
    artifact = replay_artifact()
    artifact["prediction_intervals"] = {"95": {"level": 0.95, "quantile": 4.53}}
    monkeypatch.setattr(artifact["model"], "predict", lambda _frame: [105.26])
    monkeypatch.setattr(main.store, "artifacts", {1: artifact})
    client = TestClient(main.app)
    interval = client.get("/api/v1/forecast/latest").json()["prediction_intervals"]["95"]
    assert interval["upper"] - interval["lower"] == pytest.approx(9.1)
    response = client.get(
        "/api/v1/intelligence/alerts",
        params={"uncertainty_width_threshold": 9.05, "volume_threshold": 50000},
    )
    assert response.status_code == 200
    assert [alert["kind"] for alert in response.json()["alerts"]] == ["forecast_uncertainty"]


def test_monitoring_uses_only_observations_available_by_issue_time() -> None:
    times = pd.date_range("2024-01-01", periods=40, freq="h")
    history = [
        {
            "issue_time": t.isoformat(),
            "timestamp": (t + pd.Timedelta(hours=3)).isoformat(),
            "actual": 110.0,
            "predicted": 100.0,
        }
        for t in times
    ]
    artifact = {"history": history}
    selected = {"issue_time": times[20].isoformat()}
    before = replay_monitoring(artifact, selected)
    assert before["sample_count"] == 18
    assert before["pending_observations"] == 3
    assert before["metrics"]["mae"] == 10.0
    for point in history:
        if point["timestamp"] > selected["issue_time"]:
            point["actual"] = 999999.0
    assert replay_monitoring(artifact, selected) == before
    early = replay_monitoring(artifact, {"issue_time": times[0].isoformat()})
    assert early["status"] == "insufficient_data"
    assert early["metrics"] is None


def test_scenario_preserves_identity_features_and_owner(monkeypatch, tmp_path) -> None:
    artifact = replay_artifact(3)
    monkeypatch.setattr(main.store, "artifacts", {3: artifact})
    logs = scenario_log_store(tmp_path, "owner", "other")
    monkeypatch.setattr(main, "scenario_logs", logs)
    active = {"id": "owner"}
    monkeypatch.setattr(
        main.auth_store,
        "current_user",
        lambda _t: User(id=active["id"], name="Test", email="a@example.test"),
    )
    selected = select_forecast(artifact, artifact["history"][0]["timestamp"])
    original = dict(selected["features"])
    client = TestClient(main.app)
    response = client.post(
        "/api/v1/scenarios/weather",
        json={"horizon": 3, "target_time": selected["target_time"], "rain_1h": 3.0},
    ).json()
    assert response["context"] == identity(selected)
    assert response["baseline_prediction"] == selected["predicted_volume"]
    assert response["saved"] is True
    assert selected["features"] == original
    saved = client.get("/api/v1/scenarios/recent").json()[0]
    assert saved["context"] == identity(selected)
    active["id"] = "other"
    assert client.get("/api/v1/scenarios/recent").json() == []
    result = copilot.execute_tool(
        "get_saved_scenarios",
        {},
        main.store,
        context=identity(selected),
        scenario_reader=lambda limit: logs.recent(user_id=active["id"], limit=limit),
    )
    assert result["scenarios"] == []
    assert client.delete(f"/api/v1/scenarios/{saved['id']}").status_code == 404


def test_scenario_untrusted_origin_rejected_before_writes(monkeypatch) -> None:
    def fail(*_args, **_kwargs):
        raise AssertionError("Database write must not execute for untrusted origin")

    monkeypatch.setattr(main.scenario_logs, "record", fail)
    response = TestClient(main.app).post(
        "/api/v1/scenarios/weather",
        headers={"Origin": "https://untrusted.example"},
        content='{"rain_1h": 1}',
    )
    assert response.status_code == 403


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/api/v1/auth/register"),
        ("POST", "/api/v1/auth/login"),
        ("POST", "/api/v1/auth/logout"),
        ("PUT", "/api/v1/intelligence/alerts/preferences"),
        ("POST", "/api/v1/intelligence/alerts/acknowledge"),
        ("POST", "/api/v1/scenarios/weather"),
        ("PATCH", "/api/v1/scenarios/1"),
        ("DELETE", "/api/v1/scenarios/1"),
        ("DELETE", "/api/v1/copilot/history"),
        ("POST", "/api/v1/copilot/chat"),
    ],
)
def test_all_protected_routes_reject_untrusted_origin_before_validation_or_db(
    monkeypatch, method: str, path: str
) -> None:
    def fail(*_args, **_kwargs):
        raise AssertionError("Storage or handler must not run for untrusted origin")

    from api import auth

    monkeypatch.setattr(auth.attempt_limiter, "check", fail)
    monkeypatch.setattr(auth.auth_store, "register", fail)
    monkeypatch.setattr(auth.auth_store, "authenticate", fail)
    monkeypatch.setattr(auth.auth_store, "current_user", fail)
    monkeypatch.setattr(auth.auth_store, "logout", fail)
    monkeypatch.setattr(main.alert_prefs, "save", fail)
    monkeypatch.setattr(main.scenario_logs, "record", fail)
    monkeypatch.setattr(main.scenario_logs, "rename", fail)
    monkeypatch.setattr(main.scenario_logs, "delete", fail)
    monkeypatch.setattr(main.copilot_chats, "clear", fail)
    monkeypatch.setattr(main.copilot_chats, "append", fail)
    monkeypatch.setattr(main.copilot_limiter, "check", fail)

    client = TestClient(main.app)
    response = client.request(
        method,
        path,
        headers={"Origin": "https://untrusted.example", "Content-Type": "application/json"},
        content="{malformed-json",
    )
    assert response.status_code == 403
    assert response.headers.get("cache-control") == "no-store"

    # Without an untrusted Origin header, malformed JSON fails validation on payload-taking routes.
    if method in {"POST", "PUT", "PATCH"} and path != "/api/v1/auth/logout":
        same_origin = client.request(
            method,
            path,
            headers={"Content-Type": "application/json"},
            content="{malformed-json",
        )
        assert same_origin.status_code == 422


def test_weather_support_is_empirical_and_constant_snow_is_reported() -> None:
    support = {"snow_1h": {"min": 0.0, "max": 0.0}}
    assert (
        "outside the training range"
        in scenario_distribution_warnings({"snow_1h": 10.0}, support)[0]
    )
    assert "constant" in scenario_distribution_warnings({"snow_1h": 0.0}, support)[0]


def test_legacy_sqlite_migration_preserves_old_scenarios(tmp_path) -> None:
    path = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE scenario_logs (id INTEGER PRIMARY KEY, model_version TEXT, "
            "overrides_json TEXT, baseline_prediction REAL, scenario_prediction REAL, "
            "difference REAL, created_at TEXT)"
        )
        conn.execute(
            "INSERT INTO scenario_logs VALUES (1, 'old', '{}', 100, 120, 20, '2024-01-01')"
        )
    backend = DatabaseBackend(path=path)
    for _ in range(2):
        with backend.session() as db:
            row = db.fetchone("SELECT * FROM scenario_logs WHERE id = 1")
            assert row["model_version"] == "old"
            assert row["context_json"] == "{}"
            assert row["user_id"] is None
