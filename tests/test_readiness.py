from __future__ import annotations

import multiprocessing
import sqlite3
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

import joblib
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from api import auth, main, rate_limit
from api.config import production_issues
from api.db import DatabaseBackend, StorageUnavailableError
from api.rate_limit import AttemptLimiter
from ml.train import SUPPORTED_HORIZONS
from tests.test_api import baseline_artifact


def _attempt_in_worker(path: str) -> int:
    limiter = AttemptLimiter(limit=5, backend=DatabaseBackend(path=Path(path)))
    try:
        limiter.check("same-client")
        return 200
    except HTTPException as exc:
        return exc.status_code


def test_rate_limit_is_atomic_across_processes(tmp_path):
    path = str(tmp_path / "shared.sqlite3")
    # Each worker has its own backend, schema initialization and limiter instance.
    with ProcessPoolExecutor(
        max_workers=4, mp_context=multiprocessing.get_context("spawn")
    ) as pool:
        statuses = list(pool.map(_attempt_in_worker, [path] * 16))
    assert statuses.count(200) == 5
    assert statuses.count(429) == 11


def test_rate_limit_expiry_isolation_and_private_keys(monkeypatch, tmp_path):
    backend = DatabaseBackend(path=tmp_path / "limits.sqlite3")
    limiter = AttemptLimiter(limit=1, window=60, backend=backend)
    monkeypatch.setattr(rate_limit.time, "time", lambda: 1000)
    limiter.check("192.0.2.3")
    with pytest.raises(HTTPException) as blocked:
        limiter.check("192.0.2.3")
    assert blocked.value.status_code == 429
    assert blocked.value.headers["Retry-After"] == "60"
    AttemptLimiter(limit=1, backend=backend, scope="copilot").check("192.0.2.3")
    limiter.check("other-client")
    monkeypatch.setattr(rate_limit.time, "time", lambda: 1060)
    limiter.check("192.0.2.3")
    with backend.session() as db:
        keys = [row["bucket_key"] for row in db.fetchall("SELECT bucket_key FROM rate_limits")]
    assert all(len(key) == 64 and "192.0.2.3" not in key for key in keys)


def test_rate_limit_fails_closed_without_leaking_storage_error(monkeypatch):
    limiter = AttemptLimiter()

    def unavailable():
        raise StorageUnavailableError("secret connection details")

    monkeypatch.setattr(limiter.backend, "session", unavailable)
    with pytest.raises(HTTPException) as failure:
        limiter.check("client")
    assert failure.value.status_code == 503
    assert "secret" not in failure.value.detail


