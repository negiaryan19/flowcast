# FlowCast Mentor Demonstration & Timed Script

Updated 14 December 2026. Target duration: **6–7 minutes**. Core historical demonstration works **without any Gemini API key**. Read [MODEL_CARD.md](../MODEL_CARD.md) and [MENTOR_REVIEW_REPORT.md](../MENTOR_REVIEW_REPORT.md) for measured metrics and scope limits.

## 1. Safe Local Startup (Configurable Port + Identity Check)

Complete the [fresh-checkout setup](../README.md#local-setup--portable-execution) first and activate its virtual environment.

Never assume localhost port `8000` belongs to FlowCast if another process is running on the machine. Export an explicit port (e.g., `8010`), isolate `.env`/SQLite, and verify `/health/ready` before opening the UI:

```bash
export FLOWCAST_API_PORT=8010
FLOWCAST_DISABLE_DOTENV=true DATABASE_URL= GEMINI_API_KEY= \
FLOWCAST_AUTH_DB=/tmp/flowcast-mentor-demo.sqlite3 FLOWCAST_LOG_SCENARIOS=true \
FLOWCAST_COOKIE_SECURE=false FLOWCAST_COOKIE_SAMESITE=strict \
FLOWCAST_ALLOW_ORIGINS=http://localhost:5173 \
python -m uvicorn api.main:app \
  --host 127.0.0.1 --port "${FLOWCAST_API_PORT}"
```

Verify the API responds cleanly and identifies FlowCast:

```bash
curl -sf "http://127.0.0.1:${FLOWCAST_API_PORT}/health/ready" | python3 -m json.tool
```

Confirm `"status": "ready"`, `"build.service_version": "0.4.0"`, and `"models"` `1, 3, 6, 12, 24` (`0.6.0-h{1..24}`). (Optional: pass `FLOWCAST_DISABLE_DOTENV=false` without clearing `GEMINI_API_KEY` if you want local `.env` Copilot enabled.)

Start the React frontend in a second terminal:

```bash
cd frontend
VITE_API_URL="http://localhost:${FLOWCAST_API_PORT:-8010}" \
  npm run dev -- --host localhost --port 5173 --strictPort
```

Open `http://localhost:5173` and click **Explore demo workspace** for read-only exploration. Register or sign in before demonstrating scenario saving, renaming, or user-scoped CSV export. Swagger API docs are at `http://127.0.0.1:${FLOWCAST_API_PORT}/docs`.

*(Optional local Streamlit companion)*:

```bash
python -m streamlit run dashboard/northline.py --server.port 8501
```

---

## 2. Timed Mentor Walkthrough (7 Minutes)

- **0:00–0:45 · Scope & Architecture:** Frame FlowCast as two separated historical pipelines: UCI I-94 westbound ATR 301 hourly volume (`2012–2018`, public UI/API) and the 25-segment Northline multi-output corridor (`Jan–May 2025`, local private workspace). Clarify that 3D MapLibre vehicles visualize predicted volume rather than live GPS trajectories.
- **0:45–2:00 · Multi-Horizon UCI Forecast & Active CQR Uncertainty:** On **Overview**, switch horizon (`+1h`, `+3h`, `+24h`) and drag historical replay. Point to `issue_time`, `target_time`, `model_version` (`0.6.0-h*`), observed volume, and retrospective error. Switch `80% / 90% / 95%` intervals and note that CQR tightens `+1h` 90% width (`754.45 veh/h`, `91.96%` coverage) compared to legacy residual conformal (`770.23 veh/h`, `94.69%`).
- **2:00–3:15 · Explainability & Diagnostics (`Model lab`):** Open SHAP on the exact selected row (additive expected + contributions = prediction) alongside permutation sensitivity (separate causal disclaimer). Show validation-selected Random Forest vs baselines (`135.71 veh/h` test MAE vs `297.79` weekly seasonal at `+1h`, `WAPE 4.04%`), optional LightGBM benchmark (`~217 KB`), and CQR subgroup coverage transparency (`86.32%` peak weekday vs `93.64%` night at `+1h` 90%).
- **3:15–4:15 · Counterfactual Weather Simulator & System Health:** Override rainfall/temperature in Weather Scenario (`baseline`, `simulated`, `difference`, measured training-range extrapolation warning, user-scoped save/rename/CSV export). Switch to **System health** and distinguish historical replay drift timestamps from live Open-Meteo `UTC` weather telemetry timestamps and separate Copilot `configured` vs verified status.
- **4:15–5:45 · Northline Corridor & Model-Context Safety:** Open **Northline corridor**. Show all 5 targets across `+30/+60/+90/+120` min (`9.56%–10.52%` volume MAPE `<= 12%`) and **20/20** PyTorch sequence wins (`56.83–59.05` RMSE vs `59.94–63.77`). Switch **Volume model family** to `Deep Sequence (BiLSTM / GRU)` and show that classical-only SHAP, scenarios, and monitoring disable explicitly rather than silently misexplaining a BiLSTM value with a classical value; switch back to `Classical (GBDT)` to explain/simulate and export JSON with full `analysis_context`.
- **5:45–6:45 · Copilot & Honest Unmet Gaps:** With the optional key-enabled startup, demonstrate Copilot locally; otherwise show its disabled status (and note live Render Gemini Copilot is also operational as of 14 December 2026 on `main`). State transparently that Northline `congestion_level` macro-F1 (`0.759–0.769` vs `>= 0.80`) and `accident_risk` ROC-AUC (`0.543–0.597` vs `>= 0.75`, ~0.85%–1.08% base rate) remain open unmet targets documented cleanly in [NORTHLINE_REQUIREMENTS.md](NORTHLINE_REQUIREMENTS.md), and close with next steps.
