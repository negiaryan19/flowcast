# FlowCast Final Submission Presentation Outline

1. **Problem & Motivation:** Why corridor traffic forecasting needs calibrated uncertainty, strict leakage controls, and additive explanations rather than opaque point estimates.
2. **Dual-Dataset Scope (Strictly Separated):**
   - Public UCI I-94 ATR 301 (`2012–2018`, hourly volume, `+1/+3/+6/+12/+24h`).
   - Private Local Northline (`Jan–May 2025`, 25 segments, 30-min cadence, `+30/+60/+90/+120m`, 5 targets).
3. **System Architecture:** Offline deterministic training/bundle packaging (`ml/`, `ml/northline/`) -> FastAPI (`api/`) -> React + Vite + lazy MapLibre 3D UI (`frontend/`) + PostgreSQL/SQLite persistence (`db/schema.sql`) + 12-view Streamlit companion (`dashboard/northline.py`).
4. **Data Engineering & Leakage Prevention:** Chronological 70/7.5/7.5/10–15% splits with target-availability purging (`max target < next issue min`); complete 181,200-row Northline grid preserving `4,499` missing windows and auditing `rejected.csv`; separate `UTC` external weather clock (`>= request instant`).
5. **UCI Modeling & CQR Uncertainty (`0.6.0-h{1..24}`):** Random Forest champions (`135.71–205.66` MAE, `4.04%–6.12%` WAPE) vs baselines & LightGBM challenger; CQR narrowing `+1h` 90% width (`754.45` vs `770.23` residual) plus honest peak-weekday vs overnight subgroup audit.
6. **Northline Multi-Output & Deep Sequence Benchmark:** `9.56%–10.52%` volume MAPE (`<= 12%`), `0.35–1.41 s` inference (`<= 30 s`), **20/20** PyTorch sequence architectures (`LSTM/GRU/BiLSTM/MultiTaskLSTM/TCN`) beating classical RMSE (`56.83–59.05` vs `59.94–63.77`), plus model-context consistency binding (`analysis_context` + capability gates).
7. **Explainability, Copilot & Security:** Exact-row `TreeSHAP`, counterfactual weather simulations with OOD warnings, read-only 15-tool Gemini grounding (`x-goog-api-key`), `scrypt` + SHA-256 `HttpOnly` sessions, pre-body `Origin` CSRF checks, and trusted-proxy rate limiting.
8. **Verification, CI/CD & Live Deployment:** Multi-job GitHub Actions (`backend` PG 17, `frontend`, 3-browser Playwright, Docker API/Nginx `containers`), Vercel + Render hosting, release-smoke parity checks.
9. **Honest Limitations & Unmet Targets:** Open Northline shortfalls on `congestion_level` (`0.759–0.769` vs `>= 0.80`) and `accident_risk` (`0.543–0.597` vs `>= 0.75`, ~0.84%–1.08% prevalence) confirmed in validation screening; simulated 3D map vehicles; hosted Gemini key/bundle sync steps.
10. **Live / Recorded Demo & Handover:** Replay walkthrough, SHAP attribution, weather counterfactuals, Northline 12-view Streamlit + React views, clean source archive & reproducible bundle manifest.

Prepared local deliverables: `artifacts/submission/materials/FlowCast-project-review.pptx` (nine slides with editable tables and speaker notes) and `FlowCast-correctness-walkthrough.webm` (50.76 seconds, silent raw recording). The walkthrough demonstrates actual local CQR/SHAP and Northline sequence/classical behavior. It is supplementary evidence, not the complete seven-minute presentation.

Metric split clarification: congestion 0.759–0.769 and risk AUC 0.543–0.597 are historical test results. The history-feature study used validation only (best new congestion 0.7525–0.7555 for the best candidate at each horizon; best risk per horizon 0.5840–0.5996), with no test scoring or promotion.
