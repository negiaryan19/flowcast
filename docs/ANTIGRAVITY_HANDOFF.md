**FlowCast: instructions for completing the existing project in Google Antigravity**

Prepared 14 December 2026, Asia/Kolkata. This is a development handoff, not a statement that the final submission is ready.

Finish the project in `/Users/aryannegi/Desktop/flowcast`. The intended result is a working, explainable traffic forecasting application with reproducible evaluation, a reliable demonstration, and a documented release. Preserve the existing React, FastAPI, Python ML and Streamlit implementation.

Repository: https://github.com/negiaryan19/flowcast

Public UCI dashboard: https://flowcast-traffic-operations.vercel.app

Public API: https://flowcast-api-5afd.onrender.com

These are the configured project links. Verify their current behavior and deployed versions before reporting them as tested. The public site and the local workspace may run different releases.

The user has confirmed that congestion macro-F1 >= 0.80 and accident-risk ROC-AUC >= 0.75 are required. The submission deadline is unconfirmed. Do not substitute a planning date for a confirmed deadline. Mentor clarification about per-horizon versus aggregate assessment is pending; report every horizon separately in the meantime.

**Start from the actual workspace.**

- Read applicable `AGENTS.md` instructions and `/Users/aryannegi/.codex/RTK.md`. In this workspace, prefix shell commands with `rtk`.
- Inspect Git status and the working diff before editing. At handoff, the active branch is `codex/final-submission`, tracking `origin/main`, with uncommitted implementation changes. Do not reset, clean, overwrite, or recreate those changes.
- Preserve unrelated `reports/` content. Stage only files belonging to the work being committed.
- Read `README.md`, `docs/NORTHLINE_REQUIREMENTS.md`, `docs/FINAL_SUBMISSION_REVIEW.md`, and `docs/FINAL_SUBMISSION_FIX_PLAN.md`. The latter two describe the review and original plan; this handoff records the later work in progress. Reconcile conflicting older status documents against code and fresh evidence.
- The existing Python environment was located at `/Users/aryannegi/.venvs/flowcast/bin/python`; confirm it is usable. Inspect installed dependencies and running services before starting duplicates. Port 8000 previously belonged to another application; identify the API through its health response, not its port alone.
- Keep Northline source data and generated artifacts local unless redistribution is explicitly authorized. Preserve secrets in server-side environment configuration; never place API keys in the frontend, documentation, commits, or chat.

**The product the student must be able to demonstrate.**

A reviewer chooses a dataset, a road where applicable, a historical issue time, and a forecast horizon. FlowCast displays the prediction, the corresponding observed value when available, uncertainty where supported, the selected model, and evaluation evidence. Supported explanations and weather scenarios refer to that same selected model and forecast. The reviewer can compare roads or models and export results with enough context to reproduce them.

| Area | Required behavior |
| --- | --- |
| UCI dashboard | Historical I-94 traffic-volume forecasts at +1, +3, +6, +12 and +24 hours; observed-versus-predicted charts; correctly labelled uncertainty; explainability and diagnostic views. |
| Northline corridor | 25 road segments, +30/+60/+90/+120 minutes; traffic volume, average speed, travel time, congestion class and accident-risk probability. Keep UCI and Northline data and model identities separate. |
| Model evaluation | Baselines and trained models compared on documented chronological partitions. Display the metric, target, horizon and split together. |
| Explanations and scenarios | Supported analysis matches the selected prediction. Sequence volume models must explicitly advertise unsupported analysis instead of silently explaining a classical model. |
| System health | API/model readiness, model identities and truthful provider status. Current external weather timestamps must remain distinct from historical replay timestamps. |
| Gemini Copilot | Questions answered through validated backend tools and real forecast context. Gemini must not invent model results. Provider failure leaves the rest of the application usable. |
| Accounts and exports | Preserve authentication, user-owned saved scenarios, safe downloads and forecast context in exports. |
| Streamlit | Preserve the existing Northline exploration, model comparison, upload/prediction and export workflows required by the assignment. |

