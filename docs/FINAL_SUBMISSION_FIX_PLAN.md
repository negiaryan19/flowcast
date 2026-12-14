**FlowCast — implementation plan for final submission**

Prepared 14 December 2026 (Asia/Kolkata), based on [the architecture review](FINAL_SUBMISSION_REVIEW.md). Implementation is in progress on `codex/final-submission`; see [the submission status](SUBMISSION_STATUS.md) for completed checks and remaining blockers. The detailed stages below retain the original plan.

**Goal:** deliver one reproducible release in which predictions, explanations, uncertainty, evaluation evidence, documentation and demonstrations agree. Resolve every confirmed review finding and explicitly close the remaining acceptance decisions.

**Recommended decisions**

- Keep the existing React/FastAPI/Streamlit architecture. Prioritize the confirmed correctness gaps and release work; schedule large component refactors separately.
- Use the current CQR-capable UCI pipeline for the final release and give its artifact bundle a new identity distinct from the deployed residual-only bundle.
- Keep classical Northline forecasts fully explainable. Sequence forecasts remain selectable, with analysis capabilities stated explicitly. For this submission, report sequence SHAP as unsupported; classical explanations/scenarios must require an explicit, clearly labelled classical comparison or model switch.
- Treat hosted Gemini as a release item until a real grounded request succeeds. Key presence alone is not the acceptance check.
- Keep private Northline data/artifacts in the agreed local or private handover. Describe live traffic adapters and the graph network as prototypes.
- Congestion macro-F1 >= 0.80 and accident-risk ROC-AUC >= 0.75 are required, as confirmed by the project owner. Neither is waived. Report every horizon separately until the mentor clarifies aggregation; the deadline is unconfirmed.

**Work order and dependencies**

| Stage | Work | Depends on | Completion evidence |
|---|---|---|---|
| 1 | Correct Northline identity, interval metadata and weather time selection | Reviewed source baseline | Focused regression tests and real-artifact comparisons |
| 2 | Evaluate unmet Northline ML targets and resolve submission scope | Baseline results; mentor criteria | Frozen evaluation or documented acceptance of gaps |
| 3 | Prepare versioned artifacts and release manifest | Stage 1; final model choice from Stage 2 | Reproducible bundle, hashes and verified model identities |
| 4 | Repair hosted Gemini and align deployment | Stage 3; Render/Vercel access | Matching release identifiers and a grounded hosted reply |
| 5 | Refresh reports, architecture and demo package | Final model results and deployed state | Consistent documents tied to the release |
| 6 | Complete release checks and final handover | Stages 1–5 | Passing required gates, clean archive and recorded demo |

Mentor clarification and provider diagnosis can begin while Stage 1 is underway. Final model packaging must wait until the model choice is frozen. Documentation can be drafted earlier, but final numbers and availability statements must come from the final release checks.

**Stage 1A — Bind Northline analysis to the selected model**

Primary files: [service](../ml/northline/service.py), [API routes](../api/northline.py), [Northline UI](../frontend/src/components/Northline.tsx), [backend tests](../tests/test_northline.py), [upgrade tests](../tests/test_pipeline_upgrades.py), [browser tests](../frontend/e2e/northline.spec.ts).

1. Define one Northline forecast context carrying road, horizon, issue time, target time, resolved model family, model name and artifact version. Because the sequence option replaces only volume, carry the selected target/model identity explicitly; do not imply all five outputs use a sequence model.
2. Return the actual resolved model identity after fallback. A requested sequence model that falls back to classical must advertise classical capabilities and identify the fallback.
3. Include the context in explanation, scenario and monitoring requests/responses. Validate supplied model identities and reject stale selections rather than silently evaluating another model.
4. Add explicit capabilities such as `supports_explanation`, `supports_weather_scenario` and `supports_monitoring` for the selected volume model. Classical models retain supported actions; sequence-only unsupported actions show a concise reason.
5. Key/reset analysis state by the full context. Abort pending requests and discard late responses when road, horizon, time, family or artifact version changes. Apply the same rule to exports and any context-dependent Copilot path.
6. If classical comparison is offered from sequence mode, require a deliberate comparison action and show its model name, baseline and units. Never present its result as the explanation of the sequence prediction.

