# FlowCast

FlowCast is an explainable AI traffic forecasting and interactive 3D decision-support platform built for an Intermo internship project. Using the historical UCI Metro Interstate Traffic Volume dataset (I-94 Westbound ATR 301, 2012–2018), FlowCast forecasts traffic volume across `+1h`, `+3h`, `+6h`, `+12h`, and `+24h` horizons with calibrated CQR uncertainty intervals, TreeSHAP explainability, diagnostics, anomaly detection, and grounded backend AI tooling. Alongside it, a separate local **Northline Corridor** extension evaluates 25 road segments (`+30m` to `+120m`) across five targets and a 12-view Streamlit companion.

## Key Capabilities

- **Multi-horizon UCI forecasting (`0.6.0-h{1..24}`)**: Compares Persistence, Weekly Seasonal (`target - 168h`), Linear Regression, Ridge, bounded Random Forest, HistGradientBoosting, and optional LightGBM challengers across purged chronological Train / Validation / Calibration / Test splits (`MAE`, `RMSE`, `MSE`, `R²`, `WAPE`, latency, and artifact size).
- **Uncertainty quantification (CQR + Residual Conformal)**: Active Conformalized Quantile Regression (`cqr_intervals` across `80%`, `90%`, `95%`) floored at `0 veh/h`, with explicit method labeling (`CQR` vs legacy `Residual conformal`), consistent overview/system-health metadata, and separate per-method subgroup coverage audits.
- **Explainable AI (`SHAP` + sensitivity)**: Additive `shap.TreeExplainer` attributions, expected-vs-predicted floor decompositions, permutation importance, and single-feature sensitivity checks (`Explain this forecast`).
- **Diagnostics, telemetry & alerts**: Diurnal hourly/regime/holiday slices, `historical_replay` PSI / Z-shift drift monitoring, Open-Meteo `UTC` weather telemetry (`>= request instant` up to `+6h`), Isolation Forest anomalies, and persistent alert thresholds.
- **Counterfactual weather simulator**: Interactive sliders (`temp`, `rain_1h`, `snow_1h`, `clouds_all`) with training-range extrapolation warnings and user-owned scenario CRUD preserving original model identities.
- **Interactive 3D spatial view**: Lazy-loaded MapLibre GL corridor map with 2D/isometric 3D camera, simulated volume-driven vehicle motion (`reducedMotion`-aware), WebGL fallback, fullscreen toggle, and replay sync.
- **Grounded AI Copilot**: Read-only 15-tool Gemini REST API router (`x-goog-api-key` header auth) covering 11 UCI I-94 tools plus 4 strictly separated Northline tools with bounded arguments, server-rendered factual evidence, and sanitized failure classification (`HTTP 503` when disabled or denied).

See [ARCHITECTURE.md](ARCHITECTURE.md), [MODEL_CARD.md](MODEL_CARD.md), [MENTOR_REVIEW_REPORT.md](MENTOR_REVIEW_REPORT.md), and [DEVELOPMENT_STATE.md](DEVELOPMENT_STATE.md) for current scope and limitations.

## Local Setup & Portable Execution

Requirements: Python 3.11+ and Node.js 22+. From a fresh checkout, prepare the environment and public UCI artifacts:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m ml.download_data
python scripts/install_model_bundle.py \
  --url https://github.com/negiaryan19/flowcast/releases/download/models-v0.6.0/flowcast-models-v0.6.0.clean.tar.gz \
  --sha256 70e3f4d560877c185091566ab020df849b5ee21dd2cb0fc30e2675c907031027 \
  --destination .
npm ci --prefix frontend
```

To retrain instead of installing the bundle, run `python -m ml.train` after downloading the UCI data. Northline additionally requires the private supplied CSVs and `requirements-northline.txt`; see its section below. Activate `.venv` in each terminal that runs Python.

Choose a free API port and verify its identity before opening the UI:

```bash
export FLOWCAST_API_PORT=8010
FLOWCAST_DISABLE_DOTENV=true DATABASE_URL= \
FLOWCAST_AUTH_DB=/tmp/flowcast-local.sqlite3 FLOWCAST_LOG_SCENARIOS=true \
FLOWCAST_COOKIE_SECURE=false FLOWCAST_COOKIE_SAMESITE=strict \
FLOWCAST_ALLOW_ORIGINS=http://localhost:5173 \
python -m uvicorn api.main:app --host 127.0.0.1 --port "${FLOWCAST_API_PORT}"

curl -sf "http://127.0.0.1:${FLOWCAST_API_PORT}/health/ready"
```

In another terminal:

```bash
cd frontend
VITE_API_URL="http://localhost:${FLOWCAST_API_PORT:-8010}" \
  npm run dev -- --host localhost --port 5173 --strictPort
