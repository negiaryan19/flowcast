# FlowCast verification guide

Evidence completed 6 December 2026 IST. Run against local test storage, not an existing database from `.env`.

## Executed commands and results

Run from the repository root unless noted:

```bash
FLOWCAST_DISABLE_DOTENV=true DATABASE_URL= FLOWCAST_VERIFY_ARTIFACTS=true \
/Users/aryannegi/.venvs/flowcast/bin/python -m pytest tests -ra

/Users/aryannegi/.venvs/flowcast/bin/ruff check api ml tests dashboard scripts

cd frontend
npm audit --audit-level=high
npm run format:check
npm run check
npm run test:config
npm run build
npm run test:e2e
```

The complete local backend run on 6 December 2026 collected **187 tests** and passed **184**, with only the **3** disposable-PostgreSQL integration tests skipped because no local PostgreSQL URL was supplied. This includes **28** Northline unit/API/artifact checks, one 12-view Streamlit `AppTest`, and **5** UCI real-artifact checks. The remaining upstream Starlette `anyio.abc.BlockingPortal` `DeprecationWarning` is neither hidden nor fatal.

Playwright passes **22** browser workflows: **19** core UCI/readiness checks and **3** Northline checks (including a real-artifact replay/SHAP/scenario run). These run alongside the Vite configuration test, Ruff, Prettier, TypeScript and the production Vite build. The lazy MapLibre spatial chunk is about **1.07 MB minified / 298 KB gzip** and still triggers Vite's advisory; it does not block initial non-map views.

`npm audit --audit-level=high` reported **0 vulnerabilities**. Five warm local
FastAPI `TestClient` samples measured median response times of **10.1 ms** for
Northline summary, **17.5 ms** for a real h30 forecast, **26.3 ms** for road
comparison, and **28.6 ms** for weather analysis. These are local process
measurements, not network or production service-level guarantees.

The Dockerfile and `.dockerignore` were reviewed for the self-trained UCI image,
non-root user, health check and secret/data exclusions. `docker build` could not
run on 6 December because Docker Desktop was stopped, so clean container runtime
verification remains a manual follow-up.

## Reproduce training when source or pipeline changes

```bash
FLOWCAST_DISABLE_DOTENV=true DATABASE_URL= OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 \
/Users/aryannegi/.venvs/flowcast/bin/python -m ml.train
```

Training is already complete for this workspace; do not repeat it merely to launch the demo. A fresh checkout must install requirements, download the UCI source via `python -m ml.download_data`, and train because data/binaries are ignored. Other machines can use an activated Python environment and replace the absolute interpreter path.

For the separate Northline assignment, one command prepares the three supplied
CSVs, retrains all four horizons and sequence candidates, and regenerates the
quality/evaluation evidence:

```bash
FLOWCAST_DISABLE_DOTENV=true DATABASE_URL= OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 \
python scripts/reproduce_northline.py --source /path/to/supplied-folder --epochs 10
```

This is a full rebuild and can take hours. Inputs are read-only; generated
datasets and model artifacts stay under ignored `data/processed/northline/` and
`artifacts/northline/`. Run it when the source or pipeline changes, not for a
normal mentor demo.

## What the regression tests establish

- `test_data.py`, `test_validation.py`: all five elapsed-hour targets, duplicates, gaps, lags, seasonal baseline, feature availability and purged label boundaries, including validation/calibration separation.
- `test_forecast_context.py`: selected prediction/observation/interval identity, unavailable selections, correct-row SHAP and unsupported models.
- `test_copilot.py`: provider attempts to answer without tools, malformed arguments, wrong timestamps/horizons, failed/missing backend evidence, server-rendered factual answers, nested alert context, saved-scenario ownership, missing-key fallback. Provider HTTP transport is mocked.
- `test_supporting_features.py`: anomaly observation alignment, alerts by selected context, weather-only changes and saved context, pre-body origin rejection across all protected routes, as-of observed errors and insufficient monitoring samples.
- `test_intervals.py`, `test_shap_explain.py`, `test_anomaly.py`: calibration ranks/counts/coverage, subgroup interval coverage audit across volumes/hours, SHAP additivity including output floor, and scoring independent of future scoring-batch statistics.
- `test_db.py`, `test_auth.py`, `test_postgres_integration.py`, `test_readiness.py`: SQLite and live Docker PostgreSQL 17 migrations, `DatabaseBackend.probe()`, account isolation, multi-process atomic rate limiting, fail-closed `FLOWCAST_ENV=production` readiness, hashed credentials/cookies, pre-body `Origin` checks and existing endpoint contracts.
- `test_submission_artifacts.py`: five real artifacts checked against actual cleaned data, split counts, selected champion, retained replay rows, prediction/SHAP agreement and interval metadata.

## Browser suite

`npm run test:e2e` starts isolated servers on **127.0.0.1:8765** (API) and **127.0.0.1:4175** (production Vite preview). It builds the frontend, uses a unique temporary SQLite file, disables dotenv/Gemini, and refuses to reuse an existing server. User development servers on 8000/5173 are untouched. `FLOWCAST_TEST_PYTHON` may override the interpreter; system Chrome is used on this Mac, otherwise Playwright Chromium.

The browser suite covers forecast context identity, race/stale-response guards, unsupported SHAP fallback, Copilot tool grounding with mocked provider transport, scenario CRUD, alerts, mobile responsiveness (`390x844`), Northline analytics/exports and workspace interactions across views.

These tests are functional checks, not pixel comparison, accessibility certification, browser-matrix testing or network-tile availability guarantees.

## Local demo and external boundaries

See [the mentor demo guide](MENTOR_DEMO_GUIDE.md) for startup commands. The dashboard remains usable without Gemini. No actual Gemini completion, paid service, production database migration, cloud deployment, push, merge or production setting change was performed. Network/provider behavior beyond the mocked contract remains unverified.
