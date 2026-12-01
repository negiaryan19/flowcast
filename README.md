# FlowCast

FlowCast is an explainable AI traffic forecasting and interactive 3D decision-support platform built for an Intermo internship project (23 November – 23 December 2026). Using the historical UCI Metro Interstate Traffic Volume dataset (I-94 Westbound ATR 301, 2012–2018), FlowCast forecasts traffic volume across `+1h`, `+3h`, `+6h`, `+12h`, and `+24h` horizons with calibrated uncertainty, explainability, diagnostics, anomaly detection, and grounded backend AI tooling.

## Key Capabilities (V2)

- **Multi-horizon forecasting & benchmarking**: Compares Persistence, Weekly Seasonal (`t - 168h`), Linear Regression, Ridge, bounded Random Forest, and HistGradientBoosting across chronological Train / Validation / Held-out Test splits (`MAE`, `RMSE`, `MSE`, `R²`, `WAPE`, training time, inference latency, and artifact size).
- **Uncertainty quantification**: Split-conformal `80%`, `90%`, and `95%` prediction intervals floored at `0 veh/h`, displayed numerically and visually in `TrafficChart`.
- **Explainable AI (`SHAP` + sensitivity)**: Fast `shap.TreeExplainer` additive attributions with human-readable association summaries, baseline-vs-final decompositions, permutation importance, and single-feature sensitivity checks (`Explain this forecast`).
- **Model diagnostics & system health**: Diurnal hourly error distributions, volume-regime and holiday slices, worst test cases, and `historical_replay` PSI / Z-shift drift monitoring.
- **Traffic intelligence, anomalies & advisory alerts**: Weekday/hour observed heatmaps, Isolation Forest + trailing Z-score anomaly detection, and user-persisted advisory alert thresholds and acknowledgments.
- **Counterfactual weather simulator**: Interactive sliders for temperature, rainfall, snowfall, and cloud cover with historical out-of-distribution warnings and authenticated scenario CRUD (`label`, `rename`, `duplicate`, `delete`, CSV export).
- **Interactive 3D spatial view**: MapLibre GL corridor map with 2D/isometric 3D camera, simulated volume-driven vehicle motion (`reducedMotion`-aware), fullscreen toggle, and forecast replay.
- **Grounded AI Copilot**: Read-only 9-tool Gemini REST API function-calling assistant (`GEMINI_API_KEY` server key required; fails cleanly with HTTP `503` when disabled).

Congestion, travel-time, accident-risk, and live-city claims require additional matching datasets. See [the model card](MODEL_CARD.md), [mentor report](MENTOR_REVIEW_REPORT.md), and [roadmap](ROADMAP.md) for scope details.

## Local setup

Requirements: Python 3.11+ and Node.js 22+.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m ml.download_data
python -m ml.train
uvicorn api.main:app --reload --port 8000
```

In another terminal:

```bash
cd frontend
npm install
npm run dev
```

API docs are available at `http://localhost:8000/docs` and the UI at `http://localhost:5173`.

## Authentication, PostgreSQL & Deployment

- Choose **Explore demo workspace** for public historical exploration, or create a local account (`scrypt` hashed passwords + SHA-256 `HttpOnly` session cookies).
- By default, state persists to `artifacts/accounts.sqlite3` (`FLOWCAST_AUTH_DB`). Set `FLOWCAST_LOG_SCENARIOS=true` to persist signed-in scenarios in SQLite, or set `DATABASE_URL` in `.env` to use managed PostgreSQL / Supabase (auto-applies [db/schema.sql](db/schema.sql) with `sslmode=require`).
- Copy [.env.example](.env.example) for environment options (`FLOWCAST_ALLOW_ORIGINS`, `FLOWCAST_COOKIE_SECURE`, `FLOWCAST_COOKIE_SAMESITE`, `GEMINI_API_KEY`). See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for Vercel + backend container hosting details.

## Verification

```bash
ruff check api ml tests utils
pytest
cd frontend
npm audit --audit-level=high
npm run format:check
npm run check
npm run build
npm run test:e2e
```

See [docs/TESTING.md](docs/TESTING.md) for suite details.

## Data source & Measured Results

The project uses [Metro Interstate Traffic Volume](https://archive.ics.uci.edu/dataset/492/metro+interstate+traffic+volume) (John Hogue / UCI ML Repository, CC BY 4.0) covering 2012–2018 hourly I-94 westbound volume in Minneapolis–St Paul. It does not represent live traffic feeds.

On the held-out April–September 2018 test split (reproducible via `python -m ml.train`):

- **+1h Champion (`HistGradientBoostingRegressor`)**: Test MAE **136.95 veh/h**, RMSE **206.83 veh/h**, R² **0.989**, WAPE **4.08%**, 90% interval coverage **94.36%** (weekly baseline MAE **297.79 veh/h**), artifact size **591.91 KB**.
- **Multi-horizon Test MAE (`RandomForestRegressor`)**: **172.60** (`+3h`), **189.40** (`+6h`), **205.52** (`+12h`), and **204.58** (`+24h`) veh/h across ~5.4–6.0 MB compressed artifacts. See [MODEL_CARD.md](MODEL_CARD.md) for full benchmarks.

## Project documents

- [Model Card](MODEL_CARD.md)
- [Security Policy](SECURITY.md)
- [API Reference](docs/API.md)
- [Testing Guide](docs/TESTING.md)
- [Deployment Guide](docs/DEPLOYMENT.md)
- [Changelog](CHANGELOG.md)
- [Development State](DEVELOPMENT_STATE.md)
- [Mentor review report](MENTOR_REVIEW_REPORT.md)
- [One-month roadmap](ROADMAP.md)
- [Dataset card](docs/DATASET.md)
- [Manual tasks for the project owner](docs/MANUAL_TASKS.md)
- [Mentor demo guide](docs/MENTOR_DEMO_GUIDE.md)

## Preview

![FlowCast login](docs/screenshots/login.jpg)

![FlowCast dashboard](docs/screenshots/dashboard.jpg)
