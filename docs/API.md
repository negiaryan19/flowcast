# FlowCast V2 API Reference

All routes are served by FastAPI (`api/main.py` and `api/auth.py`). Mutating endpoints enforce origin validation (`check_origin`) and `HttpOnly` cookie session handling where authenticated state is stored.

## Health & Model Metadata

### `GET /health`
Returns service readiness (`status`), loaded model status, configured database backend (`sqlite` or `postgres`), and service version (`0.4.0`).

### `GET /api/v1/model?horizon=1`
Returns horizon-specific model metadata (`1`, `3`, `6`, `12`, `24`), including:
- `model_version`, `model_name`, `available_horizons`, `supported_horizons`
- `evaluation.validation` & `evaluation.test` (MAE, RMSE, MSE, R², WAPE, training duration, inference latency, artifact size KB)
- `prediction_intervals` (`"80"`, `"90"`, `"95"` calibration quantiles, empirical test coverage, mean widths)
- `error_analysis` & `diagnostics` (residual summary, diurnal hourly error, weekday error, volume-regime/holiday errors, worst test cases)
- `global_feature_importance`, `data_quality`, `monitoring`, and `traffic_pattern_summary`

### `GET /api/v1/system/monitoring?horizon=1`
Returns operational telemetry and historical replay drift report (`monitoring_mode = "historical_replay"`, feature PSI & Z-shift, prediction drift, validation-to-test error drift, artifact size, database backend, Copilot configuration state).

## Forecasting & Explainability

### `GET /api/v1/forecast/latest?horizon=1`
Returns the latest issue-time prediction (`predicted_volume`), `target_time`, `horizon_hours`, non-negative `prediction_intervals` (`80`, `90`, `95`), weather context, and `location` metadata.

### `GET /api/v1/history?limit=48&horizon=1`
Returns between `1` and `72` recent chronological test observations (`timestamp`, `actual`, `predicted`).

### `GET /api/v1/forecast/explain?horizon=1`
Returns single-feature counterfactual sensitivity impacts (`prediction_difference`) relative to reference covariates alongside global permutation importance (`mae_increase`).

### `GET /api/v1/forecast/explain/shap?horizon=1`
Returns additive `shap.TreeExplainer` attributions (`base_value`, `predicted_volume`, `contributions[]` with `feature`, `value`, `shap_value`) and a human-readable association `summary`.

## Traffic Intelligence & Alerts

### `GET /api/v1/intelligence/hourly-pattern`
Returns 168 weekday × hour cells observed from historical traffic (`weekday`, `hour`, `average_volume`, `observations`).

### `GET /api/v1/intelligence/summary`
Returns corridor aggregate statistics (`overall_mean`, `overall_median`, `peak_hour`, `peak_hour_volume`, `quiet_hour`, `quiet_hour_volume`, `weekday_mean`, `weekend_mean`, `holiday_mean`, `non_holiday_mean`).

### `GET /api/v1/intelligence/anomalies?limit=24&horizon=1`
Returns flagged unusual held-out observations with Isolation Forest `normality_score`, statistical trailing `z_score`, `method`, `severity`, and driving feature signals.

### `GET /api/v1/intelligence/alerts?horizon=1&volume_threshold=&uncertainty_width_threshold=`
Evaluates forecast volume and `95%` conformal interval width thresholds, attaching per-user acknowledgment state (`read`) when authenticated.

### `GET /api/v1/intelligence/alerts/preferences`
Reads authenticated user's persisted `volume_threshold`, `uncertainty_width_threshold`, and `dismissed_ids`.

### `PUT /api/v1/intelligence/alerts/preferences`
Updates authenticated user's alert threshold preferences (requires session cookie and valid origin).

### `POST /api/v1/intelligence/alerts/acknowledge`
Marks supplied `alert_ids` as read in `alert_preferences` for the authenticated user.

## Weather Counterfactual Scenarios

### `POST /api/v1/scenarios/weather`
Evaluates bounded counterfactual issue-time weather overrides (`temp` Kelvin, `rain_1h` mm, `snow_1h` mm, `clouds_all` %, optional `name`), returning `baseline_prediction`, `scenario_prediction`, `difference`, and out-of-distribution `warnings`. When authenticated, persists to `scenario_logs`.

### `GET /api/v1/scenarios/recent?limit=10`
Lists the authenticated user's saved scenarios (`1 <= limit <= 50`). Requires sign-in.

### `PATCH /api/v1/scenarios/{scenario_id}`
Renames one scenario owned by the signed-in user.

### `DELETE /api/v1/scenarios/{scenario_id}`
Deletes one scenario owned by the signed-in user.

## Grounded AI Copilot

### `GET /api/v1/copilot/status`
Reports whether server-side `GEMINI_API_KEY` is configured (`configured`, `provider`, `tools[]`, `detail`).

### `GET /api/v1/copilot/history`
Lists persisted Copilot messages for the authenticated user (`[]` when unauthenticated).

### `DELETE /api/v1/copilot/history`
Clears the signed-in user's Copilot conversation history.

### `POST /api/v1/copilot/chat`
Executes a multi-turn Gemini REST API function-calling loop restricted to FlowCast's 9 read-only tools (`get_traffic_forecast`, `get_historical_traffic`, `get_traffic_statistics`, `compare_models`, `explain_prediction`, `get_anomalies`, `compare_traffic_periods`, `simulate_weather_scenario`, `get_model_health`). Returns HTTP `503` honestly if `GEMINI_API_KEY` is unconfigured.

## Authentication (`/api/v1/auth`)

- `POST /register` (`201`): Creates user (`scrypt` hashed password) and sets `HttpOnly` session cookie.
- `POST /login`: Verifies password (with brute-force throttling) and issues new session cookie.
- `GET /me`: Returns active authenticated user or `null`.
- `POST /logout`: Deletes active session and clears cookie.
