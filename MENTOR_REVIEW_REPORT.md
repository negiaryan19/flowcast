# FlowCast internship mentor review

Core evaluation verified locally on 2–3 December 2026 and readiness refreshed on 7 December 2026 (Asia/Kolkata). The five verified artifacts are version **0.5.0-h1 / h3 / h6 / h12 / h24**. The public UCI demo is deployed on Vercel with a Render/PostgreSQL API; the current readiness fixes are still under local review on `codex/deploy-model-bundle`.

## Submission scope

FlowCast forecasts **hourly traffic volume, in vehicles/hour**, at the historical I-94 westbound ATR 301 corridor near Minneapolis–St Paul. It uses the UCI Metro Interstate Traffic Volume dataset from **2 October 2012 to 30 September 2018**. The UI is a historical replay, and animated 3D vehicles are simulated representations of volume. Road colors and vehicle positions are not live measured congestion or GPS traces.

The existing FastAPI, React, MapLibre, account storage and model-artifact architecture are retained. The original brief's congestion, journey-time and accident-risk outputs still require suitable matched data and separate validation. Mentor acceptance of this narrower evaluated core remains necessary.

## What already worked and what changed

| Area | Existing capability | Verified correction in this review |
| --- | --- | --- |
| Forecasting | Five horizons, six candidates, issue-time features, compressed models | Purge overlapping target labels at every partition boundary; independent calibration; explicit issue/target times; retrain all horizons |
| Replay | Historical selection, chart, map and forecast cards | One identity ties prediction, actual, error, interval, SHAP, alerts, monitoring and scenarios together; stale requests cannot replace a newer selection |
| Explainability | Tree SHAP and separate sensitivity analysis | Use the selected model and exact feature row; show all additive contributions and honest unsupported states |
| Copilot | Gemini backend function-calling integration | Require successful tools, validate selection and ownership, reject missing data/context mismatches; factual output comes from server-rendered evidence |
| Anomalies/alerts | Isolation Forest, rolling statistics, thresholds | Fit normalization on training data; attach observation timestamps/method/scores; distinguish observed anomalies from issued forecasts |
| Monitoring | Retrospective test diagnostics and drift | Add an as-of replay window with available observations only, counts, pending labels and an insufficient-data state |
| Weather scenarios | Numeric overrides, local persistence, rename/delete/export | Preserve forecast identity; change only weather; use measured training ranges; verify cross-account isolation; invalidate stale input results |
| Verification | Existing backend tests and two browser workflows | 158 backend checks (150 standard + 5 artifact + 3 PostgreSQL 17), 1 frontend config test, 19 browser tests, `npm audit`, Ruff/format/typecheck/build, and clean Docker smoke test |

## Held-out evaluation

| Horizon | Champion / version | MAE (veh/h) | RMSE (veh/h) | WAPE | Test samples | 90% coverage |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| +1h | Random Forest / 0.5.0-h1 | 135.71 | 208.65 | 4.04% | 4,128 | 94.69% |
| +3h | Random Forest / 0.5.0-h3 | 172.52 | 278.12 | 5.14% | 4,121 | 96.41% |
| +6h | Random Forest / 0.5.0-h6 | 189.48 | 315.76 | 5.65% | 4,109 | 96.57% |
| +12h | Random Forest / 0.5.0-h12 | 205.66 | 364.07 | 6.12% | 4,096 | 96.34% |
| +24h | Random Forest / 0.5.0-h24 | 204.59 | 386.71 | 6.08% | 4,087 | 97.04% |

Random Forest won **validation MAE** at every horizon. It uses 80 trees, maximum depth 14 and minimum leaf size 4. The test table reports the validation-selected champion, even if another candidate happens to score better on test (for example, +1h Gradient Boosting test MAE is 135.51, but its validation MAE is worse). WAPE is total absolute error divided by total observed volume; it is not a classification accuracy score.

Persistence, the weekly seasonal forecast and all learned candidates share the same eligible samples within each horizon:

| Horizon | Persistence test MAE | Weekly seasonal test MAE | RF validation MAE | RF test MAE | Purged rows |
| --- | ---: | ---: | ---: | ---: | ---: |
| +1h | 587.60 | 297.79 | 163.06 | 135.71 | 3 |
| +3h | 1504.31 | 298.07 | 219.73 | 172.52 | 9 |
| +6h | 2407.42 | 296.47 | 250.15 | 189.48 | 18 |
| +12h | 3246.31 | 295.95 | 273.35 | 205.66 | 36 |
| +24h | 541.02 | 296.12 | 285.45 | 204.59 | 72 |