Historical replay must be labelled as historical. Simulated map vehicles are a visualization, not a live sensor feed. Live traffic integration is a separate scope decision pending mentor feedback. Source-local Northline timestamps have no confirmed timezone; do not invent one.

The implementation is already divided into `frontend/` for React/TypeScript, `api/` for FastAPI, `ml/` for UCI preparation/training/serving, `ml/northline/` for the corridor pipeline, `dashboard/` for Streamlit, `tests/` and `frontend/e2e/` for verification, and `scripts/` for reproduction and release tools. SQLite supports local account/scenario persistence; PostgreSQL supports configured hosted storage. Training should remain offline, with saved artifacts loaded by the API.

**Complete the work in this order, recording evidence after each step.**

1. **Verify and finish the forecast correctness fixes already in progress.**
   - Review changes to `ml/northline/service.py`, `api/northline.py` and `frontend/src/components/Northline.tsx`. They introduce forecast analysis context and capabilities. Validate road, horizon, issue/target time, target, resolved model family, model name and artifact version. Reject stale identities, reset/abort analysis on selection changes, and preserve actual fallback identities.
   - A known mismatch involved a Northline sequence prediction of approximately 133.4105 and a classical explanation of approximately 112.8239 for the same road/time. The application must never present the classical explanation as an explanation of the sequence result.
   - Review interval changes in `ml/intervals.py`, `ml/train.py`, `api/main.py`, `frontend/src/lib/intervals.ts`, Overview and System Health. Bounds, coverage and mean width must use the same active method and level. Validate CQR artifacts completely and retain labelled support for legacy residual-conformal artifacts.
   - For the reviewed +1h artifacts, 90% CQR coverage/mean width were 91.96% / 754.45 veh/h; residual coverage/width were 94.69% / 770.23 veh/h. Reproduce these from the relevant artifacts rather than hard-coding display values.
   - Review weather-clock changes in `ml/ingestion/weather.py` and the cached endpoint. Upcoming hours must start at or after the request instant; preserve timezone-aware target/fetch times and handle empty/expired results truthfully.
   - Inspect and run the new `tests/test_northline_context.py`, `tests/test_weather_clock.py`, interval tests and `frontend/e2e/submission.spec.ts`, together with affected existing tests. These changes remain work in progress; this handoff does not certify them as complete.

2. **Investigate the unmet ML targets using valid evaluation.**
   - Existing documented Northline results are volume MAPE 9.56%–10.52% against <= 12%, congestion macro-F1 0.759–0.769 against >= 0.80, and accident-risk ROC-AUC 0.543–0.597 against >= 0.75. Reproduce per-horizon results and record artifact identifiers.
   - Audit labels, missingness, class counts, causal feature availability and confusion matrices. Clarify label construction with the mentor. An exploratory same-time experiment is not proof of an upper performance bound.
   - Inspect `scripts/evaluate_northline_candidates.py`. It is an uncommitted bounded validation-study implementation. Check its correctness and any partial output in `artifacts/submission/northline-validation-study.json`; do not assume the study finished successfully.
   - Preserve chronological train, validation, calibration and test partitions with target-availability purging. Fit preprocessing and resampling on training data only. Choose candidate configurations on validation, then freeze them before final evaluation.
   - Report risk PR-AUC and positive prevalence alongside ROC-AUC. A probability decision threshold cannot repair poor ranking measured by ROC-AUC.
   - Disclose that the existing historical test set has already been examined. Seek an additional temporal holdout when available. Never fabricate labels, weaken thresholds, leak future information, or select candidates by final test performance.
   - If either required metric remains below target, leave it explicitly unmet and report the data/model limitation and next experiment. Software fixes alone do not guarantee either threshold.

