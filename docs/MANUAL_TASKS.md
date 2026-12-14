# FlowCast owner and mentor tasks

Updated 14 December 2026 (Asia/Kolkata) for `codex/final-submission`. Local engineering, correctness repairs, CQR `0.6.0` bundle staging, and regression checks are ready for review. The items below require hosting credentials, release authorization, or mentor acceptance decisions.

## Mentor decisions

1. **Unmet required Northline targets**: Confirm mentor acceptance or follow-up scope for `congestion_level` macro-F1 (`0.759–0.769` test vs `>= 0.80`) and `accident_risk` ROC-AUC (`0.543–0.597` test vs `>= 0.75`, ~0.84%–1.08% rare-event base rate), plus clarification on per-horizon vs aggregate evaluation and live traffic telemetry scope.
2. **Northline privacy & handover**: Confirm keeping Northline CSVs and binaries local / private (`HTTP 503` on public Render), alongside unverified source timezone, unverified provenance, and derived `travel_time` limits.
3. **Submission deadline**: Confirm the official internship evaluation deadline from the mentor/portal (do not rely on earlier internal planning dates).
4. **Demo delivery**: Use [the timed demo guide](MENTOR_DEMO_GUIDE.md) and [the presentation outline](FINAL_SUBMISSION_PRESENTATION.md) after final release approval.

## External release & deployment actions

1. **Hosted Gemini verified (`Render`)**: Re-verified live on 14 December 2026 — both local `.env` and Render `POST /api/v1/copilot/chat` return `HTTP 200` with grounded backend tool execution.
2. **Stage -> Publish CQR model release (`models-v0.6.0`)**: Once approved, upload the staged tarball `artifacts/submission/flowcast-models-v0.6.0.clean.tar.gz` (`70e3f4d560877c185091566ab020df849b5ee21dd2cb0fc30e2675c907031027`) as GitHub Release `models-v0.6.0`, then update `Dockerfile` and `.github/workflows/ci.yml` together to pin that live URL & SHA-256. Keep `models-v0.5.0` pinned while `models-v0.6.0` is unpublished so CI stays green.
3. **Merge PR & verify hosted release**: After CI passes on the draft PR and owner approves merge/deploy to `main`, verify [Vercel](https://flowcast-traffic-operations.vercel.app) and [Render](https://flowcast-api-5afd.onrender.com) with `scripts/production_smoke.py --expected-sha <MAIN_SHA> --expected-app-version 0.4.0 --expected-model-version-prefix 0.6.0 --expected-interval-method cqr --require-frontend-sha`.
4. **Optional branch cleanup**: Prune merged/obsolete `origin/codex/*` and `origin/fix/*` branches once the final submission release is frozen.