All MAE values above are vehicles/hour. A baseline is eligible to win; none won this run.

## Evaluation integrity and uncertainty

Eligible issue-time rows are divided chronologically into 70% training, 7.5% validation for model selection, 7.5% independent interval calibration, and 15% final test. For every boundary, an earlier row is excluded unless its target is strictly before the next period's first issue time. This removes 3 / 9 / 18 / 36 / 72 rows for horizons 1 / 3 / 6 / 12 / 24. Timestamp-based hourly alignment prevents gaps or duplicate source rows from shifting a horizon.

Weather, traffic lags and rolling features use observations available at issue time. No target-hour observed weather is supplied to these models. Persistence uses volume at issue time; the seasonal baseline uses volume at target minus 168 hours. Duplicate source rows are aggregated, traffic gaps remain missing, and weather is forward-filled at most three hours.

Intervals are calibrated from absolute residuals in the independent calibration partition. The test set measures coverage and width; it does not set the interval quantiles. Widths below are vehicles/hour.

| Horizon | Calibration n | 80% coverage / width | 90% coverage / width | 95% coverage / width |
| --- | ---: | ---: | ---: | ---: |
| +1h | 2063 | 87.26% / 541.49 | 94.69% / 770.23 | 97.77% / 1042.67 |
| +3h | 2057 | 86.68% / 661.57 | 96.41% / 1084.02 | 98.59% / 1572.76 |
| +6h | 2049 | 87.10% / 720.29 | 96.57% / 1256.95 | 98.61% / 1844.36 |
| +12h | 2035 | 87.33% / 783.31 | 96.34% / 1336.54 | 98.17% / 1962.75 |
| +24h | 2019 | 89.70% / 872.39 | 97.04% / 1473.79 | 98.24% / 2026.44 |

Coverage above the nominal level indicates conservative intervals on this test period. Temporal dependence, dataset shift and reuse of this historical benchmark during development limit any generalization claim; nominal coverage is not guaranteed for future live traffic.

The [model card](MODEL_CARD.md) records every partition boundary. The machine-readable [evaluation snapshot](docs/evaluation-2026-12-02.json) includes the dataset SHA-256, versions, sample counts, all candidate metrics and interval results. Raw data and binary artifacts remain local ignored outputs.

## Test evidence and reproduction

Run from the repository root unless noted:

```bash
FLOWCAST_DISABLE_DOTENV=true DATABASE_URL= FLOWCAST_VERIFY_ARTIFACTS=true \
/Users/aryannegi/.venvs/flowcast/bin/python -m pytest tests -ra

/Users/aryannegi/.venvs/flowcast/bin/ruff check api ml tests utils

cd frontend
npm audit --audit-level=high
npm run format:check
npm run check
npm run test:config
npm run build
npm run test:e2e
```

The backend run passes **155 tests** (`150` standard + `5` opt-in real-artifact checks, with `3` PostgreSQL integration tests skipped unless `FLOWCAST_TEST_DATABASE_URL` points to a disposable PostgreSQL instance, where all **158** pass). Playwright passes **19 tests** using local Chrome alongside `node --test tests/config.test.mjs`, Ruff, Prettier, `npm audit`, TypeScript, and clean-context Docker verification (`PORT=10000`).

Pinning `httpx2==2.17.1` resolves Starlette's `TestClient` `httpx` deprecation warning; one upstream Starlette `anyio.abc.BlockingPortal` `DeprecationWarning` remains unmasked, and Vite reports an expected lazy `MapLibre` chunk size advisory (`TrafficMap` chunk `299.62 kB` gzip). Neither indicates a functional failure.

To reproduce all five artifacts, using the already downloaded dataset:

```bash
FLOWCAST_DISABLE_DOTENV=true DATABASE_URL= OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 \
/Users/aryannegi/.venvs/flowcast/bin/python -m ml.train
```

This writes `artifacts/traffic_volume_{1,3,6,12,24}h.joblib` and `reports/model_metrics*.json`. Current combined artifact size is approximately 28.3 MiB. Reported inference timings are one warm batch over each test set (about 11.6–14.5 ms on this machine), not an HTTP latency or load-test guarantee.

