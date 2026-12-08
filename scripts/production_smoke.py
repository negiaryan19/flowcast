"""Read-only verification for a deployed FlowCast frontend and API."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

HORIZONS = (1, 3, 6, 12, 24)


def fetch_json(url: str, *, origin: str | None = None) -> tuple[dict[str, Any], Any]:
    headers = {"Accept": "application/json"}
    if origin:
        headers["Origin"] = origin
    with urlopen(Request(url, headers=headers), timeout=90) as response:
        return json.load(response), response.headers


def verify(frontend: str, backend: str, expected_sha: str | None = None) -> list[str]:
    frontend, backend = frontend.rstrip("/"), backend.rstrip("/")
    checks: list[str] = []
    with urlopen(frontend, timeout=30) as response:
        html = response.read().decode("utf-8")
        assert response.status == 200 and "FlowCast Traffic Operations" in html
    checks.append("frontend")

    ready, headers = fetch_json(f"{backend}/health/ready")
    assert ready["status"] == "ready"
    assert sorted(map(int, ready["models"])) == list(HORIZONS)
    assert all(model["ready"] for model in ready["models"].values())
    assert ready["database"]["connected"] and ready["database"]["schema_ready"]
    assert not ready["configuration_issues"]
    if expected_sha:
        actual = ready["build"].get("commit_sha")
        assert actual and actual.startswith(expected_sha), (actual, expected_sha)
    assert headers["X-Request-ID"] and headers["Server-Timing"]
    checks.append("readiness")

    for horizon in HORIZONS:
        query = urlencode({"horizon": horizon})
        forecast, _ = fetch_json(f"{backend}/api/v1/forecast/latest?{query}")
        assert forecast["horizon_hours"] == horizon
        assert forecast["issue_time"] < forecast["target_time"]
        assert forecast["units"] == "vehicles/hour"
    checks.append("five horizons")

    preflight = Request(
        f"{backend}/api/v1/auth/me",
        method="OPTIONS",
        headers={
            "Origin": frontend,
            "Access-Control-Request-Method": "GET",
        },
    )
    with urlopen(preflight, timeout=30) as response:
        assert response.status == 200
        assert response.headers.get("Access-Control-Allow-Origin") == frontend
    checks.append("CORS")

    status, _ = fetch_json(f"{backend}/api/v1/copilot/status")
    assert isinstance(status["configured"], bool) and len(status["tools"]) >= 11
    checks.append("Copilot status")
    return checks


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--frontend", required=True)
    parser.add_argument("--backend", required=True)
    parser.add_argument("--expected-sha")
    args = parser.parse_args()
    try:
        checks = verify(args.frontend, args.backend, args.expected_sha)
    except (AssertionError, KeyError, HTTPError, URLError, TimeoutError) as exc:
        print(f"Production smoke failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print("Production smoke passed: " + ", ".join(checks))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
