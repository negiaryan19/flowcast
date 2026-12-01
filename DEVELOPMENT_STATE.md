# Development state

Updated: 2 December 2026

## Complete and verified

- **Multi-horizon ML engine (`+1h`, `+3h`, `+6h`, `+12h`, `+24h`)**: Horizon-specific artifacts trained (`artifacts/traffic_volume_{1,3,6,12,24}h.joblib`, ~23 MB total) with strict issue-time feature engineering and anti-leakage tests (`tests/test_data.py`, `tests/test_diagnostics.py`).
- **Model benchmarking & selection**: Reproducible comparison across Persistence, Weekly Seasonal, Linear Regression, Ridge, Random Forest, and HistGradientBoosting with MAE, RMSE, MSE, R², WAPE, training time, inference latency, and artifact size (`MODEL_CARD.md`).
- **Split-conformal prediction intervals (`80%`, `90%`, `95%`)**: Validated calibration with non-negative bounds and interactive confidence-level switching (`TrafficChart` + `App`).
- **Explainable AI (`ml/shap_explain.py`, `ml/explain.py`)**: Fast path-dependent `shap.TreeExplainer` with verified prediction additivity (`base_value + sum(shap_values) == model.predict`), human-readable associations summary, permutation importance, and single-feature sensitivity mode.
- **Residual diagnostics & historical drift (`ml/diagnostics.py`)**: Diurnal hourly/weekday error slices, volume regime & holiday breakdown, worst test predictions, and PSI / Z-shift `historical_replay` monitoring exposed in the System Health UI.
- **Traffic intelligence, anomaly detection & alerts**: Observed weekday/hour pattern stats, dual Isolation Forest + trailing Z-score anomaly flagging, and user-scoped persisted alert threshold preferences & acknowledgments (`alert_preferences`).
- **Counterfactual weather scenarios (`ml/scenarios.py`)**: Bounded inputs, out-of-distribution warnings against I-94 historical covariates, and authenticated scenario CRUD (`save`, `rename`, `duplicate`, `delete`, CSV export).
- **Grounded AI Copilot (`api/copilot.py`)**: 9-tool read-only Gemini REST API function-calling assistant with user chat history (`copilot_messages`) and honest `503` behavior when `GEMINI_API_KEY` is unset.
- **PostgreSQL / Supabase & Docker readiness**: Verified live Supabase PostgreSQL schema (`users`, `sessions`, `scenario_logs`, `alert_preferences`, `copilot_messages`), idempotent column upgrades (`db/schema.sql`), `COPY db ./db` in `Dockerfile`, `vercel.json` SPA config, and `FLOWCAST_COOKIE_SAMESITE` support in `api/auth.py`.
- **Verification**: Backend (`ruff check`, `pytest`), frontend (`format:check`, `tsc -b`, `vite build`, `npm audit`), and Playwright browser E2E (`frontend/e2e/flowcast.spec.ts`) passing.

## External / manual deployment prerequisites

- Host the FastAPI backend (`Dockerfile`) on Cloud Run, Render, Railway, or Fly.io with managed PostgreSQL (`DATABASE_URL`), `FLOWCAST_ALLOW_ORIGINS`, `FLOWCAST_COOKIE_SECURE=true`, and optional `GEMINI_API_KEY`.
- Deploy `frontend/` on Vercel with `VITE_API_URL` pointing to the hosted API (plus `FLOWCAST_COOKIE_SAMESITE=none` on cross-domain API) or via Vercel same-origin rewrites.
- Configure any local/CI review credentials if using third-party git commit hooks (`lrc` / Hexmos LiveReview).
- Live traffic, travel-time, speed congestion, and collision-risk claims remain unsupported without additional datasets.
