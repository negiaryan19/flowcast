# FlowCast API reference

Implemented in `api/main.py` and `api/auth.py`. All timestamps below are dataset source-local wall-clock strings unless stated otherwise. Supported horizons are **1, 3, 6, 12, 24** hours. Mutations use the existing origin policy; persistent account resources require the session cookie.

## Canonical forecast identity

Forecast-dependent data carries `issue_time`, `target_time`, `horizon_hours`, and `model_version`, either at the top level or under `context`. The target equals issue + horizon hours. An exact selected target must exist in the artifact's retained replay rows; it never silently falls back to latest.

For a selected row use `?horizon=3&target_time=2018-09-30T23%3A00%3A00` (only if that row exists for the horizon). Copy the exact ISO timestamp from history, including its `T` separator. Omitting target time selects the latest available historical forecast. Unsupported horizons/invalid inputs return 422; missing selection 404; unavailable model/identity or explanation conflicts return 409 or 503 as appropriate.

## Health, metadata and monitoring

- `GET /health`: service version 0.4.0, model readiness and configured database backend. HTTP 200 can contain `status=degraded`; this is not a live database connectivity probe.
- `GET /api/v1/model?horizon=1`: source/units, model version/name, supported/available horizons, evaluation metrics for all candidates, split periods/counts, active `interval_method` & `interval_calibration` (`cqr` or `residual_conformal` matching serving), separate active-method `interval_subgroup_coverage`, `cqr_intervals`, `prediction_intervals`, diagnostics, global importance, data quality and artifact size.
- `GET /api/v1/system/monitoring?horizon=1&target_time=...`: selected identity and `replay_window` (`as_of`, start/end, issued/sample/pending counts, minimum samples, status, MAE/RMSE/WAPE), plus `interval_method` and `interval_calibration`. Observed errors include only targets available by issue time. Full training-versus-test drift is separately labeled retrospective, not an as-of estimate. Configured storage/provider state is not proof of network connectivity.
- `GET /api/v1/system/live-feeds`: cached (`600s` TTL) Open-Meteo `UTC` weather feed (`next_hours` filtered strictly `>= fetched_at` up to `+6h`; reports `unavailable` when empty or unreachable) and historical traffic feed readiness status (`live_connected: false`).

## Forecast and explanation

- `GET /api/v1/forecast/latest?horizon=1&target_time=...`: selected forecast, actual/error when retained, all three prediction intervals, units/location and identity.
- `GET /api/v1/history?limit=48&horizon=1`: 1–72 retained eligible test rows. Each contains `timestamp` (target alias), actual, predicted, absolute error, full identity and its own prediction intervals. Gaps mean these are not necessarily consecutive hours.
- `GET /api/v1/forecast/explain?horizon=1&target_time=...`: single-feature reference sensitivity and global permutation importance; explicitly distinct from SHAP.
- `GET /api/v1/forecast/explain/shap?horizon=1&target_time=...`: expected output, selected prediction and all feature contributions from the same model/row; includes a non-negative floor contribution when needed. Baseline/unsupported explanations return 409. No target/model substitution is allowed.

## Traffic intelligence and alerts

- `GET /api/v1/intelligence/hourly-pattern`: observed weekday/hour cells (`weekday`, `hour`, `mean_volume`, `observations`).
- `GET /api/v1/intelligence/summary`: observed count, mean/median/p90 volume, peak/quietest hours and means, weekday/weekend and holiday means. These are full-source retrospective statistics.
- `GET /api/v1/intelligence/anomalies?limit=24&horizon=1&target_time=...`: flagged observations from recent eligible rows through selected issue time, with observed timestamp/volume, `normality_score`, optional `z_score`, method, severity and signals. Missing detector data returns 409.
- `GET /api/v1/intelligence/alerts?horizon=1&target_time=...`: selected-context volume and 95% interval-width alerts plus issue-time observed anomalies. Each includes `value_kind` (`forecast` or `observed`), context, timestamp, read state and advisory disclaimer. Optional `volume_threshold` and `uncertainty_width_threshold` query values override user preferences. Thresholds must be finite and non-negative/positive respectively.
- `GET /api/v1/intelligence/alerts/preferences`, `PUT` at the same path: signed-in user's volume/width preferences.
- `POST /api/v1/intelligence/alerts/acknowledge`: user-scoped acknowledgment of supplied `alert_ids`.

## Weather scenarios

`POST /api/v1/scenarios/weather` accepts `horizon`, `target_time`, optional `issue_time`/`model_version` for identity validation, optional name, and only these overrides:

| Field | Units | Accepted range |
| --- | --- | --- |
| temp | Kelvin | 180–330 |
| rain_1h | mm/hour | 0–300 |
| snow_1h | mm/hour | 0–100 |
| clouds_all | percent | 0–100 |

Rejects extra/non-finite fields. Baseline and simulated prediction use the same model/context with unchanged traffic/calendar. Returns context, baseline/scenario/difference in vehicles/hour, overrides, warnings, disclaimer and `saved`. Accepted numeric bounds are not training support: the response separately warns about measured-range extrapolation or invariant features. A baseline model may be unaffected by weather.

Authenticated saving requires configured scenario storage. `saved=false` with warnings reports unavailable/disabled persistence; the prediction can still be shown.

- `GET /api/v1/scenarios/recent?limit=10` (1–50): signed-in user's scenarios and original context; 401 without session.
- `PATCH /api/v1/scenarios/{id}`: rename an owned scenario.
- `DELETE /api/v1/scenarios/{id}`: delete an owned scenario.