def test_database_probe_distinguishes_missing_and_outdated_schema(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    backend = DatabaseBackend(path=path)
    assert backend.probe()["connected"] is False
    assert not path.exists()
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE users (id TEXT PRIMARY KEY)")
    state = backend.probe()
    assert state["connected"] is True
    assert state["schema_ready"] is False
    assert "scenario_logs.context_json" in state["missing_columns"]
    assert "users.email" in state["missing_columns"]


def test_sqlite_migration_preserves_legacy_scenarios_and_is_idempotent(tmp_path):
    backend = DatabaseBackend(path=tmp_path / "legacy.sqlite3")
    with sqlite3.connect(backend.path) as conn:
        conn.execute("CREATE TABLE scenario_logs (id INTEGER PRIMARY KEY, model_version TEXT, "
                     "overrides_json TEXT, baseline_prediction REAL, scenario_prediction REAL, "
                     "difference REAL, created_at TEXT)")
        conn.execute("INSERT INTO scenario_logs VALUES (1, 'old', '{}', 100, 110, 10, '2018')")
    backend.migrate()
    DatabaseBackend(path=backend.path).migrate()
    assert backend.probe()["schema_ready"] is True
    with backend.session() as db:
        row = db.fetchone("SELECT * FROM scenario_logs WHERE id = 1")
    assert row["baseline_prediction"] == 100
    assert row["context_json"] == "{}"
    assert row["user_id"] is None  # Unowned legacy rows must never become another user's data.


def test_remote_database_does_not_implicitly_migrate(monkeypatch):
    monkeypatch.delenv("FLOWCAST_AUTO_MIGRATE")
    backend = DatabaseBackend(database_url="postgresql://test:test@localhost/test")
    assert not backend.auto_migrate


def _write_all_models(folder: Path):
    for horizon in SUPPORTED_HORIZONS:
        artifact = baseline_artifact()
        target = (datetime.fromisoformat(artifact["latest_issue_time"])
                  + timedelta(hours=horizon)).isoformat()
        artifact.update(horizon_hours=horizon, latest_target_time=target)
        artifact["history"][0]["timestamp"] = target
        joblib.dump(artifact, folder / f"traffic_volume_{horizon}h.joblib")


def test_readiness_verifies_all_models_and_actual_database_schema(monkeypatch, tmp_path):
    _write_all_models(tmp_path)
    model_store = main.ModelStore(tmp_path / "traffic_volume_1h.joblib")
    monkeypatch.setattr(main, "store", model_store)
    client = TestClient(main.app)
    assert client.get("/health/live").json() == {"status": "alive"}
    assert client.get("/health/ready").status_code == 503
    auth.auth_store.backend.migrate()
    ready = client.get("/health/ready")
    assert ready.status_code == 200
    assert len(ready.json()["models"]) == 5
    assert ready.json()["database"]["schema_ready"]
    assert ready.json()["build"]["service_version"] == "0.4.0"
    assert ready.json()["runtime"]["scope"] == "current_process"
    assert model_store.path_for_horizon(24).parent == tmp_path
    model_store.artifacts.pop(24)
    (tmp_path / "traffic_volume_24h.joblib").unlink()
    degraded = client.get("/health/ready")
    assert degraded.status_code == 503
    assert degraded.json()["models"]["24"] == {"ready": False}
    assert client.get("/health/live").status_code == 200


@pytest.mark.parametrize("data", [b"", b"not a model", b"\x80\x04"])
def test_broken_model_returns_safe_unavailable_response(monkeypatch, tmp_path, data):
    path = tmp_path / "private-deployment-path.joblib"
    path.write_bytes(data)
    monkeypatch.setattr(main, "store", main.ModelStore(path))
    response = TestClient(main.app).get("/api/v1/forecast/latest")
    assert response.status_code == 503
    assert str(tmp_path) not in response.text


def test_account_storage_outage_on_saved_data_returns_safe_503(monkeypatch):
    def unavailable(_token):
        raise StorageUnavailableError("database password secret")

    monkeypatch.setattr(main.auth_store, "current_user", unavailable)
    response = TestClient(main.app).get("/api/v1/scenarios/recent")
    assert response.status_code == 503
    assert response.headers["Cache-Control"] == "no-store"
    assert "password" not in response.text


def test_production_configuration_fails_closed_until_secure(monkeypatch):
    monkeypatch.setenv("FLOWCAST_ENV", "production")
    assert len(production_issues()) >= 3
    client = TestClient(main.app)
    assert client.get("/api/v1/model").status_code == 503
    assert client.get("/health/live").status_code == 200
    monkeypatch.setenv("FLOWCAST_COOKIE_SECURE", "true")
    monkeypatch.setenv("FLOWCAST_ALLOW_ORIGINS", "https://flowcast.example.test")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@localhost/test?sslmode=require")
    monkeypatch.setenv("FLOWCAST_AUTO_MIGRATE", "false")
    assert production_issues() == []
    monkeypatch.setenv("FLOWCAST_AUTH_RATE_LIMIT", "100")
    assert any("throttling" in issue for issue in production_issues())
    monkeypatch.delenv("FLOWCAST_AUTH_RATE_LIMIT")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@localhost/test?sslmode=disable")
    assert any("TLS" in issue for issue in production_issues())
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@localhost/test?sslmode=require")
    monkeypatch.setenv("FLOWCAST_TRUSTED_PROXIES", "*")
    assert any("FLOWCAST_TRUSTED_PROXIES" in issue for issue in production_issues())
    monkeypatch.setenv("FLOWCAST_TRUSTED_PROXIES", "10.0.0.0/8")
    monkeypatch.setenv("FLOWCAST_COOKIE_SAMESITE", "invalid")
    assert any("FLOWCAST_COOKIE_SAMESITE" in issue for issue in production_issues())


def test_client_identifier_ignores_spoofed_headers_and_peels_trusted_proxies(monkeypatch):
    from starlette.requests import Request

    def make_request(peer: str, xff: str | None = None) -> Request:
        headers = []
        if xff is not None:
            headers.append((b"x-forwarded-for", xff.encode("latin-1")))
        return Request(
            {
                "type": "http",
                "method": "POST",
                "path": "/api/v1/auth/login",
                "headers": headers,
                "client": (peer, 12345),
            }
        )

    monkeypatch.delenv("FLOWCAST_TRUSTED_PROXIES", raising=False)
    assert (
        rate_limit.client_identifier(make_request("198.51.100.7", "203.0.113.1"))
        == "198.51.100.7"
    )

    monkeypatch.setenv("FLOWCAST_TRUSTED_PROXIES", "10.0.0.0/8, 127.0.0.1/32")
    # Untrusted peer cannot spoof X-Forwarded-For even when trusted proxies are configured.
    assert (
        rate_limit.client_identifier(make_request("198.51.100.7", "203.0.113.1"))
        == "198.51.100.7"
    )
    # Trusted proxy strips right-to-left proxy hops and ignores left-side attacker spoof.
    assert (
        rate_limit.client_identifier(
            make_request("10.0.0.5", "1.2.3.4, 203.0.113.9, 10.0.0.2")
        )
        == "203.0.113.9"
    )
    # Malformed forwarded hop fails safe to immediate peer instead of trusting garbage keys.
    assert rate_limit.client_identifier(make_request("10.0.0.5", "not-an-ip")) == "10.0.0.5"

    # End-to-end auth mutation limiter isolates spoofed vs trusted proxy hops.
    limiter = AttemptLimiter(limit=1, window=60, backend=auth.auth_store.backend, scope="proxy")
    monkeypatch.setattr(auth, "attempt_limiter", limiter)
    auth.auth_store.backend.migrate()
    auth.prepare_mutation(make_request("198.51.100.77", "203.0.113.10"))
    with pytest.raises(HTTPException) as blocked:
        auth.prepare_mutation(make_request("198.51.100.77", "203.0.113.11"))
    assert blocked.value.status_code == 429
    auth.prepare_mutation(make_request("10.0.0.5", "1.1.1.1, 203.0.113.20, 10.0.0.2"))