See [the testing guide](docs/TESTING.md) for which checks use real artifacts, which mock provider transport, and how test storage is isolated.

## Run the local demo

From the repository root, use the already installed environment. This local-only command disables `.env`, uses a separate SQLite demo database, and disables external Copilot calls:

```bash
FLOWCAST_DISABLE_DOTENV=true DATABASE_URL= GEMINI_API_KEY= \
FLOWCAST_AUTH_DB=/tmp/flowcast-mentor-demo.sqlite3 FLOWCAST_LOG_SCENARIOS=true \
FLOWCAST_COOKIE_SECURE=false FLOWCAST_COOKIE_SAMESITE=strict \
FLOWCAST_ALLOW_ORIGINS=http://localhost:5173 \
/Users/aryannegi/.venvs/flowcast/bin/python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

In another terminal:

```bash
cd /Users/aryannegi/Desktop/flowcast/frontend
VITE_API_URL=http://localhost:8000 npm run dev -- --host localhost --port 5173 --strictPort
```

Open http://localhost:5173 and choose **Explore demo workspace**; API documentation is at http://localhost:8000/docs. Use the same hostname consistently for cookies. If those ports already serve an older demo, stop that specific terminal process before starting the new version. Other machines can replace the absolute Python path with their activated environment's `python`. No dependency reinstall or retraining is needed for this prepared workspace.

Five-minute mentor walkthrough:

1. Open Overview. State geography, historical period, units and simulated vehicle behavior.
2. Change to +3h or +24h, select an earlier replay timestamp, and compare the forecast with its recorded target observation. Show issued time, target time and model version.
3. Switch 80/90/95% prediction intervals and open SHAP. Explain that sensitivity is a different analysis and neither establishes causation.
4. Open Model lab, show validation-selected candidates and held-out metrics, then change rainfall in the scenario tool. Read baseline, simulated estimate and difference. Sign in locally to save and rename a scenario if desired.
5. Show observed anomaly timestamps, forecast-based alerts and the monitoring window. Open Copilot and explain that the server key is present, but the live provider currently denies it with HTTP `403`. The dashboard continues working, and automated tests verify tool grounding, context binding, sanitized failures and ungrounded-answer rejection.

## Progress and remaining work

**P0: complete locally** for evaluation, canonical replay/explanations and grounded Copilot logic. **P1: complete locally** for calibrated intervals, observed anomaly alerts, as-of monitoring and context-preserving weather scenarios. **P2: local tests, normal workflow, reproduction documentation and public UCI deployment complete**; a successful live Gemini completion still requires a corrected credential/API configuration.

This is ready for a mentor review of the historical volume-forecasting core. It is not proof that every item of the original four-output brief or a production deployment is complete. A percentage would hide that scope distinction.

Known limits and unverified work:

- Live Gemini network transport was reached, but the configured production credential received HTTP `403`. Backend provider transport, permission failure, grounded tool routing and browser states are covered; a successful provider completion remains unverified.
- PostgreSQL readiness and all five UCI models are healthy in the hosted Render deployment. Local cross-account and multi-worker behavior is covered by regression tests; the disposable PostgreSQL integration suite was not rerun on 7 December because Docker was unavailable. Live load testing remains outstanding.
- Replay exposes the retained last 72 eligible test rows per horizon, not arbitrary dates from the full dataset. Observed errors are retrospective; the monitoring window delays error calculation until the matching target observation exists.
- Source times are naive local wall-clock values. Daylight-saving ambiguity is not resolved to UTC. An hourly observation is assumed available at its timestamp; real feed latency would require an additional availability delay.
- Training-range weather warnings identify unsupported values, including zero-variance snow; what-if deltas are model estimates, not causal effects.
- Map tiles need network access. The lazy-loaded MapLibre chunk (~300 kB gzip) and upstream Starlette `BlockingPortal` warning remain minor maintenance items. No full performance, penetration or cross-browser certification is claimed.
- New external holdouts, other corridors, live feeds, speed/congestion, journey time and accident risk remain outside the validated model scope.

Remaining release actions require owner credentials/approvals (`GEMINI_API_KEY`, managed PostgreSQL/Render/Vercel secrets, PR review/merge authorization). See [manual tasks](docs/MANUAL_TASKS.md).
