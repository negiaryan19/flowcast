from __future__ import annotations

from pathlib import Path

import psycopg
import pytest

from api import auth
from api.db import (
    SCHEMA_PATH,
    DatabaseBackend,
    ScenarioLogStore,
    StorageUnavailableError,
    _postgres_connect_kwargs,
    _sql_statements,
    resolve_database_url,
)


def test_resolve_database_url_validates_scheme(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert resolve_database_url() is None
    assert resolve_database_url("   ") is None
    assert resolve_database_url("postgresql://u:p@localhost:5432/db").startswith("postgresql://")
    assert resolve_database_url("postgres://u:p@localhost:5432/db").startswith("postgres://")
    with pytest.raises(ValueError, match="postgresql://"):
        resolve_database_url("mysql://u:p@localhost:3306/db")


def test_backend_selection_prefers_explicit_path_over_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@localhost:5432/flowcast")

    env_backend = DatabaseBackend()
    assert env_backend.backend_name == "postgres"

    explicit_sqlite = DatabaseBackend(path=tmp_path / "isolated.sqlite3")
    assert explicit_sqlite.backend_name == "sqlite"
    assert explicit_sqlite.database_url is None


def test_postgres_connect_kwargs_enforce_ssl_for_remote_hosts() -> None:
    remote = _postgres_connect_kwargs("postgresql://u:p@aws-1-ap-south-1.pooler.supabase.com:5432/db")
    local = _postgres_connect_kwargs("postgresql://u:p@localhost:5432/db")
    explicit = _postgres_connect_kwargs("postgresql://u:p@db.example.com:5432/db?sslmode=disable")

    assert remote["sslmode"] == "require"
    assert "sslmode" not in local
    assert "sslmode" not in explicit


def test_schema_sql_parses_into_expected_statements() -> None:
    statements = _sql_statements(SCHEMA_PATH.read_text(encoding="utf-8"))
    assert any("ADD COLUMN IF NOT EXISTS context_json" in stmt for stmt in statements)
    assert any("CREATE TABLE IF NOT EXISTS users" in stmt for stmt in statements)
    assert any("CREATE TABLE IF NOT EXISTS sessions" in stmt for stmt in statements)
    assert any("CREATE TABLE IF NOT EXISTS scenario_logs" in stmt for stmt in statements)
    assert any("CREATE TABLE IF NOT EXISTS alert_preferences" in stmt for stmt in statements)
    assert any("CREATE TABLE IF NOT EXISTS copilot_messages" in stmt for stmt in statements)


def test_postgres_connection_error_never_leaks_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret_dsn = "postgresql://postgres:top-secret-password@db.example.com:5432/postgres"

    def fail_connect(*_args, **_kwargs):
        raise psycopg.OperationalError(f"failed to connect to {secret_dsn}")

    monkeypatch.setattr(psycopg, "connect", fail_connect)
    backend = DatabaseBackend(database_url=secret_dsn)

    with pytest.raises(StorageUnavailableError) as exc_info:
        with backend.session():
            pass

    assert "top-secret-password" not in str(exc_info.value)
    assert exc_info.value.__cause__ is None


def test_scenario_log_store_records_and_reads_recent_runs(tmp_path: Path) -> None:
    backend = DatabaseBackend(path=tmp_path / "scenarios.sqlite3")
    with backend.session() as db:
        db.execute(
            "INSERT INTO users (id, name, email, salt, password_hash, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ("analyst-1", "Analyst", "analyst@example.test", bytes(16), bytes(32), 0),
        )
    disabled_store = ScenarioLogStore(backend)
    disabled_store.record(
        user_id="analyst-1",
        model_version="0.3.0",
        overrides={"rain_1h": 5.0},
        baseline_prediction=1000.0,
        scenario_prediction=980.0,
        difference=-20.0,
    )
    assert disabled_store.recent(user_id="analyst-1") == []

    enabled_store = ScenarioLogStore(backend, enabled=True)
    enabled_store.record(
        user_id="analyst-1",
        model_version="0.3.0",
        overrides={"rain_1h": 12.0, "clouds_all": 90.0},
        baseline_prediction=1200.0,
        scenario_prediction=1150.0,
        difference=-50.0,
    )
    entries = enabled_store.recent(user_id="analyst-1", limit=5)
    assert len(entries) == 1
    assert entries[0]["model_version"] == "0.3.0"
    assert entries[0]["overrides"] == {"rain_1h": 12.0, "clouds_all": 90.0}
    assert entries[0]["difference"] == -50.0


def test_postgres_account_store_translates_placeholders_and_handles_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    queries: list[tuple[str, tuple]] = []

    class FakeCursor:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, sql: str, params: tuple = ()) -> None:
            queries.append((sql, params))

        def fetchone(self):
            return None

    class FakeConn:
        def cursor(self):
            return FakeCursor()

        def commit(self) -> None:
            pass

        def rollback(self) -> None:
            pass

        def close(self) -> None:
            pass

    monkeypatch.setattr(psycopg, "connect", lambda *_a, **_kw: FakeConn())
    store = auth.AccountStore(database_url="postgresql://postgres:pw@localhost:5432/postgres")
    user = store.register(
        auth.RegisterRequest(
            name="Test Analyst", email="analyst@example.test", password="a-very-long-passphrase"
        )
    )
    assert user.email == "analyst@example.test"
    insert_sql, insert_params = queries[-1]
    assert "%s" in insert_sql
    assert "?" not in insert_sql
    assert len(insert_params) == 6
