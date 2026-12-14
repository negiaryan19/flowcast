**FlowCast submission work — updated 15 December 2026 (Asia/Kolkata)**

This is the current execution record for [the fix plan](FINAL_SUBMISSION_FIX_PLAN.md). A successful software check does not establish that an ML target has been met.

| Stage | Implemented work | Verification / remaining work |
| --- | --- | --- |
| 1. Prediction consistency | Northline analysis validates model identity; unsupported sequence analysis is disabled; changes clear stale results; resolved fallback and export context are explicit. | Focused backend checks with real Northline artifacts and seven Chrome regression workflows passed. All 81 workflows passed across Chrome, Firefox and WebKit, including real Northline artifacts. |
| 2. Intervals and weather | Shared active interval metadata; separate CQR subgroup evaluation; UTC request-time weather selection; weather cache expires at the next target instant. | Focused tests cover legacy/CQR differences, missing artifacts, midnight, DST and cache expiry. All five real UCI artifacts passed recomputation of metrics, CQR calibration and subgroup coverage. |
| 3. ML targets | Completed balanced-model and history-feature studies across four horizons and two targets. Existing serving models retained. | Both mandatory thresholds remain unmet. History candidates improve validation risk AUC to 0.5840–0.5996 and slightly improve congestion at three horizons; these are exploratory gains, not acceptance evidence. See [ML follow-up](NORTHLINE_ML_TARGET_FOLLOWUP.md). No test-driven promotion or threshold relaxation occurred. |
| 4. Release alignment | CQR `0.6.0-h*` model prerelease published; deterministic packaging, checksums and provenance metadata; Docker/CI pins updated together. CI now requires CQR, model prefix, app version and frontend/API build parity. | Source PR and production deployment remain separate from publishing the model assets. Training commit provenance remains explicitly unknown. |
| 5. Hosted Gemini | Sanitized provider diagnostics, including malformed error handling. | Fresh hosted request returned HTTP 200 with `get_traffic_forecast` evidence and matching issue time, target time, horizon and model version on deployed `21deb2fc` / `0.5.0-h1`. |
| 6. Verification/package | Architecture, model cards, report, presentation outline and demo script refreshed. | 240 backend tests, 3 disposable PostgreSQL tests, 81 browser workflows, Ruff, Prettier, TypeScript, config, build, bundle budget, lockfile and npm audit passed. Both Docker images built with the local CQR bundle and passed strict frontend/API/model compatibility checks using the explicit test build identifier `0000000`. A validated nine-slide PPTX and a 51-second silent walkthrough are available under `artifacts/submission/materials/`. Do not label the project submission-ready while mandatory targets remain unmet. |

The bounded study is preserved in [aggregate evaluation evidence](evaluation-northline-validation-2026-12-14.json). It contains configurations, partition counts, source/artifact hashes and validation results, with no raw observation rows or model binaries.

| Horizon | Incumbent validation macro-F1 | Best new macro-F1 | Incumbent validation ROC-AUC | Best new ROC-AUC |
| --- | ---: | ---: | ---: | ---: |
| +30 min | 0.7580 | 0.7399 | 0.5727 | 0.5525 |
| +60 min | 0.7512 | 0.7437 | 0.5837 | 0.5634 |
| +90 min | 0.7516 | 0.7407 | 0.5645 | 0.5465 |
| +120 min | 0.7528 | 0.7441 | 0.5792 | 0.5463 |

These are **validation screening** results. Existing reported test results remain congestion macro-F1 0.759–0.769 and risk ROC-AUC 0.543–0.597. Required thresholds are 0.80 and 0.75 respectively. The study does not prove an upper performance bound. The next substantive research dependency is confirming label construction and obtaining additional causal predictors or an independent temporal dataset; repeatedly selecting on the already examined test set would not resolve that dependency.

Northline redistribution, local-demo acceptance, per-horizon grading and the final deadline await mentor clarification. Private Northline source data/artifacts, credentials, account databases and unrelated reports remain outside the public submission.

**Task review — 15 December:** prediction consistency and interval/weather fixes
are implemented locally, not yet included in a production release. Docker and CI
now pin the public `models-v0.6.0` prerelease. The hosted Gemini success above is
14 December evidence for the prior deployment, not a fresh check of the proposed
release. The source archive, presentation and video predate the history-feature
follow-up; refresh the final handover after source/model freeze. The source archive
must not be presented as containing the newest ML experiment. The latest previous
merged PR is [#27](https://github.com/negiaryan19/flowcast/pull/27); it does not include
the current uncommitted submission fixes.

**Review decision:** LiveReview rejected review 15065 because the account had zero
review lines remaining (957 required). On 15 December the owner explicitly
authorized skipping LiveReview for this PR. Production rollout remains pending.
The owner also confirmed that no additional Northline data or accident-label
specification is available. Both ML thresholds remain mandatory and unmet;
synthetic/mock data must not be used as evidence of target attainment.

Public model assets: [CQR v0.6.0 prerelease](https://github.com/negiaryan19/flowcast/releases/tag/models-v0.6.0).
