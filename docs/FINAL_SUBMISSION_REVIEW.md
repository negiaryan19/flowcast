**FlowCast — final submission architecture review**

Reviewed 14 December 2026 (Asia/Kolkata). Repository: `feat/pipeline-upgrade`, commit `55fd5f1102453b350fc11b7d40642ac9d3188557`. Application version: `0.4.0`.

**Verdict: the core architecture is suitable for the internship project, but the current branch should receive targeted correctness and release corrections before the final submission is frozen.** A redesign is unnecessary. The main concerns are matching explanations and uncertainty statistics to the model actually displayed, identifying the exact submitted release, and presenting the remaining acceptance gaps accurately.

This review inspected frontend/backend boundaries, both ML pipelines, authentication and storage, Copilot grounding, deployment packaging, CI, model artifacts, and handover documents. No application source was changed during the review. Existing unrelated untracked files under `reports/` were left intact.

**Findings, in priority order**

1. **P1 — Northline can explain a different model from the displayed forecast.**

   The model selector sends `model_family=sequence` to the forecast endpoint. However, `NorthlineDetails` sends only road, horizon and timestamps to the explanation, scenario and monitoring endpoints. Those endpoints use classical model artifacts and predictions. Its React key also omits model family/version, so a previously displayed analysis can survive a family switch.

   Reproduced with the real artifacts for `NL-001`, horizon 30 minutes, issue time `2025-05-31T23:00:00`: the selected BiLSTM forecasts **133.4105 vehicles/30 minutes** (`northline-1-h30-seq`), while the SHAP action explains **112.8239** (`northline-1-h30`), the classical forecast. There was no sequence fallback. A user can reasonably interpret the explanation and weather comparison as belonging to the active sequence forecast.

   Evidence: [Northline UI](../frontend/src/components/Northline.tsx), lines 429 and 1030–1051; [Northline routes](../api/northline.py), lines 93–126; [serving/explanations](../ml/northline/service.py), lines 310–329 and 533–568.

   Correction: include model family and version in the Northline context contract and invalidate analysis on family changes. For sequence forecasts, either implement matching analysis or explicitly disable/relabel these controls as classical-model comparisons. Monitoring must identify the model whose errors it reports. Add a regression covering the family switch and prediction/explanation equality for supported models.

2. **P2 — The Overview displays residual-interval statistics beside CQR intervals.**

   Forecast selection uses CQR when the artifact contains quantile models and CQR calibration. The Overview still reads empirical coverage and mean width from `model.prediction_intervals`, which contains the older symmetric residual calibration. The API already exposes `interval_method` and `cqr_intervals`, so the required information is available.

   Measured from the current +1h artifact: the UI metadata path reports **94.69% coverage / 770.23 veh/h mean width**, whereas the CQR intervals being served have **91.96% / 754.45 veh/h**. The same mismatch exists for every horizon. The model card and mentor report also primarily describe the residual method.

   Evidence: [Overview](../frontend/src/App.tsx), lines 985–999; [forecast selection](../ml/forecast.py), interval construction; [model metadata](../api/main.py), lines 553–556; [training report](../ml/train.py), lines 299–306. The stored subgroup coverage report also evaluates the residual method, so it must not be presented as a CQR subgroup audit.

   Correction: select statistics by the served interval method, label that method, and refresh the final evaluation tables. Add a UI regression with intentionally different residual and CQR metadata.

