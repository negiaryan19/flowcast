import json
import re
import tomllib
from pathlib import Path

import yaml


def test_render_uses_readiness_health_check() -> None:
    manifest = yaml.safe_load(Path("render.yaml").read_text(encoding="utf-8"))
    service = next(item for item in manifest["services"] if item["name"] == "flowcast-api")
    assert service["healthCheckPath"] == "/health/ready"
    env_vars = {item["key"]: item for item in service["envVars"]}
    assert env_vars["FLOWCAST_ENV"]["value"] == "production"
    assert env_vars["FLOWCAST_AUTO_MIGRATE"]["value"] == "false"
    assert env_vars["FLOWCAST_COOKIE_SECURE"]["value"] == "true"
    assert env_vars["FLOWCAST_COOKIE_SAMESITE"]["value"] == "none"


def test_dependency_and_version_manifests_are_synchronized() -> None:
    pyproject = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    app_version = pyproject["project"]["version"]
    pkg = json.loads(Path("frontend/package.json").read_text(encoding="utf-8"))
    lock = json.loads(Path("frontend/package-lock.json").read_text(encoding="utf-8"))
    assert pkg["version"] == app_version
    assert lock["version"] == app_version
    assert lock["packages"][""]["version"] == app_version

    uv_lock = tomllib.loads(Path("uv.lock").read_text(encoding="utf-8"))
    flowcast_pkg = next(item for item in uv_lock["package"] if item["name"] == "flowcast")
    assert flowcast_pkg["version"] == app_version

    from api.runtime import SERVICE_VERSION

    assert SERVICE_VERSION == app_version
    runtime_ts = Path("frontend/src/runtime.ts").read_text(encoding="utf-8")
    assert f'APP_VERSION = "{app_version}"' in runtime_ts

    req_lines = [
        line.strip()
        for line in Path("requirements.txt").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert set(req_lines) == set(pyproject["project"]["dependencies"])

    dev_lines = [
        line.strip()
        for line in Path("requirements-dev.txt").read_text(encoding="utf-8").splitlines()
        if line.strip()
        and not line.strip().startswith("#")
        and line.strip() != "-r requirements.txt"
    ]
    assert set(dev_lines) == set(pyproject["project"]["optional-dependencies"]["dev"])


def test_ci_and_dockerfile_match_model_bundle_and_smoke_checks() -> None:
    dockerfile = Path("Dockerfile").read_text(encoding="utf-8")
    ci = yaml.safe_load(Path(".github/workflows/ci.yml").read_text(encoding="utf-8"))

    url_match = re.search(r"ARG FLOWCAST_MODEL_BUNDLE_URL=(\S+)", dockerfile)
    sha_match = re.search(r"ARG FLOWCAST_MODEL_BUNDLE_SHA256=([0-9a-f]{64})", dockerfile)
    assert url_match and sha_match

    browser_steps = "\n".join(
        step.get("run", "") for step in ci["jobs"]["browser"]["steps"]
    )
    assert url_match.group(1) in browser_steps
    assert sha_match.group(1) in browser_steps
    assert "chromium firefox webkit" in browser_steps
    assert ci["jobs"]["browser"]["steps"][-1]["env"]["FLOWCAST_CROSS_BROWSER"] == "true"

    backend_steps = "\n".join(step.get("run", "") for step in ci["jobs"]["backend"]["steps"])
    assert "uv lock --check" in backend_steps
    assert "test_postgres_integration.py" in backend_steps

    container_steps = "\n".join(
        step.get("run", "") for step in ci["jobs"]["containers"]["steps"]
    )
    assert "docker build" in container_steps
    assert "-t flowcast-api:ci ." in container_steps
    assert "FLOWCAST_GIT_SHA" in container_steps
    assert "/health/ready" in container_steps
    assert "docker build -t flowcast-frontend:ci" in container_steps
    assert "/northline" in container_steps
    assert "--expected-model-version-prefix 0.6.0" in container_steps
    assert "--expected-interval-method cqr" in container_steps
    assert "--require-frontend-sha" in container_steps
    app_version = tomllib.loads(Path("pyproject.toml").read_text())["project"]["version"]
    assert f"--expected-app-version {app_version}" in container_steps
    assert "/models-v0.6.0/flowcast-models-v0.6.0.clean.tar.gz" in url_match.group(1)

    dockerignore_lines = [
        line.strip()
        for line in Path(".dockerignore").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert dockerignore_lines[0] == "**"
    assert not any(
        line.startswith("!")
        and any(secret in line for secret in (".env", "reports", "artifacts", "data"))
        for line in dockerignore_lines
    )