Acceptance checks:

- [ ] A supported explanation reconstructs the selected prediction within the established numeric tolerance.
- [ ] Switching between classical and sequence cannot preserve or display a stale analysis.
- [ ] The reproduced `NL-001` case cannot label the classical value 112.8239 as the explanation of the BiLSTM value 133.4105.
- [ ] Scenario baselines and monitored errors identify the model they belong to.
- [ ] Sequence fallback is explicit and correct when optional weights/runtime support are unavailable.
- [ ] Classical and sequence forecast exports retain the resolved identity.

**Stage 1B — Align intervals and their evaluation statistics**

Primary files: [interval calculations](../ml/intervals.py), [forecast selection](../ml/forecast.py), [training](../ml/train.py), [model metadata API](../api/main.py), [frontend types](../frontend/src/types.ts), [Overview](../frontend/src/App.tsx), [System Health](../frontend/src/components/SystemHealth.tsx), [interval tests](../tests/test_intervals.py), [artifact tests](../tests/test_submission_artifacts.py).

1. Resolve the active interval method from the capabilities actually used by serving: both quantile models and CQR calibration must be present for CQR. Incomplete artifacts must produce an explicit validation failure or consistent fallback.
2. Expose a common active-interval metadata shape: method, levels, empirical coverage, mean width, calibration count and test count. Keep legacy residual fields for compatibility if existing consumers need them.
3. Add the missing interval-method/CQR metadata types to `ModelMetadata`. Use the active metadata in Overview and System Health so both surfaces agree.
4. Generate or clearly label subgroup coverage for each method. Evaluate CQR subgroup coverage using the actual served bounds; do not reuse the residual report as CQR evidence.
5. Refresh the artifact evaluation output and the final model-card tables from those calculations.

Acceptance checks:

- [ ] For the existing +1h CQR artifact, the UI displays 91.96% coverage and 754.45 veh/h mean width; the residual artifact correctly displays 94.69% and 770.23.
- [ ] The selected 80/90/95% level, method and horizon match across interval bounds, metadata, chart and monitoring.
- [ ] A legacy residual-only artifact still works with correctly labelled statistics.
- [ ] Tests deliberately give the two methods different values so an accidental field mix-up fails.
- [ ] Reported CQR coverage is recomputed from the same bounds used at inference.

**Stage 1C — Correct the weather clock and freshness contract**

Primary files: [weather adapter](../ml/ingestion/weather.py), [cached endpoint](../api/main.py), [System Health](../frontend/src/components/SystemHealth.tsx), [frontend types](../frontend/src/types.ts), [upgrade tests](../tests/test_pipeline_upgrades.py).

1. Define issue time as the request-time instant and represent weather targets with an unambiguous timezone/offset. Prefer provider UTC timestamps internally, converting to the corridor timezone for display.
2. Pass a clock/issue time explicitly through fetching and normalization. Specify whether the current partial hour is excluded; recommended behavior for `next_hours` is target times at or after the request instant.
3. Filter targets to that instant through the configured forecast horizon, then apply the UI row limit. Preserve both `fetched_at` and weather target timestamps.
4. Make empty upcoming results and stale/unavailable data explicit. Do not label an empty or expired window as a fresh available forecast.
5. Display the weather timestamp and timezone with the value so it cannot be confused with the historical replay timestamp.

Acceptance checks:

- [ ] An afternoon request does not return midnight as the next weather hour.
- [ ] Tests cover omitted issue time, explicit issue time, crossing midnight and timezone/DST transitions.
- [ ] Cached responses retain truthful fetch/target times and expire as configured.
- [ ] Provider failure leaves the historical dashboard usable with an unavailable weather state.

**Stage 2 — Address the two unmet ML requirements**

Primary files: [Northline training](../ml/northline/train.py), [features](../ml/northline/features.py), [tuning](../ml/northline/tuning.py), [evaluation](NORTHLINE_EVALUATION.md), [requirements](NORTHLINE_REQUIREMENTS.md), [error analysis](NORTHLINE_ERROR_ANALYSIS.md).

