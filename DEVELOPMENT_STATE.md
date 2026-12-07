# Development state

Verified 7 December 2026 IST on branch `codex/deploy-model-bundle`. The public UCI frontend and API are deployed on Vercel and Render; the current readiness fixes remain local until they are reviewed and committed.

## Verified now

- Five Random Forest champions preserved (`0.5.0-h1/h3/h6/h12/h24`); strict target-availability purging with 70% train / 7.5% validation / 7.5% calibration / 15% test; target-timestamp aggregation in `model_diagnostics` and `segment_error_analysis`, plus empirical subgroup interval coverage audit in `ml/intervals.py`.
- Same-row forecast, observed value, error, interval, SHAP, alerts, monitoring and scenarios, identified by issue time, target time, horizon and model version.
- Pre-body `Origin` validation (`OriginProtectedRoute` / `RedactedValidationRoute`) across all ten protected state-changing endpoints before JSON validation or database writes.
- Clean-context `Dockerfile` + `.dockerignore` training all five artifacts inside the container while honoring runtime `${PORT:-8000}` and preserving `render.yaml`.
- Tool-grounded Gemini integration with typed bounded arguments, context and account checks, successful evidence required, and server-rendered factual answers. Eleven read-only tools pass local contract and browser tests. The live provider request was attempted and returned HTTP `403`; sanitized guidance now identifies key, API enablement and key-restriction checks.
- Independent 80/90/95% interval calibration, training-fitted anomaly reference, observed/forecast alert distinctions, and as-of monitoring windows.
- 189 backend tests pass with 4 expected skips (one opt-in Northline artifact test and three disposable-PostgreSQL tests); the Northline real-artifact check also passes when enabled. One frontend config test and 22 Playwright workflows pass, together with Ruff, formatting, TypeScript and the production build. The last completed npm audit reported zero vulnerabilities; the 7 December rerun was blocked by unavailable registry DNS.

Use [the mentor report](MENTOR_REVIEW_REPORT.md), [model card](MODEL_CARD.md), [evaluation snapshot](docs/evaluation-2026-12-02.json) and [testing guide](docs/TESTING.md) for measured evidence and exact reproduction commands.

## Preserved and external

The existing FastAPI/React/MapLibre architecture and historical/simulated UI labels are retained. Generated models/data/metrics remain local ignored outputs. The pre-existing `reports/axontra-2026-12-01/` directory is unrelated and excluded from commits.

The public deployment uses Vercel, Render and PostgreSQL and reports ready with all five UCI models. Standard and E2E suites still use isolated SQLite and disable dotenv to prevent production credential access. The local disposable PostgreSQL integration suite was not rerun on 7 December because Docker was unavailable. No load test or penetration assessment was performed.

The original brief's congestion, travel-time and accident-risk outputs for the UCI I-94 corridor and any live-data claims remain unsupported without matched datasets. See [manual tasks](docs/MANUAL_TASKS.md).

## Northline corridor upgrade (4 December 2026 IST)

Added a dedicated multi-segment Northline pipeline (`ml/northline/*`, `api/northline.py`, `dashboard/northline.py`, `frontend/src/components/Northline.tsx`) covering the 25-segment, 30-minute supplied corridor datasets (`traffic_sensor_log.csv`, `weather_observations.csv`, `calendar_events.csv`) across 30, 60, 90, and 120-minute horizons for traffic volume, average speed, travel time, congestion level, and accident risk, alongside random-initialized LSTM/GRU/BiLSTM/TCN benchmarks. Raw CSVs, generated artifacts, and local reports stay excluded from Git. Measured results — including met volume targets (MAPE 9.92%–10.65% <= 12%), sequence wins at 30/60 minutes, and unmet PRD thresholds (congestion macro-F1 0.755–0.765 < 0.80; accident-risk ROC-AUC 0.551–0.591 < 0.75) — are recorded in [Northline evaluation](docs/NORTHLINE_EVALUATION.md) and [Northline requirements](docs/NORTHLINE_REQUIREMENTS.md).
