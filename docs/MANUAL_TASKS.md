# FlowCast owner and mentor tasks

Updated 3 December 2026 IST. Routine local implementation, retraining and regression checks are complete for the current AI/ML review. These remaining items require an owner decision or external evidence.

## Mentor decisions

1. Share [the current review report](../MENTOR_REVIEW_REPORT.md).
2. Confirm acceptance of evaluated historical traffic-volume forecasting on the US I-94 dataset. If local/Indian data or congestion, travel time and accident risk are mandatory, request matched data and revise scope.
3. Confirm submission format, deadline and whether a local demo is acceptable. The working planning deadline remains 23 December 2026; it is not a newly confirmed mentor date.
4. Use [the five-minute demo guide](MENTOR_DEMO_GUIDE.md) to record the final presentation once feedback is incorporated.

## Optional live Copilot verification

A real Gemini provider call has not been tested. If a live demonstration is required, provide an approved server-side credential through the local environment/secret mechanism and explicitly authorize the call and any applicable cost. Do not paste secrets in chat or commit them. The local dashboard works with the provider disabled, and grounding/fallback behavior is covered with mocked transport.

## Branch, CI, and deployment gate

Verified commits on `codex/readiness-2026-12-03` exclude `reports/axontra-2026-12-01/`, raw datasets, binary models, SQLite files, and `.env` secrets.

Remaining actions requiring explicit owner credentials or approval:
- **PR merge & deploy**: Review GitHub CI on `codex/readiness-2026-12-03` before opening/merging a PR into `main` or deploying to Render/Vercel.
- **Managed secrets**: Supply `DATABASE_URL` (run `python -m api.migrate` before `FLOWCAST_ENV=production`), `FLOWCAST_ALLOW_ORIGINS`, and `GEMINI_API_KEY` in the target host secret manager.
- **External scope sign-off**: Confirm whether live traffic feeds, speed/congestion, journey time, or accident-risk modeling are needed beyond the historical volume core.
