"""Read-only verification for a deployed FlowCast frontend and API."""

from __future__ import annotations

import argparse
import json
import re
import sys
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

HORIZONS = (1, 3, 6, 12, 24)
_META_RE_TEMPLATE = r'<meta\s+name="{name}"\s+content="([^"]*)"'


def _meta_value(html: str, name: str) -> str:
    match = re.search(_META_RE_TEMPLATE.format(name=re.escape(name)), html, re.IGNORECASE)
    return match.group(1).strip() if match else ""


def fetch_json(url: str, *, origin: str | None = None) -> tuple[dict[str, Any], Any]:
    headers = {"Accept": "application/json"}
    if origin:
        headers["Origin"] = origin
    with urlopen(Request(url, headers=headers), timeout=90) as response:
        return json.load(response), response.headers


def verify(
    frontend: str,
    backend: str,
    expected_sha: str | None = None,
    *,
    expected_app_version: str | None = None,
    expected_model_version_prefix: str | None = None,
    expected_interval_method: str | None = None,
    require_frontend_sha: bool = False,
) -> list[str]:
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

    api_version = ready.get("build", {}).get("service_version")
    ui_version = _meta_value(html, "flowcast-app-version")
    if expected_app_version:
        assert api_version == expected_app_version, (api_version, expected_app_version)
    if ui_version:
        assert ui_version == api_version, (ui_version, api_version)

    ui_sha = _meta_value(html, "flowcast-build-sha").lower()
    actual = (ready["build"].get("commit_sha") or "").lower()
    if require_frontend_sha:
        assert ui_sha and ui_sha != "local" and actual, (ui_sha, actual)
        assert actual.startswith(ui_sha) or ui_sha.startswith(actual), (ui_sha, actual)
    if expected_sha:
        expected_prefix = expected_sha.lower()
        assert actual and actual.startswith(expected_prefix), (actual, expected_sha)
        if require_frontend_sha or ui_sha:
            assert ui_sha and (actual.startswith(ui_sha) or ui_sha.startswith(actual)), (
                ui_sha, actual
            )
    assert headers["X-Request-ID"] and headers["Server-Timing"]
    checks.append("readiness")

    for horizon in HORIZONS:
        query = urlencode({"horizon": horizon})
        forecast, _ = fetch_json(f"{backend}/api/v1/forecast/latest?{query}")
        assert forecast["horizon_hours"] == horizon
        assert forecast["issue_time"] < forecast["target_time"]
        assert forecast["units"] == "vehicles/hour"
        if expected_model_version_prefix or expected_interval_method:
            model_meta, _ = fetch_json(f"{backend}/api/v1/model?{query}")
            if expected_model_version_prefix:
                expected_mv = f"{expected_model_version_prefix}-h{horizon}"
                assert model_meta.get("model_version") == expected_mv, (
                    model_meta.get("model_version"),
                    expected_mv,
                )
                assert forecast.get("model_version") == expected_mv, (
                    forecast.get("model_version"),
                    expected_mv,
                )
            if expected_interval_method:
                assert model_meta.get("interval_method") == expected_interval_method, (
                    model_meta.get("interval_method"),
                    expected_interval_method,
                )
                assert (model_meta.get("interval_calibration") or {}).get(
                    "method"
                ) == expected_interval_method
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
    parser.add_argument("--expected-app-version")
    parser.add_argument("--expected-model-version-prefix")
    parser.add_argument("--expected-interval-method")
    parser.add_argument("--require-frontend-sha", action="store_true")
    args = parser.parse_args()
    try:
        checks = verify(
            args.frontend,
            args.backend,
            args.expected_sha,
            expected_app_version=args.expected_app_version,
            expected_model_version_prefix=args.expected_model_version_prefix,
            expected_interval_method=args.expected_interval_method,
            require_frontend_sha=args.require_frontend_sha,
        )
    except (AssertionError, KeyError, HTTPError, URLError, TimeoutError) as exc:
        print(f"Production smoke failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print("Production smoke passed: " + ", ".join(checks))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
