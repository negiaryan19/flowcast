# FlowCast verification guide

Evidence refreshed 14 December 2026 IST (`codex/final-submission`). Run against local test storage, not an existing database from `.env`.

## Executed commands and results

Complete the README setup and activate its environment. Run from the repository root unless noted. For the PostgreSQL integration command, first start disposable storage:

```bash
docker run --rm -d --name flowcast-test-pg -p 127.0.0.1:15439:5432 \
  -e POSTGRES_USER=flowcast -e POSTGRES_PASSWORD=flowcast \
  -e POSTGRES_DB=flowcast_test postgres:17-alpine
docker exec flowcast-test-pg pg_isready -U flowcast -d flowcast_test
```

Wait until `pg_isready` reports accepting connections. After testing, remove it with `docker rm -f flowcast-test-pg`.


```bash
uv lock --check
ruff check api ml tests dashboard scripts notebooks

FLOWCAST_DISABLE_DOTENV=true DATABASE_URL= FLOWCAST_VERIFY_ARTIFACTS=true \
FLOWCAST_VERIFY_NORTHLINE=true \
python -m pytest --ignore=tests/test_postgres_integration.py -ra

FLOWCAST_DISABLE_DOTENV=true \
FLOWCAST_TEST_DATABASE_URL="postgresql://flowcast:flowcast@127.0.0.1:15439/flowcast_test" \
python -m pytest tests/test_postgres_integration.py -ra

cd frontend
npm audit --audit-level=high
npm run format:check
npm run check
npm run test:config
npm run build
npm run check:bundle
FLOWCAST_CROSS_BROWSER=true FLOWCAST_VERIFY_NORTHLINE=true \
FLOWCAST_TEST_PYTHON="$(command -v python)" npm run test:e2e
```

The complete local backend run comprises **243 verified tests**: when run with `FLOWCAST_VERIFY_ARTIFACTS=true` and `FLOWCAST_VERIFY_NORTHLINE=true`, all **240/240** non-PostgreSQL tests pass (zero skipped/failed), and all **3/3** PostgreSQL integration tests pass against an isolated disposable **Docker `postgres:17-alpine`** container (`127.0.0.1:15439`, removed after testing; also enforced non-skipped in CI). The suite covers the 12-view Streamlit `AppTest`, `0.6.0` UCI CQR + subgroup coverage artifact verification, Northline `analysis_context` / model-version binding and zero-`ConvergenceWarning` checks, Open-Meteo `UTC` weather clock checks, 15-tool Copilot isolation checks, reverse-proxy rate-limiting checks, deterministic bundle packaging, and manifest/lockfile synchronization checks. `uv lock --check` resolved 78 packages cleanly and Ruff passed (`All checks passed!`). Upstream Starlette `anyio.abc.BlockingPortal` `DeprecationWarning` and `shap.plots.colors` `PendingDeprecationWarning` notices remain unmasked upstream warnings.

Playwright passes **81/81** cross-browser workflow runs locally across Chrome, Firefox, and WebKit (`FLOWCAST_CROSS_BROWSER=true FLOWCAST_VERIFY_NORTHLINE=true`, covering all **27** specs including real Northline replay/SHAP/weather scenarios and `submission.spec.ts` CQR metadata and Northline family-switching checks; CI excludes the opt-in local Northline spec via `--grep-invert "real Northline artifacts"`). They run alongside `npm audit --audit-level=high` (**0 vulnerabilities**), Prettier (`format:check`), TypeScript (`tsc -b`), the Vite config test, the production Vite build (`1.60s`), and `check:bundle` (**97.77 KB** gzip initial chunk, **291.14 KB** gzip lazy `TrafficMap` chunk, **155.70 KB** gzip map worker).

Local Docker container smoke checks built `flowcast-api:submission-cqr` (`Dockerfile`) and `flowcast-frontend:submission-cqr` (`frontend/Dockerfile`), and `scripts/production_smoke.py` passed against the running containers (`/health/ready`, all five forecast horizons, CORS, Copilot status, Nginx `/northline` SPA rewrite, and security headers; temporary test containers removed afterward).

## Reproduce training and release bundle when source or pipeline changes

```bash
FLOWCAST_DISABLE_DOTENV=true DATABASE_URL= OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 \
python -m ml.train
python -m scripts.package_release_bundle
```

