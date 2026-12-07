# FlowCast

FlowCast is an explainable AI traffic forecasting and interactive 3D decision-support platform built for an Intermo internship project (23 November – 23 December 2026). Using the historical UCI Metro Interstate Traffic Volume dataset (I-94 Westbound ATR 301, 2012–2018), FlowCast forecasts traffic volume across `+1h`, `+3h`, `+6h`, `+12h`, and `+24h` horizons with calibrated uncertainty, explainability, diagnostics, anomaly detection, and grounded backend AI tooling.

## Key Capabilities (V2)

- **Multi-horizon forecasting & benchmarking**: Compares Persistence, Weekly Seasonal (`target - 168h`), Linear Regression, Ridge, bounded Random Forest, and HistGradientBoosting across chronological Train / Model-selection Validation / Calibration / Held-out Test splits (`MAE`, `RMSE`, `MSE`, `R²`, `WAPE`, training time, inference latency, and artifact size).
- **Uncertainty quantification**: Split-conformal `80%`, `90%`, and `95%` prediction intervals floored at `0 veh/h`, displayed numerically and visually in `TrafficChart`.
- **Explainable AI (`SHAP` + sensitivity)**: Fast `shap.TreeExplainer` additive attributions with human-readable association summaries, baseline-vs-final decompositions, permutation importance, and single-feature sensitivity checks (`Explain this forecast`).
- **Model diagnostics & system health**: Diurnal hourly error distributions, volume-regime and holiday slices, worst test cases, and `historical_replay` PSI / Z-shift drift monitoring.
- **Traffic intelligence, anomalies & advisory alerts**: Weekday/hour observed heatmaps, Isolation Forest + trailing Z-score anomaly detection, and user-persisted advisory alert thresholds and acknowledgments.
- **Counterfactual weather simulator**: Interactive sliders for temperature, rainfall, snowfall, and cloud cover with historical out-of-distribution warnings and authenticated scenario CRUD (`label`, `rename`, `duplicate`, `delete`, CSV export).
- **Interactive 3D spatial view**: MapLibre GL corridor map with 2D/isometric 3D camera, simulated volume-driven vehicle motion (`reducedMotion`-aware), fullscreen toggle, and forecast replay.
- **Grounded AI Copilot**: Read-only 15-tool Gemini REST API router (`x-goog-api-key` header auth) covering 11 UCI I-94 tools plus 4 strictly separated Northline corridor tools with graceful local-only unavailable fallback, bounded arguments, and server-rendered factual answers (`GEMINI_API_KEY` server key required; fails cleanly with HTTP `503` when disabled or denied by the provider).

Congestion, travel-time, accident-risk, and live-city claims require additional matching datasets. See [the model card](MODEL_CARD.md), [mentor report](MENTOR_REVIEW_REPORT.md), and [roadmap](ROADMAP.md) for scope details.

## Local setup

