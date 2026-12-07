from __future__ import annotations

from pathlib import Path
from urllib import error as url_error

import joblib
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sklearn.dummy import DummyRegressor

from api import copilot, main
from api.auth import User
from api.db import CopilotChatStore
from ml.forecast import identity, select_forecast
from tests.test_api import baseline_artifact, seeded_backend, use_artifact
from tests.test_forecast_context import replay_artifact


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


def test_gemini_permission_failure_returns_actionable_sanitized_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def denied(*_args, **_kwargs):
        raise url_error.HTTPError(
            "https://generativelanguage.googleapis.com/redacted",
            403,
            "forbidden secret-provider-detail",
            None,
            None,
        )

    monkeypatch.setattr(copilot.url_request, "urlopen", denied)
    with pytest.raises(copilot.CopilotUnavailableError) as exc_info:
        copilot._call_gemini({}, "secret-test-key", "gemini-test")

    message = str(exc_info.value)
    assert "Generative Language API" in message
    assert "restrictions" in message
    assert "secret-test-key" not in message
    assert "secret-provider-detail" not in message


def test_gemini_request_uses_api_key_header_not_query_string(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = {}

    class _FakeResp:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return b'{"candidates": []}'

    def fake_urlopen(req, timeout=25):
        captured["url"] = req.full_url
        captured["headers"] = dict(req.header_items())
        return _FakeResp()

    monkeypatch.setattr(copilot.url_request, "urlopen", fake_urlopen)
    copilot._call_gemini({"contents": []}, "super-secret-key", "gemini-2.5-flash")
    assert "super-secret-key" not in captured["url"]
    assert "?key=" not in captured["url"]
    assert captured["headers"].get("X-goog-api-key") == "super-secret-key"

    with pytest.raises(copilot.CopilotUnavailableError, match="GEMINI_MODEL"):
        copilot._call_gemini({"contents": []}, "super-secret-key", "../bad-model")


def test_copilot_tools_execute_grounded_against_artifact(tmp_path: Path) -> None:
    artifact_path = tmp_path / "model.joblib"
    artifact = baseline_artifact()
    artifact["champion"] = "gradient_boosting"
    model = DummyRegressor(strategy="constant", constant=2400.0)
    model.fit(pd.DataFrame({"volume_now": [1.0]}), [2400.0])
    artifact["model"] = model
    artifact["traffic_pattern_summary"] = {"peak_hour": 16, "mean_volume": 3200.0}
    artifact["evaluation"]["test"] = {"champion": {"mae": 20.0, "rmse": 25.0, "wape": 2.0}}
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
                                {"text": ("The 1h historical forecast is 1234.0 vehicles/hour.")}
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


def provider_response(part: dict) -> dict:
    return {"candidates": [{"content": {"parts": [part]}}]}


def test_ungrounded_provider_answer_is_withheld(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-only")
    monkeypatch.setattr(main.store, "artifacts", {1: replay_artifact()})
    monkeypatch.setattr(
        copilot,
        "_call_gemini",
        lambda *_a: provider_response({"text": "Forecast is 999999 vehicles/hour."}),
    )
    with pytest.raises(
        copilot.CopilotUnavailableError, match="ungrounded provider answer was withheld"
    ):
        copilot.answer_question("What is the forecast?", main.store)


@pytest.mark.parametrize(
    "field,value",
    [("target_time", "1900-01-01T00:00:00"), ("horizon_hours", 24), ("model_version", "different")],
)
def test_tool_result_for_other_forecast_is_rejected(monkeypatch, field, value) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-only")
    artifact = replay_artifact()
    monkeypatch.setattr(main.store, "artifacts", {1: artifact})
    wrong = {**identity(select_forecast(artifact)), field: value}
    monkeypatch.setattr(copilot, "execute_tool", lambda *_a, **_kw: wrong)
    monkeypatch.setattr(
        copilot,
        "_call_gemini",
        lambda *_a: provider_response(
            {"functionCall": {"name": "get_traffic_forecast", "args": {}}}
        ),
    )
    with pytest.raises(
        copilot.CopilotUnavailableError, match="different timestamp, horizon or model"
    ):
        copilot.answer_question("What is the forecast?", main.store)


def test_provider_cannot_append_fabricated_claim_after_valid_tool(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-only")
    artifact = replay_artifact(3)
    monkeypatch.setattr(main.store, "artifacts", {3: artifact})
    target = artifact["history"][0]["target_time"]
    replies = iter(
        [
            provider_response({"functionCall": {"name": "get_traffic_forecast", "args": {}}}),
            provider_response({"text": "999999 cars are live on the road."}),
        ]
    )
    monkeypatch.setattr(copilot, "_call_gemini", lambda *_a: next(replies))
    reply = copilot.answer_question("Forecast?", main.store, horizon=3, target_time=target)
    assert reply["context"]["target_time"] == target
    assert reply["context"]["horizon_hours"] == 3
    assert "999999" not in reply["answer"]
    assert "simulated" in reply["answer"]
    assert str(reply["evidence"][0]["result"]["predicted_volume"]) in reply["answer"]


@pytest.mark.parametrize(
    "args",
    [{"horizon": "tomorrow"}, {"horizon": True}, {"limit": 1000}, {"user_id": "someone-else"}],
)
def test_invalid_tool_arguments_fail_without_inference(args) -> None:
    assert "error" in copilot.execute_tool("get_historical_traffic", args, object())


def test_saved_scenario_tool_requires_authenticated_reader(monkeypatch) -> None:
    monkeypatch.setattr(main.store, "artifacts", {1: replay_artifact()})
    assert "Sign in" in copilot.execute_tool("get_saved_scenarios", {}, main.store)["error"]
    result = copilot.execute_tool(
        "get_saved_scenarios",
        {},
        main.store,
        scenario_reader=lambda _limit: [{"id": 5, "name": "Owned only"}],
    )
    assert result["scenarios"] == [{"id": 5, "name": "Owned only"}]


def test_missing_data_is_not_reported_as_a_successful_tool(monkeypatch) -> None:
    monkeypatch.setattr(main.store, "artifacts", {1: replay_artifact()})
    for tool in [
        "get_traffic_statistics",
        "compare_models",
        "get_anomalies",
        "compare_traffic_periods",
    ]:
        assert "error" in copilot.execute_tool(tool, {}, main.store)


def test_alert_tool_validates_nested_forecast_context(monkeypatch) -> None:
    monkeypatch.setattr(main.store, "artifacts", {1: replay_artifact()})
    result = copilot.execute_tool(
        "get_traffic_alerts",
        {},
        main.store,
        alert_reader=lambda: {"context": {"horizon_hours": 24}, "alerts": []},
    )
    assert "error" in result