1. Treat macro-F1 >= 0.80 and risk ROC-AUC >= 0.75 as mandatory submission gates. The owner has confirmed both; per-horizon assessment, the deadline and local Northline demonstration acceptance remain pending mentor clarification.
2. Preserve the existing baseline results and artifact hashes before experiments. Review label construction, class confusion, event counts, missingness, and target availability before adding complexity.
3. Evaluate a bounded, predeclared set of changes using training and validation only. For congestion, focus on adjacent-class confusion, ordinal objectives and validation-selected class weighting. For risk, assess label quality and availability, useful causal predictors and validation-selected imbalance treatment. Probability thresholds affect decisions but do not solve poor ROC-AUC ranking.
4. Keep class balancing inside training folds. Retain chronological splits, target-availability purging and training-only preprocessing. Include PR-AUC, calibration, recall and event counts for the rare-event target.
5. Freeze the candidate before final evaluation. Because the existing historical test set has been examined during development, disclose that reuse; obtain a new temporal holdout when available rather than describing repeated testing as an untouched independent evaluation.
6. If the targets remain unmet, document the measured gap and obtain mentor acceptance of that scope. Replace the unsupported claim of a proven performance ceiling with the actual exploratory experiment and its limitations.

Acceptance checks:

- [ ] Results are reproducible with source/configuration/model identifiers.
- [ ] No candidate is selected by its final test score and no target is weakened to claim success.
- [ ] Each requirement is marked met, unmet, or explicitly accepted with a documented scope decision.
- [ ] Threshold attainment is never promised before the evaluation establishes it.

**Stage 3 — Create one identifiable model and application release**

Primary files: [training/version metadata](../ml/train.py), [runtime metadata](../api/runtime.py), [bundle installer](../scripts/install_model_bundle.py), [Dockerfile](../Dockerfile), [CI](../.github/workflows/ci.yml), [production smoke checks](../scripts/production_smoke.py), version manifests and the model cards.

1. Work from an isolated `codex/final-submission` branch based on the reviewed source. Preserve unrelated user files and the review documents.
2. Allocate new model-bundle identifiers for the CQR release. Update hard-coded artifact versions and all replay identities consistently. Preserve the original identities of saved scenarios; old records must not be silently reinterpreted as belonging to new artifacts.
3. Stage an immutable UCI model bundle containing the five approved horizons. Reuse verified weights when training inputs and fitted models have not changed; regenerate only the affected metadata/evidence. Retrain when the selected model pipeline requires it.
4. Produce a separate release manifest with training source SHA, serving source SHA, dataset/configuration identifiers, artifact versions and checksums, interval method, measured metrics and the bundle SHA-256. Keeping the manifest outside the hashed bundle avoids a self-referential checksum.
5. Update the Docker and CI pins together. Extend compatibility checks to confirm the intended method and model versions for every horizon, beyond simply loading a pickle.
6. Stage the Northline package separately for authorized local/private delivery, with the same provenance discipline.

Acceptance checks:

- [ ] Fresh installation of the staged bundle produces the expected forecasts and interval method for all five horizons.
- [ ] Artifact identities distinguish the new release from the old residual bundle.
- [ ] The app version is consistent across Python, frontend, lockfiles and runtime display.
- [ ] Model bundle integrity and malformed/archive-member cases remain covered by installer tests.
- [ ] Final source and bundle identifiers can be matched to the submitted report and demo.

**Stage 4 — Repair Copilot and deploy the reviewed release**

Primary files/configuration: [Gemini transport](../api/copilot.py), [Copilot endpoints](../api/main.py), [Copilot tests](../tests/test_copilot.py), Render environment, Vercel environment and [deployment guide](DEPLOYMENT.md).