Another user's ID is not readable, renameable or deletable. Legacy rows without recorded context return an empty context; the UI labels this and disables context-bound duplication.

## Grounded Copilot

- `GET /api/v1/copilot/status`: whether a server key is configured, provider, tool names and detail. Does not contact Gemini.
- `GET /api/v1/copilot/history`: signed-in user's persisted messages; 401 without session.
- `DELETE /api/v1/copilot/history`: clears only the signed-in user's history.
- `POST /api/v1/copilot/chat`: question, horizon, target time and optional issue/model identity. Response includes answer, tools used, evidence and context.

Eleven read-only tools: forecast, historical traffic, observed statistics, model comparison, sensitivity explanation, anomalies, period comparison, weather simulation, model health, saved scenarios and alerts. Tools inherit the server-selected context; the provider cannot specify a user ID. Saved scenarios retain their own original context.

The first provider round requires function calling; every accepted data answer requires successful backend evidence with matching context. Typed arguments are bounded, missing evidence/tool failures/context conflicts cannot become plausible success messages, and the server renders factual text from tool results rather than displaying unrestricted provider prose. Maximum four rounds/eight tool calls per answer; per-client throttling is 12 chat requests/minute backed by atomic database `rate_limits` storage (`AttemptLimiter`).

Missing key or unavailable provider/evidence returns 503. Stale client issue/model identity returns 409. Rate limiting returns 429. Dashboard forecasting does not depend on Copilot. As of 14 December 2026, live hosted Render requests succeed with grounded tool results (`HTTP 200`); backend tests also cover successful grounded transport and sanitized provider failure classification (`_classify_gemini_http_error`).

## Authentication

- `POST /api/v1/auth/register` (201): local user, scrypt password hashing, HttpOnly session cookie.
- `POST /api/v1/auth/login`: verifies credentials with throttling and issues session.
- `GET /api/v1/auth/me`: `{user: ...}` or `{user: null}`.
- `POST /api/v1/auth/logout`: removes session and clears cookie.

SQLite and PostgreSQL persistence, schema migrations, cross-account ownership isolation, and atomic rate limiting are verified locally and via hosted readiness probes; external email verification and password recovery remain out of scope.

## Northline multi-segment corridor analytics

Implemented in `api/northline.py` and `ml/northline/service.py`. Read-only routes exposing the 25-segment, 30-minute Northline historical corridor replay at horizons **30, 60, 90, and 120** minutes across five targets (`traffic_volume` in veh/30min, `avg_speed`, `travel_time`, `congestion_level`, `accident_risk`). Public upload and retraining stay outside the web API (`ml/northline/jobs.py` requires local owner opt-in). Missing local data/artifacts return HTTP 503 without leaking filesystem paths; invalid horizons/inputs return HTTP 422.

- `GET /api/v1/northline/summary`: segment directory, horizons, data-quality counts, mode, and time basis.
- `GET /api/v1/northline/forecast?road_id=NL-001&horizon=30&issue_time=...&model_family=classical`: forecast, intervals, actual (when retained), target identity (`target_time = issue_time + horizon`), resolved `analysis_context` (`model_family`, `model`, `model_version`), explicit `analysis_capabilities` (`explanation`, `scenario`, `monitoring`), and `fallback_used` / `sequence_fallback_reason` if `model_family=sequence` fell back.
- `GET /api/v1/northline/history?road_id=NL-001&limit=96`: 1–1000 historical half-hour rows for the selected segment.
- `GET /api/v1/northline/evaluation?horizon=30`: candidate metrics, validation/test splits, baseline comparisons, interval calibration/coverage, sequence benchmark, and per-segment breakdown.
- `GET /api/v1/northline/heatmap?start=...&end=...`: recorded congestion windows for a bounded range (maximum 7 days).
- `GET /api/v1/northline/comparison?start=...&end=...`: per-road recorded volume, speed, travel-time and incident-window summary (maximum 31 days).
- `GET /api/v1/northline/weather-analysis?start=...&end=...`: descriptive historical weather/traffic associations; no causal claim.
- `GET /api/v1/northline/sequences?horizon=30`: recurrent candidate metrics against the classical volume champion on the matching test cohort.
- `GET /api/v1/northline/export.csv?road_id=NL-001&start=...&end=...`: formula-safe recorded observations for selected roads/range (maximum 31 days).
- `GET /api/v1/northline/explanation?road_id=NL-001&horizon=30&issue_time=...&model_family=...&model=...&model_version=...&target_time=...`: TreeSHAP feature contributions bound to validated `analysis_context`; rejects stale/mismatched identities with HTTP `409` and returns `available: false` when sequence mode is active.
- `GET /api/v1/northline/monitoring?road_id=NL-001&horizon=30&as_of=...&model_family=...&model=...&model_version=...&target_time=...`: strictly chronological as-of replay window metrics bound to validated classical `analysis_context` (`available: false` in sequence mode, HTTP `409` on mismatch).
- `GET /api/v1/northline/scenario?road_id=NL-001&horizon=30&issue_time=...&temperature=25&rainfall=5&visibility=1000&model_family=...&model=...&model_version=...&target_time=...`: bounded counterfactual weather override (`temperature` -60..60 °C, `rainfall` 0..300 mm, `visibility` 0..100000 m, optional `weather_condition` in `clear|cloudy|rain|fog`) that recomputes derived flags/interactions (`rain_flag`, `low_visibility`, `rain_x_vc`, `rain_x_hcv`, `low_vis_x_peak`) while holding non-weather features fixed; bound to validated classical `analysis_context` (`available: false` in sequence mode, HTTP `409` on mismatch).