3. **Make the model and application release reproducible.**
   - Distinguish the CQR model bundle from the older residual-only bundle with new, consistent artifact identities. Preserve identities of historical saved records.
   - Package the five public UCI horizons separately from private Northline material. Record SHA-256 checksums, model versions, interval methods, configuration, dataset identifiers and known training/serving provenance. Do not invent missing training provenance.
   - Update Docker and CI bundle references together only when the referenced asset is actually available. Verify installation in a clean environment and every horizon's identity and interval method.
   - Align application versions and lockfiles. Extend smoke checks to detect mismatched frontend, API and model releases.

4. **Diagnose hosted Gemini and prepare deployment.**
   - A prior check found successful local Gemini requests and an upstream 403 through the hosted API. Recheck current behavior; that observation does not establish the exact credential/project restriction causing the error.
   - Use sanitized diagnostics to distinguish invalid credentials, project/API access, application restrictions, quota and model errors. Keep `configured` separate from a successfully verified request.
   - Correct hosting configuration only with the appropriate account access. If access is unavailable, finish the code and release preparation and report the exact remaining external action.
   - Verify a real grounded question on the hosted release, including its returned forecast context. Check readiness, CORS, authenticated scenario persistence and all deployed horizons. Do not call local success proof of hosted success.

5. **Finish the submission material and demo.**
   - Update architecture, README, model cards, evaluation tables, deployment guide and requirements matrix from measured evidence. Make the root development-state document authoritative and reconcile the older duplicate.
   - Produce a final report, presentation and timed demo script covering the problem, datasets, architecture, preprocessing, model comparisons, actual results, limitations and reproducibility.
   - Explain which features are public, local, historical, simulated or experimental. Keep required-but-unmet metrics visible until evidence or an explicit mentor decision resolves them.
   - Supply portable startup instructions that verify API identity and handle configurable ports. The core historical demonstration must work without a Gemini key.

6. **Verify, commit and open the requested GitHub PR.**
   - Run the relevant focused tests while developing, then the required final backend/artifact, PostgreSQL, browser, formatting, type, configuration, build, bundle-budget, dependency and container checks documented in the repository. Record actual commands, results and exclusions.
   - Example backend invocation, after checking the environment: `rtk env FLOWCAST_DISABLE_DOTENV=true DATABASE_URL= FLOWCAST_VERIFY_ARTIFACTS=true FLOWCAST_VERIFY_NORTHLINE=true /Users/aryannegi/.venvs/flowcast/bin/python -m pytest tests -ra`. PostgreSQL integration requires separate disposable test storage; never point it at production.
   - In `frontend/`, use the existing scripts: `rtk npm run format:check`, `rtk npm run check`, `rtk npm run test:config`, `rtk npm run build`, `rtk npm run check:bundle`, and `rtk npm run test:e2e`. Run lint and other release checks from the documented environment as well.
   - Commit coherent changes with an explicit file list. The user has requested a GitHub pull request; create a draft PR with the final scope, verification evidence and any open requirements. Do not merge it automatically.
   - Report the branch, commits, PR link, reproducible checks, deployed versions if verified, and remaining blockers. A passing build is not evidence that the mandatory ML thresholds have been achieved.

**Suggested first instruction to paste into Antigravity:**

```text
Finish and improve my existing FlowCast project in this local workspace.
Read docs/ANTIGRAVITY_HANDOFF.md and the applicable workspace instructions first.
Preserve the uncommitted changes and private local data. Inspect the current
branch, diff, source and tests, then make a short evidence-based task list.
Continue the existing implementation in the order described in the handoff,
starting with model/analysis consistency, interval metadata and weather time
selection. Verify each change, then address ML evaluation, release packaging,
Gemini diagnostics, documentation and final checks. Treat Northline macro-F1
>= 0.80 and risk ROC-AUC >= 0.75 as required; report measured shortfalls honestly.
Use the existing architecture, explain progress in simple language, and create
a draft GitHub PR with test evidence and any unresolved blockers when ready.
```

For Antigravity setup, add this existing checkout as a project folder and use the local workspace so the current uncommitted changes are visible. Avoid simultaneous editing by two tools in this checkout. Official project documentation: https://antigravity.google/docs/projects/