1. Inspect a sanitized provider error in the deployed environment to distinguish invalid credentials, API/project access, application restrictions and model/quota errors. Keep credential values out of logs and client responses.
2. Check the Render server's configured credential against the intended Google project/model. Correct the specific access problem through the hosting account; do not assume that deleting all key restrictions is necessary.
3. Keep `configured` distinct from `verified available`. Record an actual successful grounded request as release evidence. Do not make every health request consume a provider call.
4. Publish the prepared model bundle and deploy the approved source to Render and Vercel. Verify the frontend's embedded build identifier as well as the API's source SHA and artifact manifest.
5. Run a grounded forecast question on the deployed app and check the returned tool, selected context and factual result. Verify that missing quota/access/network still yields the existing usable fallback.
6. Exercise login/session persistence and scenario saving on the actual hosted origins, alongside CORS, readiness and all horizons. Retain the prior release identifiers for rollback if a deployment fails verification.

Acceptance checks:

- [ ] A real hosted Copilot request succeeds with verified backend evidence.
- [ ] Hosted frontend and API reference the intended release; all five deployed artifacts use the chosen interval method.
- [ ] Public Northline availability accurately reflects the approved local/private deployment scope.
- [ ] Cookies, CORS and protected mutations work on the real deployment domains.

Hosting-account access is a dependency for the credential/deployment steps. All code changes, artifact packaging and local verification can be completed before those account-dependent actions.

**Stage 5 — Refresh the submission documents and materials**

1. Expand [ARCHITECTURE.md](../ARCHITECTURE.md) with both datasets, offline training versus online serving, storage, frontend, Streamlit, AI tool grounding, deployment and prototype boundaries.
2. Make the root [DEVELOPMENT_STATE.md](../DEVELOPMENT_STATE.md) the current status source; turn [docs/DEVELOPMENT_STATE.md](DEVELOPMENT_STATE.md) into a pointer or clearly dated historical record.
3. Update README, model cards, mentor report, requirements matrix, testing guide, deployment instructions and demo guide using the release manifest and fresh measured results. Separate historical snapshots from current evidence.
4. State which analyses each Northline model supports, which uncertainty method is displayed, and whether hosted Gemini is verified. Retain the historical-data, simulated-map and causal-interpretation limitations.
5. Prepare the final report, a concise presentation and a short demo script. Include the two unmet thresholds and the mentor's scope decision if they remain unresolved numerically.
6. Document portable startup commands and configurable ports so another process on port 8000 cannot silently be mistaken for FlowCast. Verify API identity/readiness before opening the UI.

Acceptance checks:

- [ ] Every displayed metric has its dataset, model, horizon, units, split and method identified.
- [ ] The submission has no conflicting current test counts, sequence-win claims, release SHAs or provider-availability claims.
- [ ] Source timezone/provenance, redistribution and local Northline demonstration decisions are recorded.
- [ ] A reviewer can follow the setup/demo guide without needing private keys for the core demo.

**Stage 6 — Verify and freeze the handover**

Run focused regressions after each relevant correction. Once the changes and chosen models are complete, run one full release verification:

- [ ] Backend tests with both real-artifact verification flags.
- [ ] Three PostgreSQL integration checks against disposable test storage.
- [ ] Browser tests for Chrome, Firefox and WebKit, including local real-Northline coverage and the new identity/interval cases.
- [ ] Ruff, Prettier, TypeScript, configuration test, production build, bundle budget, lockfile consistency and current dependency audit.
- [ ] Clean Docker API/frontend builds and readiness/forecast/SPA smoke checks using the final bundle.
- [ ] Hosted release checks and one successful grounded Gemini request if included in the hosted submission.
- [ ] A timed demo rehearsal using the exact frozen release.

Record actual results and any exclusions; do not reuse the review's 213/25 counts as evidence of later changes. Freeze the release only after the required checks pass or a specific remaining limitation is accepted.

The final package should contain the source link/archive and release ID, report, model cards/evaluation manifest, presentation, demo recording, hosted links, setup instructions and the authorized Northline handover. Build the archive from the intended source files, excluding credentials, account databases, dependencies, caches and unrelated reports. Verify all links and the archive contents before delivery.

**Definition of done:** each confirmed software defect is corrected and covered, the chosen source/model deployment is identifiable and reproducible, hosted features work as described, and the mentor's remaining acceptance decisions are recorded. ML threshold attainment and external account access remain dependencies that software fixes alone cannot guarantee.
