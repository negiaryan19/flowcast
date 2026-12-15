import json

import pytest

from scripts import production_smoke
from scripts.load_test import percentile


def test_load_test_percentiles_use_nearest_rank() -> None:
    values = [10.0, 20.0, 30.0, 40.0, 50.0]
    assert percentile(values, 0.5) == 30.0
    assert percentile(values, 0.95) == 50.0


def test_production_smoke_detects_mismatched_release_metadata(monkeypatch) -> None:
    class _FakeResp:
        def __init__(self, body: str, headers: dict[str, str] | None = None, status: int = 200):
            self._body = body.encode("utf-8")
            self.headers = headers or {}
            self.status = status

        def read(self) -> bytes:
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    html = (
        '<html><head><meta name="flowcast-app-version" content="0.4.0" />'
        '<meta name="flowcast-build-sha" content="deadbee" />'
        "<title>FlowCast Traffic Operations</title></head></html>"
    )

    def fake_urlopen(req, timeout=30):
        url = req if isinstance(req, str) else req.full_url
        if url == "https://ui.example":
            return _FakeResp(html)
        if url.endswith("/health/ready"):
            return _FakeResp(
                json.dumps(
                    {
                        "status": "ready",
                        "models": {str(h): {"ready": True} for h in (1, 3, 6, 12, 24)},
                        "database": {"connected": True, "schema_ready": True},
                        "configuration_issues": [],
                        "build": {"service_version": "0.4.0", "commit_sha": "abc1234" + "0" * 33},
                    }
                ),
                headers={"X-Request-ID": "req-1", "Server-Timing": "total;dur=1"},
            )
        if "/api/v1/forecast/latest" in url:
            horizon = int(url.split("horizon=")[1])
            return _FakeResp(
                json.dumps(
                    {
                        "horizon_hours": horizon,
                        "issue_time": "2018-09-30T22:00:00",
                        "target_time": "2018-09-30T23:00:00",
                        "units": "vehicles/hour",
                        "model_version": f"0.6.0-h{horizon}",
                    }
                )
            )
        if "/api/v1/model" in url:
            horizon = int(url.split("horizon=")[1])
            return _FakeResp(
                json.dumps(
                    {
                        "model_version": f"0.6.0-h{horizon}",
                        "interval_method": "cqr",
                        "interval_calibration": {"method": "cqr"},
                    }
                )
            )
        if url.endswith("/api/v1/auth/me"):
            return _FakeResp("{}", headers={"Access-Control-Allow-Origin": "https://ui.example"})
        if url.endswith("/api/v1/copilot/status"):
            return _FakeResp(json.dumps({"configured": False, "tools": list(range(15))}))
        raise AssertionError(f"Unexpected URL {url}")

    monkeypatch.setattr(production_smoke, "urlopen", fake_urlopen)
    with pytest.raises(AssertionError):
        production_smoke.verify(
            "https://ui.example",
            "https://api.example",
            expected_sha="abc1234",
            expected_app_version="0.4.0",
            expected_model_version_prefix="0.6.0",
            expected_interval_method="cqr",
            require_frontend_sha=True,
        )

    matched_html = html.replace("deadbee", "abc1234")
    original = fake_urlopen
    monkeypatch.setattr(
        production_smoke,
        "urlopen",
        lambda req, timeout=30: (
            _FakeResp(matched_html)
            if (req if isinstance(req, str) else req.full_url) == "https://ui.example"
            else original(req, timeout=timeout)
        ),
    )
    checks = production_smoke.verify(
        "https://ui.example",
        "https://api.example",
        expected_sha="abc1234",
        expected_app_version="0.4.0",
        expected_model_version_prefix="0.6.0",
        expected_interval_method="cqr",
        require_frontend_sha=True,
    )
    assert checks == ["frontend", "readiness", "five horizons", "CORS", "Copilot status"]
    production_smoke.verify(
        "https://ui.example", "https://api.example",
        expected_sha="abc1234" + "0" * 33, require_frontend_sha=True,
    )
    with pytest.raises(AssertionError):
        production_smoke.verify(
            "https://ui.example",
            "https://api.example",
            expected_sha="abc1234",
            expected_model_version_prefix="0.5.0",
        )
    with pytest.raises(AssertionError):
        production_smoke.verify(
            "https://ui.example",
            "https://api.example",
            expected_sha="abc1234",
            expected_interval_method="residual_conformal",
        )