Requirements: Python 3.11+ and Node.js 22+. The current installed environment is already trained and verified; use [the local mentor demo commands](docs/MENTOR_DEMO_GUIDE.md) to run with isolated SQLite and external providers disabled. The setup below is for a fresh environment.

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
ruff check api ml tests dashboard scripts
FLOWCAST_DISABLE_DOTENV=true DATABASE_URL= FLOWCAST_VERIFY_ARTIFACTS=true python -m pytest tests -ra
cd frontend
npm audit --audit-level=high
npm run format:check
npm run check
npm run test:config
npm run build
npm run test:e2e
```

See [docs/TESTING.md](docs/TESTING.md) for suite details, PostgreSQL 17 integration test setup (`FLOWCAST_TEST_DATABASE_URL`), and clean-context Docker verification.

## Data source & Measured Results

The project uses [Metro Interstate Traffic Volume](https://archive.ics.uci.edu/dataset/492/metro+interstate+traffic+volume) (John Hogue / UCI ML Repository, CC BY 4.0) covering 2012–2018 hourly I-94 westbound volume in Minneapolis–St Paul. It does not represent live traffic feeds.

All five artifacts were retrained using strict target-availability purging and separate calibration. Random Forest won validation at each horizon. Held-out MAE is **135.71 / 172.52 / 189.48 / 205.66 / 204.59 vehicles/hour** for +1h/+3h/+6h/+12h/+24h. +1h RMSE is **208.65**, WAPE **4.04%**, and empirical 90% interval coverage **94.69%**. Coverage is not an accuracy score.

See [MODEL_CARD.md](MODEL_CARD.md) for UCI V2 metrics, baselines, target-timestamp diagnostics, and subgroup interval coverage, [the evaluation snapshot](docs/evaluation-2026-12-02.json) for exact split/count/version evidence, and [the mentor report](MENTOR_REVIEW_REPORT.md) for UCI readiness verification.

The public UCI demonstration is deployed at [flowcast-traffic-operations.vercel.app](https://flowcast-traffic-operations.vercel.app) with its API on [Render](https://flowcast-api-5afd.onrender.com). As of 7 December 2026, Render serves the live `main` UCI API (`0.5.0` models + PostgreSQL ready; `GEMINI_API_KEY` still returns upstream HTTP `403`), whereas the public Vercel UI remains on a pre-PR-#24 bundle until redeployed and synchronized with `fix/production-stabilization`. Northline source data and generated artifacts remain local and intentionally excluded from public builds.

## Northline Corridor Extension (30–120 min multi-segment + Streamlit)

Alongside the hourly I-94 benchmark, FlowCast integrates the 25-segment Northline Corridor assignment pipeline (`traffic_sensor_log.csv`, `weather_observations.csv`, `calendar_events.csv`) without modifying source files or UCI models:

- **Cleaning & causal features**: [ml/northline/data.py](ml/northline/data.py) and [ml/northline/features.py](ml/northline/features.py) deduplicate 1,767 records, log physically invalid fields to `rejected.csv`, keep 4,499 missing windows un-imputed across a 181,200-row half-hour grid, join hour-end weather (`100%` key coverage) and calendar flags, and purge overlapping partition targets.
- **Models & sequence benchmark**: [ml/northline/train.py](ml/northline/train.py), [ml/northline/tuning.py](ml/northline/tuning.py), [ml/northline/estimators.py](ml/northline/estimators.py), and [ml/northline/sequence.py](ml/northline/sequence.py) benchmark 5 targets (`traffic_volume`, `avg_speed`, `travel_time`, `congestion_level`, `accident_risk`) using 2-fold purged expanding CV inside `train` (including ordinal congestion and training-only undersampled risk bagging) plus PyTorch `LSTM`/`GRU`/`BiLSTM`/`MultiTaskLSTM`/`TCN` trained from scratch with deterministic batch shuffling.
- **Serving & UI**: [api/northline.py](api/northline.py) routes, React `Northline corridor` view ([frontend/src/components/Northline.tsx](frontend/src/components/Northline.tsx), direct `/northline` routing and 503 gating), EDA notebook ([notebooks/01_northline_eda.ipynb](notebooks/01_northline_eda.ipynb)), and the 12-view Streamlit app ([dashboard/northline.py](dashboard/northline.py)).
- **Traceability & honest results**: See [docs/NORTHLINE_REQUIREMENTS.md](docs/NORTHLINE_REQUIREMENTS.md) and [docs/NORTHLINE_EVALUATION.md](docs/NORTHLINE_EVALUATION.md) for measured performance (`9.56%–10.52%` volume MAPE `<= 12%`, `0.35–1.41s` inference, `20/20` deep sequence models outperforming classical baselines at `56.83–59.05` RMSE vs `59.94–63.77`, and dataset-limited unmet macro-F1 `0.759–0.769 < 0.80` and rare-event risk ROC-AUC `0.543–0.597 < 0.75` targets).

```bash
python -m pip install -r requirements-northline.txt
python scripts/reproduce_northline.py --source /path/to/supplied-folder
streamlit run dashboard/northline.py
```

The reproduction command keeps the supplied CSVs, processed data and model
artifacts local and ignored by Git. It validates and prepares the three source
tables, retrains the four classical horizons and sequence benchmarks, then
regenerates evaluation plots and reports. It is intentionally a full, long
running rebuild; launching the existing demo does not require it.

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