3. **P1 release gate — Code, deployed models, and model versions do not identify one final submission.**

   The reviewed source is `55fd5f1`. The public API reports commit **`21deb2f`**, is ready with no configuration issues, and serves **residual conformal** intervals. Local artifacts were trained on 8 December and serve **CQR** intervals. Both expose the same `0.5.0-h1` model version. The Dockerfile and browser CI still pin the `models-v0.5.0` bundle with checksum `0233075ad6ffd0e16d897400bb17caa85e9e9dc20ffe86972b3cdcb31cb37422`.

   This makes a source ZIP, local demo and public link capable of showing different behavior with the same displayed model identity. A source deployment alone does not publish locally retrained artifacts because Docker installs a separately pinned release bundle.

   Evidence: [public readiness](https://flowcast-api-5afd.onrender.com/health/ready), [public model metadata](https://flowcast-api-5afd.onrender.com/api/v1/model?horizon=1), [Docker model pin](../Dockerfile), lines 24–28, [training version](../ml/train.py), line 121, and [CI model pin](../.github/workflows/ci.yml), lines 80–84. Public metadata was checked during this review; the frontend deployment SHA was not independently established.

   Correction: choose the final scope, freeze one source commit, assign a distinct artifact/release identity for the changed model package, and align Docker, CI, deployed API, frontend and documentation. Record source SHA, model bundle SHA-256, dataset identity, configuration and measured results together. Verify the deployed UI and API against that release before submitting their links.

4. **P2 — Live weather telemetry defaults to the start of the returned day.**

   `normalize_open_meteo_hourly` treats the first returned timestamp as the issue time when `issued_at` is omitted. The live-feed route omits it and requests a six-hour horizon. For a payload starting at midnight, this selects **00:00 through 06:00**, regardless of the actual time of the request, and exposes the first four rows as `next_hours`.

   A synthetic full-day payload reproduced exactly that window. This can show past weather under the live telemetry panel later in the day. The historical traffic forecast pipeline is separate and is not changed by this feed.

   Evidence: [weather normalization](../ml/ingestion/weather.py), lines 37–38; [live-feed cache](../api/main.py), lines 983–989. The existing test supplies an explicit issue time, so it misses the production default path.

   Correction: choose the current issue time in the requested timezone, handle offset-aware timestamps consistently, filter the upcoming window and display its timestamp. Cover the omitted-issue-time path in a test.

5. **P2 release gate — Public Copilot still fails even though the local key works.**

   During the earlier Gemini investigation in this session, a direct `gemini-2.5-flash` request returned HTTP 200 and the local FlowCast Copilot completed a grounded `get_traffic_forecast` request. The deployed chat endpoint returned HTTP 503 with the application's provider-access-denied message, which maps to Gemini HTTP 403. The readiness/status endpoints report key presence, not successful provider access.

   The precise Render-side credential/restriction cause was not exposed by the generic error response. A stale or different key, project access, or server-request restrictions remain possibilities; none was conclusively distinguished. No key was included in this report.

   Evidence: [Gemini transport](../api/copilot.py), lines 576–606, and [Copilot status](../api/main.py), lines 1062–1073.

   Correction: repair the deployed provider configuration and verify one grounded request, or explicitly submit hosted Copilot as unavailable and demonstrate the working local integration if the mentor accepts that scope. Do not claim hosted Copilot is operational from `configured: true` alone.

6. **P2 — Submission documentation contains conflicting and outdated evidence.**

   [ARCHITECTURE.md](../ARCHITECTURE.md) describes the initial UCI/React/API design but omits the separate Northline pipeline, Streamlit, sequence serving, Gemini tool boundary, CQR, weather telemetry and split deployment. [docs/DEVELOPMENT_STATE.md](DEVELOPMENT_STATE.md) says sequence superiority is unmet; the newer [model cards](NORTHLINE_MODEL_CARDS.md) report 20/20 sequence wins. The root development state, mentor report and testing guide cite older commits and 199 local backend / 23 browser workflows, while this review ran 213 / 25. The mentor walkthrough still refers to an unmet sequence threshold despite the updated evidence.

   Correction: designate one current status document, update the architecture and evidence tables for the chosen release, and label older snapshots by date. The final report should separately state what was measured locally, verified by CI, observed in production and left outside scope.

**Architecture assessed**

```mermaid
flowchart LR
  UCI[UCI historical hourly data] --> UP[Cleaning, causal features, chronological splits]
  UP --> UT[Model selection and separate interval calibration]
  UT --> UA[Five UCI artifacts and evaluation evidence]

  ND[Private Northline assignment CSVs] --> NP[Validation, half-hour features, purged splits]
  NP --> NC[Classical models for five targets]
  NP --> NS[LSTM, GRU, BiLSTM, multitask LSTM and TCN]
  NC --> NA[Local Northline artifacts and reports]
  NS --> NA

  UA --> API[FastAPI service]
  NA --> SERV[Shared Northline serving module]
  SERV --> API
  SERV --> ST[Local Streamlit companion]
  API --> WEB[React and Vite dashboard]
  WEB --> MAP[Lazy MapLibre spatial view]
  API --> DB[(SQLite locally / PostgreSQL in production)]
  API --> CP[Validated Copilot tools and evidence rendering]
  CP <--> GEM[Gemini provider]
  OM[Open-Meteo weather] --> API
```

| Boundary | Assessment |
|---|---|
| Frontend | React/TypeScript with an API client, view components, request cancellation/selection guards, responsive layouts and a lazy map. Appropriate for this application. |
| API | FastAPI separates auth and Northline routes, with UCI routes and orchestration concentrated in `api/main.py`. Request models, errors, readiness and telemetry are present. |
| UCI ML | Timestamp-based lags, retained missing intervals, chronological train/validation/calibration/test partitions, target-availability purging and validation-based champion selection are coherent. Shared forecast identity supports replay, SHAP and scenarios. |
| Northline ML | Independent dataset and units, 25 segments, four horizons, five targets, held-out evaluation and shared serving for React/Streamlit. Sequence benchmarks use the classical evaluation cohorts; model-family context needs the correction above. |
| Storage/security | Parameterized queries, user-scoped scenarios/history, salted scrypt passwords, hashed opaque session tokens, HttpOnly cookies, origin checks, production configuration validation and database-backed rate limits are implemented. This is a code/test review, not a penetration assessment. |
| AI | Provider chooses from bounded read-only tools; the server validates arguments and renders factual answers from evidence. Missing data/provider failures are explicit. Hosted availability remains an open release item. |
| Deployment | Vercel frontend, Render API, PostgreSQL, a non-root Docker runtime and checksum-pinned UCI artifacts are reasonable. Northline deliberately remains local. Release alignment needs completion. |
| Experimental additions | MnDOT/TomTom parsers, `LiveEvaluationStore` and the graph-network prototype exist, but are not integrated as a continuously running live traffic forecast system. The graph module is not part of the current training pipeline. Describe these as adapters/prototypes. |

The broad `api/main.py` (1,191 lines), `App.tsx` (2,077 lines) and Northline component (1,204 lines) increase maintenance cost, but splitting them is not necessary to finish this submission. A later refactor can extract domain routers/services and view state. Preserve the tested behavior during any such change.

**Verification evidence from this review**

| Check | Result |
|---|---|
| Backend, including opt-in UCI and Northline artifact checks | **213 passed**, 157.78 seconds; three PostgreSQL integration tests deliberately excluded from this local run |
| Browser workflows | **25 passed** in Chrome, including the real Northline workflow and accessibility checks; 1.8 minutes |
| Ruff | Passed for `api ml tests dashboard scripts notebooks` |
| Frontend production build and TypeScript | Passed |
| Prettier | Passed |
| Vite configuration test | 1 passed |
| Bundle budget | Passed; initial application about 97.20 KiB gzip, lazy map about 291.14 KiB gzip |
| Existing GitHub CI for reviewed commit | Backend, frontend, browser and containers all report success; includes the PostgreSQL job and configured three-browser run |
| Docker inclusion concern investigated during review | Actual Docker packaging includes `ml/ingestion`; **not a defect**. The initial simplified file-selection probe did not reproduce Docker's directory-negation semantics. |
| Public API | Ready, production configuration checks clean; commit/model-method difference documented above |
| Targeted correctness probes | Reproduced sequence/SHAP mismatch, CQR metadata mismatch and default weather-window problem |

CI reference: [FlowCast checks for 55fd5f1](https://github.com/negiaryan19/flowcast/actions/runs/48082129082). CI success is useful evidence but does not cover the semantic gaps reproduced above. Dependency audit and lockfile checks passed in that recorded CI run; a new registry audit was not run during this review. Full retraining and a full local production-image rebuild were not performed. Local warnings were dependency deprecations/core-count detection and the existing lazy-map size advisory.

The main local commands were:

```bash
rtk env FLOWCAST_DISABLE_DOTENV=true DATABASE_URL= \
  FLOWCAST_VERIFY_ARTIFACTS=true FLOWCAST_VERIFY_NORTHLINE=true \
  /Users/aryannegi/.venvs/flowcast/bin/python -m pytest tests \
  --ignore=tests/test_postgres_integration.py -ra

rtk /Users/aryannegi/.venvs/flowcast/bin/ruff check api ml tests dashboard scripts notebooks
```

From `frontend/`:

```bash
rtk npm run build
rtk npm run format:check
rtk npm run test:config
rtk npm run check:bundle
rtk env FLOWCAST_VERIFY_NORTHLINE=true npm run test:e2e
```

**Acceptance decisions required before calling the assignment complete**

The recorded Northline results meet volume MAPE at **9.56–10.52%** against the **12%** target, and all 20 recorded sequence runs outperform the classical volume benchmarks. However, congestion macro-F1 is **0.759–0.769**, below **0.80**, and accident-risk ROC-AUC is **0.543–0.597**, below **0.75**. These are explicit acceptance gaps in [the requirements matrix](NORTHLINE_REQUIREMENTS.md). If those thresholds are mandatory, obtain mentor acceptance of the measured gaps or improve and independently re-evaluate the models.

The report's statement that one oracle experiment establishes an upper achievable ROC-AUC bound should be softened: the observed experiment does not prove a statistical ceiling or that no better model is possible. Describe it as an exploratory result and document its method. Keep the rare-event base rate, PR-AUC and calibration evidence alongside ROC-AUC.

Confirm whether a local Northline demo is acceptable because the public build intentionally excludes its private data/models. Source timezone, provenance, redistribution permission and route topology remain unresolved. Preserve historical-data labels, supplied-derived travel-time limitations and simulated map-animation labels in the presentation.

**Recommended completion order**

1. Correct model-family context for Northline explanations/scenarios/monitoring, CQR metadata selection, and the live-weather time window; add the focused regression coverage described above.
2. Decide the final artifact release and align source, model bundle, evaluation report and deployment identifiers. Verify the hosted Gemini request if Copilot is included in the hosted demo.
3. Refresh the architecture, model cards, mentor report, test evidence and demo instructions for that release. Use one current development-state document.
4. Run the required checks after those changes, verify the final public UI/API, and record the release SHA and model checksum.
5. Obtain the mentor's submission format and acceptance decision for the two unmet ML thresholds and local-only Northline delivery.
6. Package the final handover and record the demonstration using the same frozen version.

**Final handover contents**

| Deliverable | What to include |
|---|---|
| Source | Repository link or clean source archive, exact release/tag and commit, setup commands and dependency locks |
| Report | Problem, accepted scope, architecture diagram, data preparation, leakage controls, model comparisons, current interval method, results, limitations and future work |
| Model evidence | Model cards, source/data/artifact identifiers, reproducible evaluation tables, current test summary and CI link |
| Demonstration | Working hosted UCI link, API docs link, local Northline instructions and a short recording showing forecast, SHAP, scenario, model evidence and limitations |
| Reproduction | UCI download/train or pinned-bundle path; authorized Northline source handoff and `scripts/reproduce_northline.py`; no requirement for an examiner to retrain merely to watch the demo |
| Presentation | A concise deck covering the problem, architecture, datasets, methods, measured results, demonstration and remaining limitations |

Exclude `.env`, credentials, account/session databases, dependency directories and unrelated reports from the submitted source archive. Share Northline source data and generated artifacts only through the agreed authorized handover. Confirm the actual deadline and required file formats with the mentor; the repository's 23 December planning date is not a confirmed submission instruction.
