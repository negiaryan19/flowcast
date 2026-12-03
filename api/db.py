"""Environment loading, database backend adapter, and user-scoped persistence."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "db" / "schema.sql"
DEFAULT_SQLITE_PATH = ROOT / "artifacts" / "accounts.sqlite3"
POSTGRES_SCHEMES = ("postgresql://", "postgres://")

SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    salt BLOB NOT NULL,
    password_hash BLOB NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS session_expiry ON sessions(expires_at);
CREATE TABLE IF NOT EXISTS scenario_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL DEFAULT '',
    model_version TEXT NOT NULL,
    overrides_json TEXT NOT NULL,
    context_json TEXT NOT NULL DEFAULT '{}',
    baseline_prediction REAL NOT NULL,
    scenario_prediction REAL NOT NULL,
    difference REAL NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS alert_preferences (
    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    volume_threshold REAL NOT NULL DEFAULT 5000,
    uncertainty_width_threshold REAL NOT NULL DEFAULT 1000,
    dismissed_ids_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS copilot_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    tools_used_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS copilot_messages_user_idx
    ON copilot_messages(user_id, id DESC);
CREATE TABLE IF NOT EXISTS rate_limits (
    bucket_key TEXT PRIMARY KEY,
    attempts INTEGER NOT NULL,
    reset_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS rate_limits_expiry ON rate_limits(reset_at);
"""

REQUIRED_COLUMNS = {
    "users": {"id", "name", "email", "salt", "password_hash", "created_at"},
    "sessions": {"token_hash", "user_id", "expires_at"},
    "scenario_logs": {
        "id", "user_id", "name", "model_version", "overrides_json", "context_json",
        "baseline_prediction", "scenario_prediction", "difference", "created_at",
    },
    "alert_preferences": {
        "user_id", "volume_threshold", "uncertainty_width_threshold", "dismissed_ids_json",
    },
    "copilot_messages": {"id", "user_id", "role", "content", "tools_used_json", "created_at"},
    "rate_limits": {"bucket_key", "attempts", "reset_at"},
}


class StorageUnavailableError(Exception):
    """Raised when database storage fails without exposing connection strings."""


class DuplicateKeyError(Exception):
    """Raised when inserting a record violates a unique constraint."""


def load_local_env() -> None:
    """Load local .env at runtime while keeping pytest runs isolated."""
    if os.getenv("PYTEST_CURRENT_TEST"):
        return
    if os.getenv("FLOWCAST_DISABLE_DOTENV", "").lower() == "true":
        return
    env_file = ROOT / ".env"
    if env_file.is_file():
        load_dotenv(env_file, override=False)


def resolve_database_url(database_url: str | None = None) -> str | None:
    """Return a validated Postgres connection string when set, else None."""
    raw = (database_url if database_url is not None else os.getenv("DATABASE_URL", "")).strip()
    if not raw:
        return None
    if not raw.startswith(POSTGRES_SCHEMES):
        raise ValueError("DATABASE_URL must start with postgresql:// or postgres://")
    return raw


def _postgres_connect_kwargs(database_url: str) -> dict[str, Any]:
    parsed = urlsplit(database_url)
    kwargs: dict[str, Any] = {"connect_timeout": 10, "row_factory": dict_row}
    if "sslmode=" not in parsed.query and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        kwargs["sslmode"] = "require"
    return kwargs


def _sql_statements(script: str) -> list[str]:
    lines = [line for line in script.splitlines() if not line.lstrip().startswith("--")]
    return [stmt.strip() for stmt in "\n".join(lines).split(";") if stmt.strip()]


def _decode_json(raw: Any, default: Any) -> Any:
    if raw is None:
        return default
    if isinstance(raw, str):
        return json.loads(raw)
    return raw


