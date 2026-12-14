# FlowCast Architecture

FlowCast is an explainable AI traffic forecasting and decision-support platform built with FastAPI, React + TypeScript + Vite, lazy-loaded MapLibre GL, PostgreSQL/SQLite persistence, and a local 12-view Streamlit analytics companion.

## System Topology

```mermaid
flowchart LR
  UCI[UCI I-94 2012-2018 Hourly CSV] --> UPIPE[Causal Features + Chronological Purged Splits]
  UPIPE --> UTRAIN[Offline Training: RF Champions + Quantile CQR + Optional LightGBM]
  UTRAIN --> UART[Versioned UCI Bundle 0.6.0-h1..24]

  NL[Private Northline 25-Segment CSVs] --> NPIPE[Half-Hour Grid + Rejected Log + Causal Features]
  NPIPE --> NCLASS[Classical Multi-Target Models]
  NPIPE --> NSEQ[PyTorch LSTM / GRU / BiLSTM / MultiTaskLSTM / Causal TCN]
  NCLASS --> NART[Local Northline Artifacts northline-1-h30..120]
  NSEQ --> NART

  UART --> API[FastAPI Backend: api/main.py]
  NART --> NSERV[Shared Northline Service: ml/northline/service.py]
  NSERV --> API
  NSERV --> ST[Local Streamlit App: dashboard/northline.py]

  API --> WEB[React + Vite Dashboard on Vercel]
  WEB --> MAP[Lazy MapLibre GL 3D Spatial View]
  API --> DB[(SQLite Local / PostgreSQL Hosted)]
  API --> COP[Grounded 15-Tool Router: api/copilot.py]
  COP <--> GEM[Gemini REST API via x-goog-api-key]
  OM[Open-Meteo UTC Forecast Feed] --> API
```

## Two Strictly Separated Modeling Pipelines

1. **Public UCI I-94 Hourly Benchmark (`+1h, +3h, +6h, +12h, +24h`)**:
   - **Data & leakage control**: Reindexed hourly wall-clock records (2012-10-02 to 2018-09-30) with strictly causal issue-time lags/weather (`<= 3h` past-only weather ffill) and chronological 70% train / 7.5% validation / 7.5% calibration / 15% test splits purged across boundaries (`max target < next issue min`).
   - **Models & uncertainty**: Validation-selected `random_forest` champions plus `HistGradientBoostingRegressor` quantile models (P02.5–P97.5) calibrated with **Conformalized Quantile Regression (CQR)** alongside legacy symmetric residual conformal bands (`ml/intervals.py`). Optional `lightgbm` challengers run when installed.
   - **Serving & XAI**: `ml/forecast.py` binds every prediction to one canonical identity (`issue_time`, `target_time`, `horizon_hours`, `model_version`). `TreeSHAP` (`ml/shap_explain.py`), sensitivity (`ml/explain.py`), Isolation Forest anomalies (`ml/anomaly.py`), counterfactual weather scenarios (`ml/scenarios.py`), and `historical_replay` monitoring (`ml/diagnostics.py`) share that context.

2. **Local / Private Northline Multi-Segment Corridor (`+30, +60, +90, +120 min`)**:
   - **Data & causal grid**: `ml/northline/data.py` and `ml/northline/features.py` merge sensor logs, hour-end weather, and calendar flags into a 181,200-row segment × half-hour grid preserving `4,499` missing windows and auditing rejections in `rejected.csv`.
   - **Targets & architectures**: Predicts 5 targets (`traffic_volume`, `avg_speed`, derived `travel_time`, ordinal `congestion_level`, Platt-calibrated `accident_risk`) across 25 segments (`NL-001`–`NL-025`), plus PyTorch sequence models (`ml/northline/sequence.py`).
   - **Model-context binding**: `ml/northline/service.py` and `api/northline.py` expose explicit `analysis_context` and `analysis_capabilities`. Classical volume predictions support TreeSHAP, weather counterfactuals, and error monitoring; deep sequence predictions explicitly advertise unsupported analyses (`available: false` or disabled UI actions) and reject mismatched identities with HTTP `409`.
   - **Cloud boundary**: Raw CSVs and local artifacts stay excluded from Git, Docker images, and Render; hosted `/api/v1/northline/*` routes fail closed with HTTP `503`.

## Storage, Security & AI Grounding

- **Persistence**: [db/schema.sql](db/schema.sql) defines `users`, `sessions`, `scenario_logs`, `alert_preferences`, and `copilot_messages`. Local development defaults to SQLite; production uses managed PostgreSQL (`sslmode=require`, `FLOWCAST_AUTO_MIGRATE=false`). Saved scenarios retain their original forecast context across model releases.
- **Auth & transport**: `scrypt` per-user salted password hashes, SHA-256 hashed `HttpOnly` session tokens, pre-body `Origin` validation across mutating routes (`OriginProtectedRoute`), strict CORS, security response headers, and `FLOWCAST_TRUSTED_PROXIES`-aware `X-Forwarded-For` database-backed rate limiting (`api/rate_limit.py`).
- **AI Copilot (`api/copilot.py`)**: 15 read-only schema-validated tools (11 UCI + 4 Northline) calling Gemini over `x-goog-api-key` headers. Answers require executed backend evidence matching the active forecast context; provider failures degrade cleanly with sanitized HTTP `503` guidance while leaving the dashboard functional.

## External Telemetry & Experimental Prototypes

- **Live external weather feed (`ml/ingestion/weather.py`)**: Queries Open-Meteo in UTC (`timeformat=unixtime`), anchors target selection at `>= request instant` up to `+6h`, caches responses for 10 minutes with explicit `fetched_at` and timezone metadata, and reports `unavailable` on empty or failed responses. It does not feed target-hour weather into historical replay predictions.
- **Map simulation & experimental modules**: 3D MapLibre vehicles (`TrafficMap.tsx`) animate volume-derived flows rather than GPS trajectories. Traffic feed adapters (`MnDOT IRIS`, `TomTom`, `LiveEvaluationStore` in `ml/ingestion/traffic.py`) and the coordinate-proximity Graph WaveNet module (`ml/northline/graph.py`) remain verified prototypes and are not continuous production feeds or trained serving models.
