# FlowCast mentor demonstration

Verified 7 December 2026 IST. Allow seven minutes. Read [the mentor report](../MENTOR_REVIEW_REPORT.md) for metrics and limitations.

## Start safely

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

## Five-minute walkthrough

1. **Frame the project (30 seconds).** “FlowCast forecasts hourly traffic volume for the recorded I-94 westbound ATR 301 corridor. The dataset ends in 2018. The map is geographical; animated vehicles are simulated, and road colors do not measure congestion.”
2. **Show a forecast (60 seconds).** On Overview change horizon to +3h or +24h. Move the historical replay slider to an earlier row. Show issue time, target time, model version, forecast, observed volume and retrospective absolute error. Switch 80/90/95% prediction intervals; distinguish interval level from empirical test coverage.
3. **Explain and evaluate (60 seconds).** Open SHAP for that row. Expected output plus contributions explains the selected model prediction. Switch to Sensitivity and explain its different meaning. In Model lab show that validation chose Random Forest, while test measures final error. +1h MAE is 135.71 and RMSE 208.65 vehicles/hour; weekly seasonal test MAE is 297.79.
4. **Run a scenario (60 seconds).** Change rainfall and run the weather scenario. Read baseline, simulated volume and estimated difference in vehicles/hour. These are changed-input model estimates, not causal weather effects. Sign in/create a local account to save, rename and export scenarios; their original forecast identity is retained.
5. **Show safeguards (60 seconds).** Show observed anomaly timestamps and forecast advisory alerts. In System health point to the as-of monitoring window, counts and pending labels. Its errors exclude observations later than the selected issue time. Whole-test drift is separately retrospective.
6. **Show the Northline extension (90 seconds).** Open **Northline corridor**. Change the 30/60/90/120-minute horizon, then show the recorded congestion heatmap, road comparison, champion scoreboard, interval calibration, weather associations and formula-safe exports. Explain that these are historical assignment observations across 25 segments; source timezone/provenance remain unconfirmed and no live sensor feed is connected.
7. **Copilot and scope (30 seconds).** The production request reaches Gemini via the `x-goog-api-key` header but currently receives HTTP `403`; Copilot shows a clear permission fallback while the rest of the dashboard works. Tool-grounded answers across 15 tools (11 UCI I-94 + 4 separated Northline tools) and wrong-context failures are covered by automated tests using mocked provider transport; a successful live completion remains outstanding. Distinguish the UCI volume-only benchmark from the Northline historical multi-output extension and do not claim either is live traffic.

## Submission evidence

Show `MODEL_CARD.md`, `docs/NORTHLINE_MODEL_CARDS.md`, `docs/NORTHLINE_TECHNICAL_REPORT.md`, and the verified **202 collected backend (199 non-PostgreSQL passes locally + 3 PostgreSQL CI checks) / 69 cross-browser Playwright workflow runs (`Chrome`, `Firefox`, `WebKit`)** results. CSV history includes issue time, target time, horizon, model version, actual, forecast and error. Do not show old screenshots or old Gradient Boosting metrics as current results.

Request mentor agreement on the historical volume scope, geography and report format. The public deployment demonstrates the UCI historical workflow; Northline stays local because its source data and artifacts are not redistributed.