class DatabaseSession:
    """Uniform parameterized query wrapper for SQLite and PostgreSQL."""

    def __init__(self, connection: Any, *, is_postgres: bool) -> None:
        self._conn = connection
        self._is_postgres = is_postgres

    def _prepare(self, query: str) -> str:
        return query.replace("?", "%s") if self._is_postgres else query

    def execute(self, query: str, params: tuple[Any, ...] = ()) -> int:
        prepared = self._prepare(query)
        if self._is_postgres:
            with self._conn.cursor() as cur:
                cur.execute(prepared, params)
                return int(getattr(cur, "rowcount", 0) or 0)
        cursor = self._conn.execute(prepared, params)
        return int(cursor.rowcount or 0)

    def fetchone(self, query: str, params: tuple[Any, ...] = ()) -> Mapping[str, Any] | None:
        prepared = self._prepare(query)
        if self._is_postgres:
            with self._conn.cursor() as cur:
                cur.execute(prepared, params)
                return cur.fetchone()
        return self._conn.execute(prepared, params).fetchone()

    def fetchall(self, query: str, params: tuple[Any, ...] = ()) -> list[Mapping[str, Any]]:
        prepared = self._prepare(query)
        if self._is_postgres:
            with self._conn.cursor() as cur:
                cur.execute(prepared, params)
                return list(cur.fetchall())
        return list(self._conn.execute(prepared, params).fetchall())


