"""Tests must never write to a developer's local accounts or configured remote database."""

import os

import pytest

os.environ["FLOWCAST_DISABLE_DOTENV"] = "true"
os.environ["DATABASE_URL"] = ""


@pytest.fixture(autouse=True)
def isolated_account_storage(monkeypatch, tmp_path):
    from api import auth, main
    from api.db import AlertPreferenceStore, CopilotChatStore, ScenarioLogStore
    from api.rate_limit import AttemptLimiter

    monkeypatch.setenv("FLOWCAST_AUTO_MIGRATE", "true")
    account = auth.AccountStore(tmp_path / "test-accounts.sqlite3")
    monkeypatch.setattr(auth, "auth_store", account)
    monkeypatch.setattr(main, "auth_store", account)
    monkeypatch.setattr(auth, "attempt_limiter", AttemptLimiter(backend=account.backend))
    monkeypatch.setattr(main, "copilot_limiter", AttemptLimiter(
        limit=12, window=60, backend=account.backend, scope="copilot",
    ))
    monkeypatch.setattr(main, "scenario_logs", ScenarioLogStore(account.backend))
    monkeypatch.setattr(main, "alert_prefs", AlertPreferenceStore(account.backend))
    monkeypatch.setattr(main, "copilot_chats", CopilotChatStore(account.backend))