```

See [docs/MENTOR_DEMO_GUIDE.md](docs/MENTOR_DEMO_GUIDE.md) for the offline demo script (works without any Gemini key).

## Verification

```bash
uv lock --check
ruff check api ml tests dashboard scripts notebooks
FLOWCAST_DISABLE_DOTENV=true DATABASE_URL= FLOWCAST_VERIFY_ARTIFACTS=true FLOWCAST_VERIFY_NORTHLINE=true \
  pytest --ignore=tests/test_postgres_integration.py -ra
cd frontend
npm audit --audit-level=high
npm run format:check
npm run check
npm run test:config
npm run build
npm run check:bundle
FLOWCAST_VERIFY_NORTHLINE=true npm run test:e2e
```

See [docs/TESTING.md](docs/TESTING.md) for exact final test counts, disposable PostgreSQL 17 integration commands, cross-browser Playwright, and Docker container smoke verification.

## Data Source & Measured Results

The UCI benchmark uses [Metro Interstate Traffic Volume](https://archive.ics.uci.edu/dataset/492/metro+interstate+traffic+volume) (John Hogue / UCI ML Repository, CC BY 4.0) covering 2012–2018 hourly I-94 westbound volume in Minneapolis–St Paul. It does not represent live highway sensor streams.

Random Forest (`0.6.0-h{1..24}`) wins validation MAE at all five horizons:
- Held-out MAE: **135.71 / 172.52 / 189.48 / 205.66 / 204.59 veh/h** (`+1h/+3h/+6h/+12h/+24h`)
- `+1h` RMSE **208.65**, WAPE **4.04%**, `R²` **0.9889**
- Active CQR `90%` empirical coverage / mean width: **91.96% / 754.45 veh/h** at `+1h` (`91.94%–93.36%` across horizons) vs legacy residual `94.69% / 770.23 veh/h`

Public hosting: Vercel frontend ([flowcast-traffic-operations.vercel.app](https://flowcast-traffic-operations.vercel.app)) and Render API ([flowcast-api-5afd.onrender.com](https://flowcast-api-5afd.onrender.com)). Live Render currently serves commit `21deb2f` with PostgreSQL readiness, live grounded Gemini Copilot (`HTTP 200`), and the `models-v0.5.0` residual bundle (`0.5.0-h{1..24}`); the `0.6.0` CQR bundle and `codex/final-submission` fixes are staged for release.

## Northline Corridor Extension (Local / Private Handover)

Evaluated separately on 25 corridor segments (`traffic_sensor_log.csv`, `weather_observations.csv`, `calendar_events.csv`) across `+30/+60/+90/+120` min (`northline-1-h{30,60,90,120}` and `-seq`), bound strictly to resolved model identity (`analysis_context` + `analysis_capabilities`) in [api/northline.py](api/northline.py) and [Northline.tsx](frontend/src/components/Northline.tsx):

- **Volume accuracy (Met)**: `9.56%–10.52%` MAPE (`<= 12%` PRD target); `0.35–1.41 s` inference (`<= 30 s` target).
- **Deep sequence superiority (Met)**: **20/20** from-scratch PyTorch sequence models (`LSTM`, `GRU`, `BiLSTM`, `MultiTaskLSTM`, causal `TCN`) beat classical `HistGradientBoosting` RMSE (`56.83–59.05` vs `59.94–63.77`). Sequence mode explicitly disables classical-only SHAP, scenarios, and monitoring rather than misattributing them.
- **Unmet required ML thresholds**: Congestion macro-F1 (`0.759–0.769` test vs `>= 0.80`) and accident-risk ROC-AUC (`0.543–0.597` test vs `>= 0.75`, ~0.84%–1.08% base rate) remain **open unmet targets** confirmed by a bounded validation study ([evaluate_northline_candidates.py](scripts/evaluate_northline_candidates.py)). Raw Northline CSVs and artifacts stay local (`HTTP 503` in public cloud builds).

```bash
python -m pip install -r requirements-northline.txt
python scripts/reproduce_northline.py --source /path/to/supplied-folder
streamlit run dashboard/northline.py
```

## Project Documents

- [Architecture](ARCHITECTURE.md)
- [Model Card (UCI)](MODEL_CARD.md)
- [Development State](DEVELOPMENT_STATE.md)
- [Mentor Review Report](MENTOR_REVIEW_REPORT.md)
- [Testing Guide](docs/TESTING.md)
- [Deployment Guide](docs/DEPLOYMENT.md)
- [API Reference](docs/API.md)
- [Security Policy](SECURITY.md)
- [Final Presentation Outline](docs/FINAL_SUBMISSION_PRESENTATION.md)
- [Mentor Demo Guide](docs/MENTOR_DEMO_GUIDE.md)
- [Manual Tasks](docs/MANUAL_TASKS.md)
- [Northline Requirements](docs/NORTHLINE_REQUIREMENTS.md) & [Northline Evaluation](docs/NORTHLINE_EVALUATION.md)

## Preview

![FlowCast login](docs/screenshots/login.jpg)

![FlowCast dashboard](docs/screenshots/dashboard.jpg)