class DatabaseBackend:
    """Manages SQLite or Supabase Postgres connections and idempotent schema setup."""

    def __init__(self, path: Path | None = None, database_url: str | None = None) -> None:
        if database_url is not None:
            self.database_url = resolve_database_url(database_url)
            self.path = path or DEFAULT_SQLITE_PATH
        elif path is not None:
            self.database_url = None
            self.path = path
        else:
            self.database_url = resolve_database_url()
            configured = os.getenv("FLOWCAST_AUTH_DB")
            self.path = Path(configured) if configured else DEFAULT_SQLITE_PATH

        self.backend_name = "postgres" if self.database_url else "sqlite"
        # Remote schemas are changed only by an explicit migration command/opt-in.
        self.auto_migrate = os.getenv(
            "FLOWCAST_AUTO_MIGRATE", "false" if self.database_url else "true"
        ).lower() == "true"
        self._schema_ready = False
        self._schema_lock = threading.Lock()

    def _ensure_postgres_schema(self, conn: psycopg.Connection[Any]) -> None:
        if self._schema_ready:
            return
        with self._schema_lock:
            if self._schema_ready:
                return
            # Transaction-scoped lock serializes concurrent worker migrations.
            with conn.cursor() as cur:
                cur.execute("SELECT pg_advisory_xact_lock(761982305)")
            for statement in _sql_statements(SCHEMA_PATH.read_text(encoding="utf-8")):
                with conn.cursor() as cur:
                    cur.execute(statement)
            conn.commit()
            self._schema_ready = True

    def _ensure_sqlite_schema(self, conn: sqlite3.Connection) -> None:
        if self._schema_ready:
            return
        # executescript commits implicitly: put the lock inside the script so
        # schema introspection and legacy ALTERs share one cross-process lock.
        conn.executescript("BEGIN IMMEDIATE;\n" + SQLITE_SCHEMA)
        cols = {row[1] for row in conn.execute("PRAGMA table_info(scenario_logs)").fetchall()}
        if "user_id" not in cols:
            conn.execute(
                "ALTER TABLE scenario_logs "
                "ADD COLUMN user_id TEXT REFERENCES users(id) ON DELETE CASCADE"
            )
        if "name" not in cols:
            conn.execute("ALTER TABLE scenario_logs ADD COLUMN name TEXT NOT NULL DEFAULT ''")
        if "context_json" not in cols:
            conn.execute(
                "ALTER TABLE scenario_logs ADD COLUMN context_json TEXT NOT NULL DEFAULT '{}'"
            )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS scenario_logs_user_created_at_idx "
            "ON scenario_logs(user_id, created_at DESC)"
        )
        conn.commit()
        self._schema_ready = True

    def migrate(self) -> None:
        """Explicit, idempotent migration for an owner-selected database."""
        with self.session(migrate=True):
            pass

    def probe(self) -> dict[str, Any]:
        """Read-only connectivity and schema probe; never creates tables/files."""
        result = {"backend": self.backend_name, "connected": False, "schema_ready": False}
        conn: Any = None
        try:
            if self.database_url:
                kwargs = _postgres_connect_kwargs(self.database_url)
                kwargs.update(connect_timeout=3)
                conn = psycopg.connect(self.database_url, **kwargs)
                db = DatabaseSession(conn, is_postgres=True)
                db.execute("SET TRANSACTION READ ONLY")
                db.fetchone("SELECT 1 AS reachable")
                rows = db.fetchall(
                    "SELECT table_name, column_name FROM information_schema.columns "
                    "WHERE table_schema = current_schema()"
                )
                columns: dict[str, set[str]] = {}
                for row in rows:
                    columns.setdefault(row["table_name"], set()).add(row["column_name"])
            else:
                conn = sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)
                conn.execute("PRAGMA busy_timeout = 3000")
                conn.execute("SELECT 1")
                columns = {
                    table: {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
                    for table in REQUIRED_COLUMNS
                }
            result["connected"] = True
            missing = [
                f"{table}.{column}" for table, expected in REQUIRED_COLUMNS.items()
                for column in sorted(expected - columns.get(table, set()))
            ]
            result.update(schema_ready=not missing, missing_columns=missing)
        except (psycopg.Error, sqlite3.Error, OSError):
            result["detail"] = "Database connectivity could not be verified."
        finally:
            if conn is not None:
                conn.close()
        return result

    @contextmanager
    def session(self, *, migrate: bool = False) -> Iterator[DatabaseSession]:
        if self.database_url is not None:
            try:
                conn = psycopg.connect(
                    self.database_url, **_postgres_connect_kwargs(self.database_url)
                )
            except psycopg.Error:
                raise StorageUnavailableError("Database connection failed.") from None
            try:
                if migrate or self.auto_migrate:
                    self._ensure_postgres_schema(conn)
                yield DatabaseSession(conn, is_postgres=True)
                conn.commit()
            except psycopg.errors.UniqueViolation:
                conn.rollback()
                raise DuplicateKeyError("Duplicate record.") from None
            except psycopg.Error:
                conn.rollback()
                raise StorageUnavailableError("Database operation failed.") from None
            finally:
                conn.close()
            return

        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            conn_sqlite = sqlite3.connect(self.path, timeout=10)
        except (sqlite3.Error, OSError):
            raise StorageUnavailableError("Local database connection failed.") from None
        conn_sqlite.row_factory = sqlite3.Row
        try:
            conn_sqlite.execute("PRAGMA foreign_keys = ON")
            if migrate or self.auto_migrate:
                self._ensure_sqlite_schema(conn_sqlite)
            yield DatabaseSession(conn_sqlite, is_postgres=False)
            conn_sqlite.commit()
        except sqlite3.IntegrityError as exc:
            conn_sqlite.rollback()
            if "unique" in str(exc).lower():
                raise DuplicateKeyError("Duplicate record.") from None
            raise StorageUnavailableError("Local database integrity error.") from None
        except sqlite3.Error:
            conn_sqlite.rollback()
            raise StorageUnavailableError("Local database operation failed.") from None
        finally:
            conn_sqlite.close()


class ScenarioLogStore:
    """Stores user-scoped counterfactual weather scenarios when enabled."""

    def __init__(
        self, backend: DatabaseBackend | None = None, *, enabled: bool | None = None
    ) -> None:
        self.backend = backend or DatabaseBackend()
        if enabled is not None:
            self.enabled = enabled
        else:
            self.enabled = (
                self.backend.backend_name == "postgres"
                or os.getenv("FLOWCAST_LOG_SCENARIOS", "").lower() == "true"
            )

    def record(
        self,
        *,
        user_id: str,
        model_version: str,
        overrides: dict[str, float],
        baseline_prediction: float,
        scenario_prediction: float,
        difference: float,
        name: str = "",
        context: dict[str, Any] | None = None,
    ) -> bool:
        if not self.enabled:
            return False
        with self.backend.session() as db:
            db.execute(
                "INSERT INTO scenario_logs "
                "(user_id, name, model_version, overrides_json, baseline_prediction, "
                "scenario_prediction, difference, context_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    user_id,
                    name.strip()[:80],
                    model_version,
                    json.dumps(overrides, sort_keys=True),
                    baseline_prediction,
                    scenario_prediction,
                    difference,
                    json.dumps(context or {}, sort_keys=True),
                ),
            )
        return True

    def recent(self, *, user_id: str, limit: int = 10) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        with self.backend.session() as db:
            rows = db.fetchall(
                "SELECT id, name, model_version, overrides_json, baseline_prediction, "
                "scenario_prediction, difference, created_at, context_json "
                "FROM scenario_logs WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                (user_id, limit),
            )
        results: list[dict[str, Any]] = []
        for row in rows:
            overrides = dict(_decode_json(row["overrides_json"], {}))
            results.append(
                {
                    "id": int(row["id"]),
                    "name": str(row["name"] or ""),
                    "model_version": row["model_version"],
                    "overrides": overrides,
                    "baseline_prediction": float(row["baseline_prediction"]),
                    "scenario_prediction": float(row["scenario_prediction"]),
                    "difference": float(row["difference"]),
                    "created_at": str(row["created_at"]),
                    "context": dict(_decode_json(row["context_json"], {})),
                }
            )
        return results

    def rename(self, *, user_id: str, scenario_id: int, name: str) -> bool:
        if not self.enabled:
            return False
        with self.backend.session() as db:
            updated = db.execute(
                "UPDATE scenario_logs SET name = ? WHERE id = ? AND user_id = ?",
                (name.strip()[:80], scenario_id, user_id),
            )
        return updated > 0

    def delete(self, *, user_id: str, scenario_id: int) -> bool:
        if not self.enabled:
            return False
        with self.backend.session() as db:
            deleted = db.execute(
                "DELETE FROM scenario_logs WHERE id = ? AND user_id = ?",
                (scenario_id, user_id),
            )
        return deleted > 0


