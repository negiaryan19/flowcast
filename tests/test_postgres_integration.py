"""Opt-in integration tests using a disposable LOCAL PostgreSQL test database."""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit
from uuid import uuid4

import psycopg
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from psycopg import sql

from api import auth, main
from api.db import AlertPreferenceStore, CopilotChatStore, DatabaseBackend, ScenarioLogStore
from api.rate_limit import AttemptLimiter

pytestmark = pytest.mark.skipif(
    not os.getenv("FLOWCAST_TEST_DATABASE_URL"),
    reason="Set FLOWCAST_TEST_DATABASE_URL to a disposable local PostgreSQL test database.",
)


@pytest.fixture
def postgres(monkeypatch):
    raw = os.environ["FLOWCAST_TEST_DATABASE_URL"]
    parsed = urlsplit(raw)
    if parsed.hostname not in {"localhost", "127.0.0.1", "::1"} or "test" not in parsed.path:
        pytest.fail("Integration tests require a local database with 'test' in its name.")
    schema = "flowcast_test_" + uuid4().hex
    with psycopg.connect(raw, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    params = dict(parse_qsl(parsed.query))
    params["options"] = f"-c search_path={schema}"
    url = urlunsplit(parsed._replace(query=urlencode(params, quote_via=quote)))
    monkeypatch.setenv("FLOWCAST_AUTO_MIGRATE", "false")
    backend = DatabaseBackend(database_url=url)
    try:
        yield backend
    finally:
        # Only the unique schema created by this test is removed.
        with psycopg.connect(raw, autocommit=True) as conn:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def test_postgres_migrates_legacy_data_idempotently_across_workers(postgres):
    with postgres.session() as db:
        db.execute("CREATE TABLE scenario_logs (id BIGSERIAL PRIMARY KEY, model_version TEXT, "
                   "overrides_json JSONB, baseline_prediction DOUBLE PRECISION, "
                   "scenario_prediction DOUBLE PRECISION, difference DOUBLE PRECISION, "
                   "created_at TIMESTAMPTZ DEFAULT NOW())")
        db.execute("INSERT INTO scenario_logs (model_version, overrides_json, baseline_prediction, "
                   "scenario_prediction, difference) VALUES ('legacy', '{}', 100, 110, 10)")
    before = postgres.probe()
    assert before["connected"] and not before["schema_ready"]
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(
            lambda _: DatabaseBackend(database_url=postgres.database_url).migrate(), range(4)
        ))
    assert postgres.probe()["schema_ready"]
    with postgres.session() as db:
        row = db.fetchone("SELECT * FROM scenario_logs")
    assert row["context_json"] == {}
    assert row["baseline_prediction"] == 100


def test_postgres_rate_limits_are_atomic_across_connections(postgres):
    postgres.migrate()

    def attempt(_):
        limiter = AttemptLimiter(
            limit=5, backend=DatabaseBackend(database_url=postgres.database_url),
        )
        try:
            limiter.check("same-client")
            return 200
        except HTTPException as exc:
            return exc.status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses = list(pool.map(attempt, range(24)))
    assert statuses.count(200) == 5
    assert statuses.count(429) == 19


def test_postgres_authentication_and_all_user_data_are_isolated(postgres, monkeypatch):
    postgres.migrate()
    accounts = auth.AccountStore(database_url=postgres.database_url)
    logs = ScenarioLogStore(postgres, enabled=True)
    chats = CopilotChatStore(postgres)
    prefs = AlertPreferenceStore(postgres)
    monkeypatch.setattr(auth, "auth_store", accounts)
    monkeypatch.setattr(main, "auth_store", accounts)
    monkeypatch.setattr(auth, "attempt_limiter", AttemptLimiter(backend=postgres))
    monkeypatch.setattr(main, "scenario_logs", logs)
    monkeypatch.setattr(main, "copilot_chats", chats)
    monkeypatch.setattr(main, "alert_prefs", prefs)
    a, b = TestClient(main.app), TestClient(main.app)
    users = []
    for client, name in ((a, "Owner One"), (b, "Owner Two")):
        response = client.post("/api/v1/auth/register", json={
            "name": name, "email": name.replace(" ", "").lower() + "@example.test",
            "password": "local-test-passphrase-only",
        })
        assert response.status_code == 201
        users.append(response.json()["user"])
    assert a.get("/api/v1/auth/me").json()["user"] == users[0]
    assert b.get("/api/v1/auth/me").json()["user"] == users[1]
    logs.record(user_id=users[0]["id"], model_version="test", overrides={"rain_1h": 10},
                baseline_prediction=1000, scenario_prediction=990, difference=-10,
                context={"horizon_hours": 3, "target_time": "2018-09-30T23:00:00"})
    owned = a.get("/api/v1/scenarios/recent").json()
    assert owned[0]["context"]["horizon_hours"] == 3
    assert b.get("/api/v1/scenarios/recent").json() == []
    record_id = owned[0]["id"]
    assert b.patch(f"/api/v1/scenarios/{record_id}", json={"name": "stolen"}).status_code == 404
    assert b.delete(f"/api/v1/scenarios/{record_id}").status_code == 404
    chats.append(user_id=users[0]["id"], role="assistant", content="Owner-only evidence")
    assert a.get("/api/v1/copilot/history").json()[0]["content"] == "Owner-only evidence"
    assert b.get("/api/v1/copilot/history").json() == []
    assert b.delete("/api/v1/copilot/history").status_code == 200
    assert len(a.get("/api/v1/copilot/history").json()) == 1
    assert a.put("/api/v1/intelligence/alerts/preferences", json={
        "volume_threshold": 1234, "uncertainty_width_threshold": 333,
    }).status_code == 200
    assert b.get("/api/v1/intelligence/alerts/preferences").json()["volume_threshold"] != 1234
    cookie = a.cookies[auth.COOKIE_NAME]
    assert a.post("/api/v1/auth/logout").status_code == 200
    assert accounts.current_user(cookie) is None