Training is already complete for this workspace (`0.6.0-h{1..24}`, combined `.joblib` size **37,672,437 bytes** plus `artifacts/submission/flowcast-models-v0.6.0.clean.tar.gz`); do not repeat it merely to launch the demo. A fresh checkout must install requirements, download the UCI source via `python -m ml.download_data`, and train or install a release bundle because data/binaries are ignored.

For the separate Northline assignment, one command prepares the three supplied CSVs, retrains all four horizons and sequence candidates, and regenerates the quality/evaluation evidence:

```bash
FLOWCAST_DISABLE_DOTENV=true DATABASE_URL= OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 \
python scripts/reproduce_northline.py --source /path/to/supplied-folder --epochs 10
```

Bounded validation-only challenger screening for the open unmet Northline targets runs separately via `python -m scripts.evaluate_northline_candidates --output artifacts/submission/northline-validation-study.json` (writes `artifacts/submission/northline-validation-study.json`).

## What the regression tests establish

- `test_data.py`, `test_validation.py`: all five elapsed-hour targets, duplicates, gaps, lags, seasonal baseline, feature availability and purged label boundaries, including validation/calibration separation.
- `test_forecast_context.py`, `test_northline_context.py`: selected prediction/observation/interval identity, `analysis_context` + `analysis_capabilities` consistency across classical and sequence models, sequence fallback attribution (`fallback_used`), unavailable selections, correct-row SHAP and HTTP `409` stale-context rejection.
- `test_copilot.py`: provider attempts to answer without tools, malformed arguments, wrong timestamps/horizons, failed/missing backend evidence, server-rendered factual answers, nested alert context, saved-scenario ownership, missing-key fallback, and sanitized `_classify_gemini_http_error` error classification. Provider HTTP transport is mocked in unit tests.
- `test_supporting_features.py`, `test_weather_clock.py`: anomaly observation alignment, alerts by selected context, weather-only changes and saved context, pre-body origin rejection across all protected routes, as-of observed errors, insufficient monitoring samples, and Open-Meteo `UTC`/midnight/DST clock filtering (`>= request instant`).
- `test_intervals.py`, `test_shap_explain.py`, `test_anomaly.py`: calibration ranks/counts/coverage, fail-closed `active_interval_calibration`, separate CQR vs residual subgroup interval coverage audit, SHAP additivity including output floor, and scoring independent of future scoring-batch statistics.
- `test_db.py`, `test_auth.py`, `test_postgres_integration.py`, `test_readiness.py`: SQLite and live Docker PostgreSQL 17 migrations, `DatabaseBackend.probe()`, account isolation, multi-process atomic rate limiting, fail-closed `FLOWCAST_ENV=production` readiness, hashed credentials/cookies, pre-body `Origin` checks and existing endpoint contracts.
- `test_submission_artifacts.py`, `test_install_model_bundle.py`, `test_operational_scripts.py`, `test_deployment_manifest.py`: five `0.6.0` CQR artifacts checked against actual cleaned data, split counts, selected champion, retained replay rows, prediction/SHAP agreement, CQR/residual interval metadata and subgroup coverage, deterministic tarball installation, frontend/API/model parity smoke assertions, and Python/TS version synchronization.

## Browser suite

`npm run test:e2e` starts isolated servers on **127.0.0.1:8765** (API) and **127.0.0.1:4175** (production Vite preview). It builds the frontend, uses a unique temporary SQLite file, disables dotenv/Gemini, and refuses to reuse an existing server. User development servers on 8000/8010/5173 are untouched. `FLOWCAST_TEST_PYTHON` may override the interpreter; system Chrome is used on this Mac (`channel: "chrome"`), alongside Playwright Firefox and WebKit when `FLOWCAST_CROSS_BROWSER=true`.

## Local demo and external boundaries

See [the mentor demo guide](MENTOR_DEMO_GUIDE.md) for configurable-port startup commands (`FLOWCAST_API_PORT=8010` + `/health/ready` verification). The dashboard remains usable without Gemini. On 14 December 2026, the hosted `main` deployment (`https://flowcast-traffic-operations.vercel.app` and `https://flowcast-api-5afd.onrender.com`, commit `21deb2fc`, `models-v0.5.0`) passed `scripts/production_smoke.py` and returned `HTTP 200` on a grounded `POST /api/v1/copilot/chat` query (`0.5.0-h1`, `tools_used: ['get_traffic_forecast']`). Rollout of `codex/final-submission` and `models-v0.6.0` awaits source approval and deployment; the model prerelease is published.