class AlertPreferenceStore:
    """Persists user alert threshold settings and acknowledged alert IDs."""

    def __init__(self, backend: DatabaseBackend | None = None) -> None:
        self.backend = backend or DatabaseBackend()

    def get(self, user_id: str) -> dict[str, Any]:
        with self.backend.session() as db:
            row = db.fetchone(
                "SELECT volume_threshold, uncertainty_width_threshold, dismissed_ids_json "
                "FROM alert_preferences WHERE user_id = ?",
                (user_id,),
            )
        if not row:
            return {
                "volume_threshold": 5000.0,
                "uncertainty_width_threshold": 1000.0,
                "dismissed_ids": [],
            }
        return {
            "volume_threshold": float(row["volume_threshold"]),
            "uncertainty_width_threshold": float(row["uncertainty_width_threshold"]),
            "dismissed_ids": list(_decode_json(row["dismissed_ids_json"], [])),
        }

    def save(
        self,
        user_id: str,
        *,
        volume_threshold: float,
        uncertainty_width_threshold: float,
        dismissed_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        current = self.get(user_id)
        dismissed = (
            list(dict.fromkeys(dismissed_ids))[:100]
            if dismissed_ids is not None
            else current["dismissed_ids"]
        )
        with self.backend.session() as db:
            db.execute(
                "INSERT INTO alert_preferences "
                "(user_id, volume_threshold, uncertainty_width_threshold, dismissed_ids_json) "
                "VALUES (?, ?, ?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET "
                "volume_threshold = excluded.volume_threshold, "
                "uncertainty_width_threshold = excluded.uncertainty_width_threshold, "
                "dismissed_ids_json = excluded.dismissed_ids_json, "
                "updated_at = CURRENT_TIMESTAMP",
                (
                    user_id,
                    volume_threshold,
                    uncertainty_width_threshold,
                    json.dumps(dismissed),
                ),
            )
        return {
            "volume_threshold": float(volume_threshold),
            "uncertainty_width_threshold": float(uncertainty_width_threshold),
            "dismissed_ids": dismissed,
        }


class CopilotChatStore:
    """Stores user-scoped Copilot conversation messages."""

    def __init__(self, backend: DatabaseBackend | None = None) -> None:
        self.backend = backend or DatabaseBackend()

    def append(
        self, *, user_id: str, role: str, content: str, tools_used: list[str] | None = None
    ) -> None:
        with self.backend.session() as db:
            db.execute(
                "INSERT INTO copilot_messages (user_id, role, content, tools_used_json) "
                "VALUES (?, ?, ?, ?)",
                (user_id, role, content, json.dumps(tools_used or [])),
            )

    def list_recent(self, *, user_id: str, limit: int = 30) -> list[dict[str, Any]]:
        with self.backend.session() as db:
            rows = db.fetchall(
                "SELECT id, role, content, tools_used_json, created_at "
                "FROM copilot_messages WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                (user_id, limit),
            )
        messages = [
            {
                "id": int(row["id"]),
                "role": str(row["role"]),
                "content": str(row["content"]),
                "tools_used": list(_decode_json(row["tools_used_json"], [])),
                "created_at": str(row["created_at"]),
            }
            for row in reversed(rows)
        ]
        return messages

    def clear(self, *, user_id: str) -> None:
        with self.backend.session() as db:
            db.execute("DELETE FROM copilot_messages WHERE user_id = ?", (user_id,))
