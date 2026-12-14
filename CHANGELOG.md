# Changelog

All notable changes to FlowCast are documented in this file.

## [0.4.0] / Bundle `0.6.0` — Final Submission Release Stabilization (2026-12-08 / 2026-12-14)

- **Northline model-context consistency (`api/northline.py`, `ml/northline/service.py`, `Northline.tsx`)**: Added explicit `analysis_context` (`model_family`, `model`, `model_version`, `target_time`), capability gating disabling classical SHAP/scenarios/errors on deep sequence predictions, HTTP `409` rejection on stale contexts, resolved fallback reporting (`fallback_used`), and export identity retention.
- **Active interval & CQR metadata parity (`ml/intervals.py`, `ml/train.py`, `api/main.py`, `frontend/src/lib/intervals.ts`)**: Allocated `0.6.0-h{1..24}` UCI artifacts with CQR intervals (`91.96% / 754.45` at `+1h` 90%) and separate `cqr_subgroup_coverage`, rejecting partial CQR artifacts and synchronizing Overview + System Health to the active served method.
- **Live Open-Meteo `UTC` weather clock (`ml/ingestion/weather.py`, `api/main.py`)**: Anchored upcoming forecast rows strictly at `>= request instant` with `UTC` timestamps, DST ambiguity checks, empty-window `unavailable` handling, and explicit corridor/fetch timezone display.
- **Reproducible packaging & smoke parity (`scripts/package_release_bundle.py`, `scripts/production_smoke.py`, `frontend/vite.config.ts`)**: Staged deterministic `flowcast-models-v0.6.0.clean.tar.gz` + external provenance manifests, embedded frontend build SHA/version meta tags, and extended smoke checks.
- **Validation screening & Copilot diagnostics (`scripts/evaluate_northline_candidates.py`, `api/copilot.py`)**: Documented 4-horizon bounded validation screening for open unmet Northline targets and added sanitized Google HTTP error classification (`_classify_gemini_http_error`).

## [0.4.0] — FlowCast V2 (2026-12-01 / 2026-12-02)

### Machine Learning & Evaluation Engine
- **Multi-horizon forecasting**: Trained and verified isolated horizon-specific artifacts (`+1h`, `+3h`, `+6h`, `+12h`, `+24h`) using strictly issue-time features (`test_diagnostics.py` anti-leakage verification across all 5 horizons).
- **Model size & inference optimization**: Bounded Random Forest complexity (`n_estimators=80, max_depth=14, min_samples_leaf=4`) and enabled joblib compression (`3`), reducing total `artifacts/` size from ~580 MB to ~23 MB (`591.9 KB` +1h `GradientBoosting` champion; `~5.4–6.0 MB` for `+3h`–`+24h` `RandomForest` champions).
- **Expanded evaluation metrics**: Recorded `MAE`, `RMSE`, `MSE`, `R²`, `WAPE`, validation calibration timing, inference latency, and artifact size across candidate models.
- **Conformal uncertainty intervals**: Added calibrated `80%`, `90%`, and `95%` split-conformal intervals with measured test coverage and widths floored at `0 veh/h`.
- **Residual diagnostics & drift replay**: Added `ml/diagnostics.py` with residual summaries, diurnal hourly errors, weekday/holiday/volume-regime slices, worst held-out test cases, and `historical_replay` PSI / Z-shift drift reporting.

### Explainability, Anomalies, Alerts & Scenarios
- **Fast TreeSHAP explainability**: Switched tree ensembles in `ml/shap_explain.py` to `shap.TreeExplainer` with background expectations (~27 ms latency vs ~9.5 s previously) and added human-readable association summaries (`summary`).
- **Dual anomaly detection**: Augmented Isolation Forest scoring in `ml/anomaly.py` with trailing statistical `z_score` anomaly detection and feature signal explanations.
- **Intelligent traffic advisory alerts**: Added persistent per-user alert thresholds (`alert_preferences`), unread counts, and acknowledgment tracking (`/api/v1/intelligence/alerts*`).
- **Scenario CRUD & out-of-distribution warnings**: Added out-of-distribution covariate warnings (`ml/scenarios.py`) and user-scoped scenario labeling, renaming (`PATCH`), duplication, deletion (`DELETE`), and CSV export.

### AI Copilot & Infrastructure
- **Grounded AI Copilot (`api/copilot.py`)**: Implemented a 9-tool read-only Gemini REST API function-calling loop with persistent user chat history (`copilot_messages`) and honest HTTP `503` degradation when `GEMINI_API_KEY` is unconfigured.
- **PostgreSQL / Supabase schema & Docker parity**: Updated `db/schema.sql` (`users`, `sessions`, `scenario_logs`, `alert_preferences`, `copilot_messages`), idempotent `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` migrations for existing v1 `scenario_logs` tables, SQLite foreign-key error mapping, and added `COPY db ./db` to `Dockerfile`.

### Frontend & Verification
- **Interactive UI upgrades**: Added header alert popover & threshold form, confidence level switcher (`80%`/`90%`/`95%`) + chart uncertainty band, SHAP/Sensitivity bar visualizer, heatmap weekday/weekend filters & summary cards, diagnostics panel, enhanced 3D MapLibre corridor simulation with camera/flow/fullscreen controls, System Health dashboard, AI Copilot workspace, and responsive mobile drawer layout.
- **Automated testing**: Expanded pytest suite (`84` tests) and added Playwright end-to-end browser verification (`frontend/e2e/flowcast.spec.ts`) plus `vercel.json` and production docs (`SECURITY.md`, `MODEL_CARD.md`, `docs/API.md`, `docs/TESTING.md`).

## [0.2.0] — Initial Multi-Horizon Foundation
- Introduced FastAPI REST API, SQLite/PostgreSQL session auth, 3D MapLibre corridor prototype, and baseline hourly gradient boosting forecasting.
