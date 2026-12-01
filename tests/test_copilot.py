from __future__ import annotations

from pathlib import Path

import joblib
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sklearn.dummy import DummyRegressor

from api import copilot, main
from api.auth import User
from api.db import CopilotChatStore
from tests.test_api import baseline_artifact, seeded_backend, use_artifact


def test_copilot_status_reports_unconfigured_without_api_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    response = TestClient(main.app).get("/api/v1/copilot/status")
    assert response.status_code == 200
    assert response.json()["configured"] is False
    assert "get_traffic_forecast" in response.json()["tools"]


def test_copilot_chat_returns_503_when_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    response = TestClient(main.app).post(
        "/api/v1/copilot/chat", json={"question": "Why is traffic rising?", "horizon": 1}
    )
    assert response.status_code == 503
    assert "GEMINI_API_KEY" in response.json()["detail"]


def test_copilot_tools_execute_grounded_against_artifact(tmp_path: Path) -> None:
    artifact_path = tmp_path / "model.joblib"
    artifact = baseline_artifact()
    artifact["champion"] = "gradient_boosting"
    model = DummyRegressor(strategy="constant", constant=2400.0)
    model.fit(pd.DataFrame({"volume_now": [1.0]}), [2400.0])
    artifact["model"] = model
    artifact["traffic_pattern_summary"] = {"peak_hour": 16, "mean_volume": 3200.0}
    artifact["monitoring"] = {"monitoring_mode": "historical_replay"}
    joblib.dump(artifact, artifact_path)
    store = main.ModelStore(artifact_path)

    forecast = copilot.execute_tool("get_traffic_forecast", {"horizon": 1}, store)
    stats = copilot.execute_tool("get_traffic_statistics", {}, store)
    models = copilot.execute_tool("compare_models", {"horizon": 1}, store)
    health = copilot.execute_tool("get_model_health", {"horizon": 1}, store)
    scenario = copilot.execute_tool("simulate_weather_scenario", {"rain_1h": 80.0}, store)
    bad = copilot.execute_tool("drop_table", {}, store)

    assert forecast["predicted_volume"] == 2400.0
    assert stats["summary"]["peak_hour"] == 16
    assert models["champion"] == "gradient_boosting"
    assert health["monitoring"]["monitoring_mode"] == "historical_replay"
    assert scenario["warnings"]
    assert "Unknown tool" in bad["error"]


def test_copilot_chat_executes_gemini_tool_roundtrip_and_isolates_history(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    artifact_path = tmp_path / "model.joblib"
    joblib.dump(baseline_artifact(), artifact_path)
    use_artifact(monkeypatch, artifact_path)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(
        main, "copilot_chats", CopilotChatStore(seeded_backend(tmp_path, "u1", "u2"))
    )

    current = {"user": User(id="u1", name="One", email="one@example.test")}
    monkeypatch.setattr(main.auth_store, "current_user", lambda _token: current["user"])

    responses = iter(
        [
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "functionCall": {
                                        "name": "get_traffic_forecast",
                                        "args": {"horizon": 1},
                                    }
                                }
                            ]
                        }
                    }
                ]
            },
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": (
                                        "The 1h historical forecast is 1234.0 vehicles/hour."
                                    )
                                }
                            ]
                        }
                    }
                ]
            },
        ]
    )
    monkeypatch.setattr(copilot, "_call_gemini", lambda *_a, **_kw: next(responses))

    client = TestClient(main.app)
    reply = client.post("/api/v1/copilot/chat", json={"question": "What is the forecast?"})
    assert reply.status_code == 200
    assert reply.json()["tools_used"] == ["get_traffic_forecast"]
    assert "1234.0" in reply.json()["answer"]

    u1_history = client.get("/api/v1/copilot/history")
    assert len(u1_history.json()) == 2

    current["user"] = User(id="u2", name="Two", email="two@example.test")
    u2_history = client.get("/api/v1/copilot/history")
    assert u2_history.json() == []
