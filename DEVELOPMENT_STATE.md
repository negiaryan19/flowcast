# Development state

Verified 3 December 2026 IST on branch `codex/readiness-2026-12-03` synced with `origin/main` (`6145a16`). Branch commits are pushed to `origin` without force-pushing, merging into `main`, or deploying.

## Verified now

- Five Random Forest champions preserved (`0.5.0-h1/h3/h6/h12/h24`); strict target-availability purging with 70% train / 7.5% validation / 7.5% calibration / 15% test; target-timestamp aggregation in `model_diagnostics` and `segment_error_analysis`, plus empirical subgroup interval coverage audit in `ml/intervals.py`.
- Same-row forecast, observed value, error, interval, SHAP, alerts, monitoring and scenarios, identified by issue time, target time, horizon and model version.
- Pre-body `Origin` validation (`OriginProtectedRoute` / `RedactedValidationRoute`) across all ten protected state-changing endpoints before JSON validation or database writes.
- Clean-context `Dockerfile` + `.dockerignore` training all five artifacts inside the container while honoring runtime `${PORT:-8000}` and preserving `render.yaml`.
- Tool-grounded Gemini integration with typed bounded arguments, context and account checks, successful evidence required, and server-rendered factual answers. Eleven read-only tools; live provider transport remains unverified.
- Independent 80/90/95% interval calibration, training-fitted anomaly reference, observed/forecast alert distinctions, and as-of monitoring windows.
- 158 backend tests (`150` standard + `5` real-artifact + `3` local Docker PostgreSQL 17 integration tests); 1 frontend config test + 19 Playwright checks; `npm audit`, Ruff, formatting, TypeScript, production build, and clean-context Docker smoke test pass.

Use [the mentor report](MENTOR_REVIEW_REPORT.md), [model card](MODEL_CARD.md), [evaluation snapshot](docs/evaluation-2026-12-02.json) and [testing guide](docs/TESTING.md) for measured evidence and exact reproduction commands.

## Preserved and external

The existing FastAPI/React/MapLibre architecture and historical/simulated UI labels are retained. Generated models/data/metrics remain local ignored outputs. The pre-existing `reports/axontra-2026-12-01/` directory is unrelated and excluded from commits.

No live Gemini execution, managed cloud PostgreSQL migration, Render/Vercel public deployment, load test, or penetration assessment was performed. Standard and E2E suites use isolated SQLite and disable dotenv to prevent production credential access, while PostgreSQL integration tests target a disposable local `postgres:17-alpine` container.

The original brief's congestion, travel-time and accident-risk outputs for the UCI I-94 corridor and any live-data claims remain unsupported without matched datasets. See [manual tasks](docs/MANUAL_TASKS.md).

## Northline corridor upgrade (4 December 2026 IST)

Added a dedicated multi-segment Northline pipeline (`ml/northline/*`, `api/northline.py`, `dashboard/northline.py`, `frontend/src/components/Northline.tsx`) covering the 25-segment, 30-minute supplied corridor datasets (`traffic_sensor_log.csv`, `weather_observations.csv`, `calendar_events.csv`) across 30, 60, 90, and 120-minute horizons for traffic volume, average speed, travel time, congestion level, and accident risk, alongside random-initialized LSTM/GRU/BiLSTM benchmarks. Raw CSVs, generated artifacts, and local reports stay excluded from Git. Measured results — including met targets (volume MAPE 9.47%–10.27% <= 12%) and unmet PRD thresholds (congestion macro-F1 0.765–0.769 < 0.80, accident-risk ROC-AUC 0.548–0.583 < 0.75, recurrent sequence RMSE 63.48–74.13 vs classical 60.11–61.77) — are recorded in [Northline evaluation](docs/NORTHLINE_EVALUATION.md) and [Northline requirements](docs/NORTHLINE_REQUIREMENTS.md).
