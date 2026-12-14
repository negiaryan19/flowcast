# FlowCast internship mentor review

Final submission stabilization and verification were completed on 14 December 2026 (Asia/Kolkata) on branch `codex/final-submission` (branched from `origin/main` `21deb2f`). The application version is synchronized at `0.4.0`; the newly staged deterministic UCI CQR release artifacts are **0.6.0-h1 / h3 / h6 / h12 / h24** (`artifacts/submission/flowcast-models-v0.6.0.clean.tar.gz`, SHA-256 `70e3f4d560877c185091566ab020df849b5ee21dd2cb0fc30e2675c907031027`); and the separate local Northline artifacts remain **northline-1-h30 / h60 / h90 / h120** (`-seq` for deep sequence volume). Live Vercel ([flowcast-traffic-operations.vercel.app](https://flowcast-traffic-operations.vercel.app)) and Render ([flowcast-api-5afd.onrender.com](https://flowcast-api-5afd.onrender.com)) currently serve `origin/main` (`21deb2fc`, `0.4.0`, PostgreSQL ready, live grounded Gemini Copilot returning `HTTP 200`, and prior residual-only `0.5.0-h{1..24}` bundle) awaiting PR approval, `models-v0.6.0` GitHub Release publication, and redeploy.

## Submission scope

FlowCast forecasts **hourly traffic volume, in vehicles/hour**, at the historical I-94 westbound ATR 301 corridor near Minneapolis–St Paul. It uses the UCI Metro Interstate Traffic Volume dataset from **2 October 2012 to 30 September 2018**. The UI is a historical replay, and animated 3D vehicles are simulated representations of volume. Road colors and vehicle positions are not live measured congestion or GPS traces.

The existing FastAPI, React, MapLibre, account storage and model-artifact architecture are retained. A separate supplied Northline assignment dataset adds 25 road segments, 30/60/90/120-minute forecasts, recorded congestion labels, supplied derived travel time and rare-event accident-risk labels. This extension is evaluated separately from UCI and is not evidence of live or citywide performance. Its volume accuracy (`9.56%–10.52%` MAPE <= `12%`) and all-horizon sequence superiority (`20/20` deep sequence runs beating classical RMSE) are met; its required congestion (`0.759–0.769 < 0.80`) and accident-risk (`0.543–0.597 < 0.75`, PR-AUC `0.015–0.023` under `~0.84%–1.08%` positive base rate) thresholds remain **open unmet targets** after bounded validation-only challenger screening.

## What already worked and what changed

| Area | Existing capability | Verified correction in this release |
| --- | --- | --- |
| Forecasting | Five horizons, six candidates, issue-time features, compressed models | Purge overlapping target labels at every partition boundary; independent validation/calibration/test splits; `0.6.0-h{1..24}` CQR quantile + residual calibration (`ml/train.py`, `ml/intervals.py`, optional `lightgbm` benchmark) |
| Replay & Northline context | Historical selection, chart, map and forecast cards | Unified `analysis_context` + `analysis_capabilities` in `ml/northline/service.py`, `api/northline.py`, and `Northline.tsx`: sequence volume models (`-seq`) explicitly disable classical TreeSHAP/scenarios/monitoring and reject stale switches (`HTTP 409`); JSON exports retain resolved context |
| Explainability & intervals | TreeSHAP, sensitivity analysis, 80/90/95% bands | Fail closed on partial CQR artifacts; expose active `interval_calibration`, `interval_method`, and separate `cqr_subgroup_coverage` vs `residual_conformal` subgroup coverage (`App.tsx`, `SystemHealth.tsx`) |
| Live weather clock | Open-Meteo `UTC` forecast ingestion | Anchor upcoming forecast rows strictly `>= request instant` up to `+6h`, resolve `UTC` / DST ambiguities cleanly, distinguish `fetched_at` (`UTC`) from corridor display timestamps, and report `unavailable` cleanly (`ml/ingestion/weather.py`, `api/main.py`) |
| Copilot | Gemini backend function-calling integration (`x-goog-api-key`) | Require matching verified backend tools/context, sanitized upstream HTTP error classification (`_classify_gemini_http_error`), atomic database throttling; verified live on Render (`HTTP 200` on `0.5.0-h1`) |
| Anomalies/alerts | Isolation Forest, trailing Z-score, per-user thresholds | Fit normalization on training data; attach observation timestamps/method/scores; distinguish observed anomalies from issued forecasts |
| Weather scenarios | Numeric overrides, local persistence, rename/delete/export | Recompute derived interactions; preserve forecast identity and OOD training-range warnings; verify cross-account isolation; invalidate stale results |
| Verification | Backend, Postgres 17, Docker, cross-browser E2E | **243/243** backend checks (`236` non-PG with real UCI + Northline verification + `3` isolated Docker PostgreSQL 17 checks, including 12 Streamlit `AppTest` views), **81/81** cross-browser Playwright runs (`27` specs × Chrome/Firefox/WebKit), `npm audit` (0 vulnerabilities), Ruff/Prettier/`tsc -b`/Vite config/`vite build`/`check:bundle`, `uv lock --check`, clean `install_model_bundle` & local Docker API/Nginx smoke checks (`production_smoke.py`) |

## Held-out evaluation

All UCI metrics below reflect the `0.6.0` deterministic CQR release bundle (`reports/model_metrics*.json`). Random Forest wins **validation MAE** at every horizon (80 trees, max depth 14, min leaf 4); WAPE is total absolute error divided by total observed volume. Active `0.6.0` serving uses Conformalized Quantile Regression (**CQR**); legacy `residual_conformal` metrics are retained for compatibility on `0.5.0` artifacts and never mixed into CQR labels.

| Horizon | Champion / version | MAE (veh/h) | RMSE (veh/h) | WAPE | Test n | 90% CQR cov. / width | 90% Res. cov. / width |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| +1h | Random Forest / 0.6.0-h1 | 135.71 | 208.65 | 4.04% | 4,128 | 91.96% / 754.45 | 94.69% / 770.23 |
| +3h | Random Forest / 0.6.0-h3 | 172.52 | 278.12 | 5.14% | 4,121 | 91.94% / 1065.54 | 96.41% / 1084.02 |
| +6h | Random Forest / 0.6.0-h6 | 189.48 | 315.76 | 5.65% | 4,109 | 93.28% / 1153.99 | 96.57% / 1256.95 |
| +12h | Random Forest / 0.6.0-h12 | 205.66 | 364.07 | 6.12% | 4,096 | 93.36% / 1210.62 | 96.34% / 1336.54 |
| +24h | Random Forest / 0.6.0-h24 | 204.59 | 386.71 | 6.08% | 4,087 | 93.05% / 1152.29 | 97.04% / 1473.79 |

Persistence, the weekly seasonal forecast and all learned candidates share the same eligible samples within each horizon:

| Horizon | Persistence test MAE | Weekly seasonal test MAE | RF validation MAE | RF test MAE | Purged rows |
| --- | ---: | ---: | ---: | ---: | ---: |
| +1h | 587.60 | 297.79 | 163.06 | 135.71 | 3 |
| +3h | 1504.31 | 298.07 | 219.73 | 172.52 | 9 |
| +6h | 2407.42 | 296.47 | 250.15 | 189.48 | 18 |
| +12h | 3246.31 | 295.95 | 273.35 | 205.66 | 36 |
| +24h | 541.02 | 296.12 | 285.45 | 204.59 | 72 |

All MAE values above are vehicles/hour. A baseline is eligible to win; none won this run. (Measured optional `lightgbm` challenger test MAE across `+1..+24h`: `137.17 / 177.53 / 195.66 / 210.87 / 214.34` veh/h.)

## Northline extension results

The Northline assignment uses a separate January–May 2025 half-hour dataset and global
chronological 70/10/10/10 train/validation/calibration/test split. Its volume champions and
held-out results are:

| Horizon | Volume champion | MAE (veh/30 min) | RMSE | MAPE | Test samples |
| --- | --- | ---: | ---: | ---: | ---: |
| +30m | HistGradientBoosting | 40.98 | 59.94 | 9.56% | 15,476 |
| +60m | HistGradientBoosting | 42.81 | 62.04 | 10.19% | 15,460 |
| +90m | HistGradientBoosting | 42.26 | 61.20 | 10.01% | 15,420 |
| +120m | HistGradientBoosting | 44.07 | 63.77 | 10.52% | 15,395 |

Volume meets the 12% MAPE target across every horizon. Ordinal `HistGradientBoosting` wins congestion across all four horizons with macro-F1 `0.759–0.769` test (`0.750–0.758` val) versus the required `0.80` target, and accident-risk ROC-AUC is `0.543–0.597` test (`0.565–0.584` val; PR-AUC `0.015–0.023` under `0.84%–1.08%` positive rate) versus the required `0.75` target. Bounded train/validation challenger screening (`scripts/evaluate_northline_candidates.py` in `artifacts/submission/northline-validation-study.json`, zero test leakage) evaluated `balanced_extra_trees` and `regularized_balanced_boosting`; neither improved validation scores (`0.731–0.744` congestion macro-F1; `0.516–0.563` risk ROC-AUC). An earlier exploratory same-timestamp experiment (`train |r| <= 0.0368`) indicated weak predictor-target signal in the supplied features rather than proving a theoretical upper limit; both thresholds remain **unmet** pending mentor acceptance or newer labeled holdout data. After Phase 3 causal feature upgrades and deterministic batch-shuffled training, **all `20/20` PyTorch sequence runs (`LSTM`, `GRU`, `BiLSTM`, `MultiTaskLSTM`, `TCN`) beat the classical champions across all four horizons (`56.83–59.05` test RMSE vs `59.94–63.77` classical)**, while `analysis_capabilities` explicitly blocks classical-only TreeSHAP/scenarios/monitoring on `-seq` models. Supplied travel time is a derived label rather than independent GPS ground truth. Full target/model tables are in [the Northline model cards](docs/NORTHLINE_MODEL_CARDS.md) and [error analysis](docs/NORTHLINE_ERROR_ANALYSIS.md).

## Evaluation integrity and uncertainty

Eligible issue-time rows are divided chronologically into 70% training, 7.5% validation for model selection, 7.5% independent interval calibration, and 15% final test. For every boundary, an earlier row is excluded unless its target is strictly before the next period's first issue time. This removes 3 / 9 / 18 / 36 / 72 rows for horizons 1 / 3 / 6 / 12 / 24. Timestamp-based hourly alignment prevents gaps or duplicate source rows from shifting a horizon.

Weather, traffic lags and rolling features use observations available at issue time. No target-hour observed weather is supplied to these models. Persistence uses volume at issue time; the seasonal baseline uses volume at target minus 168 hours. Duplicate source rows are aggregated, traffic gaps remain missing, and weather is forward-filled at most three hours.

In `0.6.0`, CQR models calibrate `[P10/P05/P02.5, P90/P95/P97.5]` quantile trees using split-conformal quantile conformity scores on the independent calibration partition (and legacy symmetric residual intervals are also computed on the same calibration partition). Both `cqr_intervals` and separate `cqr_subgroup_coverage` (`86.32%` peak weekday / `93.64%` night at `+1h` 90% CQR vs `98.9%+` night over-coverage in residual intervals) are audited directly from served bounds. Widths below are vehicles/hour across 80% / 90% / 95% CQR intervals (`calibration n = 2063 / 2057 / 2048 / 2036 / 2019` across `+1..+24h`):

| Horizon | Calibration n | 80% CQR cov. / width | 90% CQR cov. / width | 95% CQR cov. / width |
| --- | ---: | ---: | ---: | ---: |
| +1h | 2,063 | 84.30% / 503.18 | 91.96% / 754.45 | 96.58% / 1167.57 |
| +3h | 2,057 | 83.94% / 686.47 | 91.94% / 1065.54 | 97.14% / 1565.91 |
| +6h | 2,048 | 85.62% / 764.96 | 93.28% / 1153.99 | 97.20% / 1726.36 |
| +12h | 2,036 | 84.11% / 746.78 | 93.36% / 1210.62 | 97.22% / 1723.88 |
| +24h | 2,019 | 84.93% / 785.37 | 93.05% / 1152.29 | 96.72% / 1541.78 |

Coverage above the nominal level indicates slightly conservative overall test coverage (while CQR tightens peak/night imbalance relative to symmetric residuals). Temporal dependence, dataset shift and reuse of this historical benchmark across development limit generalization claims; nominal coverage is not guaranteed for future live traffic.

The [model card](MODEL_CARD.md) and staged [release manifest](artifacts/submission/release-manifest-v0.6.0.json) record partition boundaries, hashes, and metrics (`docs/evaluation-2026-12-02.json` retains the baseline 2 December snapshot). Raw data and binary artifacts remain local ignored outputs.

## Test evidence and reproduction

Run from the repository root unless noted:

```bash
uv lock --check
/Users/aryannegi/.venvs/flowcast/bin/ruff check api ml tests dashboard scripts notebooks

FLOWCAST_DISABLE_DOTENV=true DATABASE_URL= FLOWCAST_VERIFY_ARTIFACTS=true \
FLOWCAST_VERIFY_NORTHLINE=true \
/Users/aryannegi/.venvs/flowcast/bin/python -m pytest --ignore=tests/test_postgres_integration.py -ra

# Isolated Docker PostgreSQL 17 integration suite
FLOWCAST_DISABLE_DOTENV=true \
FLOWCAST_TEST_DATABASE_URL="postgresql://flowcast:flowcast@127.0.0.1:15439/flowcast_test" \
/Users/aryannegi/.venvs/flowcast/bin/python -m pytest tests/test_postgres_integration.py -ra

cd frontend
npm audit --audit-level=high
npm run format:check
npm run check
npm run test:config
npm run build
npm run check:bundle
FLOWCAST_CROSS_BROWSER=true FLOWCAST_VERIFY_NORTHLINE=true \
FLOWCAST_TEST_PYTHON=/Users/aryannegi/.venvs/flowcast/bin/python npm run test:e2e
```

Final verification completed on 14 December 2026:
- **Backend**: **`240/240`** non-PostgreSQL tests passed (`FLOWCAST_VERIFY_ARTIFACTS=true`, `FLOWCAST_VERIFY_NORTHLINE=true`, including 12 Streamlit `AppTest` views) plus **`3/3`** isolated Docker **PostgreSQL 17** integration tests = **`243/243`** backend tests passing with zero skips/failures (`uv lock --check` resolved 78 packages; Ruff `All checks passed!`).
- **Frontend & cross-browser E2E**: `npm audit --audit-level=high` reported **0 vulnerabilities**, Prettier / TypeScript (`tsc -b`) / Vite config test / production build / `check:bundle` (`97.77 KB` gzip initial, `291.14 KB` gzip lazy map, `155.70 KB` gzip map worker) all passed, and Playwright passed **`81/81`** cross-browser workflows (**27** specs across Chrome, Firefox, and WebKit including real Northline replay and `0.6.0` CQR/identity submission checks).
- **Containers & live smoke**: Local Docker builds (`flowcast-api:submission-cqr` and `flowcast-frontend:submission-cqr`) passed `scripts/production_smoke.py` end-to-end; live production Vercel + Render (`origin/main` `21deb2fc`, `models-v0.5.0`) passed `scripts/production_smoke.py` and returned `HTTP 200` on grounded `POST /api/v1/copilot/chat` (`0.5.0-h1`, `tools_used: ['get_traffic_forecast']`).

To reproduce all five UCI `0.6.0` artifacts and stage the deterministic bundle using the already downloaded dataset:

```bash
FLOWCAST_DISABLE_DOTENV=true DATABASE_URL= OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 \
/Users/aryannegi/.venvs/flowcast/bin/python -m ml.train
/Users/aryannegi/.venvs/flowcast/bin/python -m scripts.package_release_bundle
```

This writes `artifacts/traffic_volume_{1,3,6,12,24}h.joblib` (combined size **37,672,437 bytes / ~35.9 MiB**) and `reports/model_metrics*.json`, plus `artifacts/submission/flowcast-models-v0.6.0.clean.tar.gz`. See [the testing guide](docs/TESTING.md) for isolation rules.

## Run the local demo

From the repository root, use a configurable port (never assume port `8000` is FlowCast without verifying `/health/ready`):

```bash
export FLOWCAST_API_PORT=8010
FLOWCAST_DISABLE_DOTENV=true DATABASE_URL= GEMINI_API_KEY= \
FLOWCAST_AUTH_DB=/tmp/flowcast-mentor-demo.sqlite3 FLOWCAST_LOG_SCENARIOS=true \
FLOWCAST_COOKIE_SECURE=false FLOWCAST_COOKIE_SAMESITE=strict \
FLOWCAST_ALLOW_ORIGINS=http://localhost:5173 \
/Users/aryannegi/.venvs/flowcast/bin/python -m uvicorn api.main:app --host 127.0.0.1 --port "${FLOWCAST_API_PORT}"
```

Verify identity via `curl -sf "http://127.0.0.1:${FLOWCAST_API_PORT}/health/ready"`, then start the frontend:

```bash
cd /Users/aryannegi/Desktop/flowcast/frontend
VITE_API_URL="http://127.0.0.1:${FLOWCAST_API_PORT:-8010}" \
  npm run dev -- --host localhost --port 5173 --strictPort
```

Open http://localhost:5173 and choose **Explore demo workspace**; full walkthrough steps are in [the mentor demo guide](docs/MENTOR_DEMO_GUIDE.md).

## Progress and remaining work

- **Local engineering, CQR `0.6.0` packaging, Northline/weather/interval correctness repairs, documentation, and full Stage 6 checks (`239` backend + `81` E2E + Docker + Postgres 17)**: **Complete**.
- **Public live hosting (`main` `21deb2f`)**: Operational (`Vercel`, `Render`, `PostgreSQL`, live Gemini `HTTP 200` Copilot on `0.5.0-h1`); rollout of `codex/final-submission` and `models-v0.6.0` awaits draft PR review/merge, GitHub Release upload (`models-v0.6.0`), and pin update (`Dockerfile` + `ci.yml`).
- **Open mentor / scope decisions**: Formal acceptance decision on the two unmet Northline ML thresholds (`congestion_level` macro-F1 `0.759–0.769 < 0.80`; `accident_risk` ROC-AUC `0.543–0.597 < 0.75`), confirmation of final submission deadline / aggregate vs per-horizon grading, and local-only Northline handover.

Known limits:
- Northline congestion/risk thresholds remain below target (`0.759–0.769` vs `0.80` and `0.543–0.597` vs `0.75`); existing historical test splits across both UCI and Northline have been inspected repeatedly across development cycles.
- Replay exposes the retained last 72 eligible test rows per UCI horizon; observed monitoring errors delay until the matching target observation arrives; `traffic_volume` / weather models use historical source local timestamps (while external Open-Meteo telemetry uses `UTC` -> `America/Chicago`).
- Training-range weather warnings identify unsupported values (including zero-variance `snow_1h`); counterfactual scenario deltas and TreeSHAP bars reflect associative model behavior, not causal interventions.
- Map tiles need network access (`TrafficMap` lazy chunk `291.14 KB` gzip, worker `155.70 KB` gzip); one upstream Starlette `BlockingPortal` `DeprecationWarning` and `shap.plots.colors` `PendingDeprecationWarning` are unmasked upstream library notices.

Remaining release actions require mentor scope sign-off and repository owner authorization/credentials (PR merge, `models-v0.6.0` release asset upload, Render/Vercel redeploy). See [manual tasks](docs/MANUAL_TASKS.md).
