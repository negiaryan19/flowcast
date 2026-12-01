# FlowCast Verification & Testing Guide

## Backend Test Suite (`pytest`)

Run Python linting and the full backend test suite using the repository environment (or the local `.venvs/flowcast` interpreter outside iCloud-synced folders):

```bash
ruff check api ml tests utils
pytest
```

### Coverage Across Modules

- `tests/test_data.py` & `tests/test_validation.py`: Issue-time feature preparation, strict chronological train/validation/test non-overlap, weekly baseline bounds, missing traffic handling, and anti-future-leakage invariants.
- `tests/test_benchmark.py` & `tests/test_train.py`: Deterministic regression families, traffic-unit evaluation metrics, and isolated multi-horizon artifact paths (`+1h`, `+3h`, `+6h`, `+12h`, `+24h`).
- `tests/test_intervals.py`: Split-conformal `80%`, `90%`, and `95%` prediction intervals, non-negativity, and empirical coverage checks.
- `tests/test_explain.py` & `tests/test_shap_explain.py`: Single-feature sensitivity explanations and `shap.TreeExplainer` additivity (`base_value + sum(shap_values) ≈ predicted_volume`) plus human-readable summaries.
- `tests/test_anomaly.py`, `tests/test_analysis.py`, & `tests/test_patterns.py`: Isolation Forest + Z-score anomaly flags, segment residual evaluation, data quality auditing, and weekday/hour heatmap statistics.
- `tests/test_diagnostics.py`: Multi-horizon (`1, 3, 6, 12, 24`) chronological leakage tests, residual summary distributions, worst-case extraction, and historical PSI/Z-shift drift reporting.
- `tests/test_scenarios.py`: Bounded weather input validation, out-of-distribution warnings, and pure weather counterfactual deltas.
- `tests/test_auth.py` & `tests/test_db.py`: `scrypt` password hashing, SHA-256 session tokens, `HttpOnly` cookie flags, auth throttling, CSRF origin checks, SQLite/Postgres placeholder translation, and DSN credential redaction.
- `tests/test_api.py` & `tests/test_copilot.py`: Full FastAPI endpoint contracts, per-user scenario CRUD ownership, alert threshold preferences & acknowledgments, system monitoring telemetry, and Gemini REST tool-calling roundtrips.

## Frontend Verification

```bash
cd frontend
npm audit --audit-level=high
npm run format:check
npm run check
npm run build
```

## End-to-End Browser Verification (`Playwright`)

Ensure no unrelated servers occupy ports `8000` or `5173`, then run:

```bash
cd frontend
npm run test:e2e
```

`playwright.config.ts` starts an isolated FastAPI backend against a temporary SQLite database (`/tmp/flowcast-e2e-auth.sqlite3`, `FLOWCAST_DISABLE_DOTENV=true`) and the Vite dev server, and verifies:

- Demo workspace navigation and multi-horizon switching (`+1h`, `+6h`, `+24h`).
- Prediction interval selector (`80%`, `90%`, `95%`), SHAP vs sensitivity explanation toggle, and advisory alert threshold evaluation.
- Traffic intelligence heatmap, weekday/weekend filtering, and anomaly detection list.
- Model lab benchmark table, residual error diagnostics, global feature importance, and out-of-distribution weather counterfactual warnings.
- System Health historical replay monitoring and honest disabled-key Copilot status UI.
- Authenticated user registration, saved weather scenario create/rename/delete lifecycle, alert acknowledgment persistence, and mobile (`390×844`) responsive overflow checks.
