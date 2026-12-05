# FlowCast owner and mentor tasks

Updated 6 December 2026 IST. Routine local implementation, retraining and regression checks are complete for the current AI/ML review. These remaining items require an owner decision or external evidence.

## Mentor decisions

1. Share [the current review report](../MENTOR_REVIEW_REPORT.md).
2. Confirm acceptance of the evaluated UCI historical volume benchmark and the separate Northline historical multi-output extension, including its unmet congestion/risk/sequence thresholds.
3. Confirm submission format, deadline and whether a local demo is acceptable. The working planning deadline remains 23 December 2026; it is not a newly confirmed mentor date.
4. Use [the seven-minute demo guide](MENTOR_DEMO_GUIDE.md) to record the final presentation once feedback is incorporated.

## Optional live Copilot verification

A real Gemini provider call has not been tested. If a live demonstration is required, provide an approved server-side credential through the local environment/secret mechanism and explicitly authorize the call and any applicable cost. Do not paste secrets in chat or commit them. The local dashboard works with the provider disabled, and grounding/fallback behavior is covered with mocked transport.

## Branch, CI, and deployment gate

PR #22 is merged. Verified commits exclude `reports/`, raw datasets, binary models, SQLite files, and `.env` secrets.

Remaining actions requiring explicit owner credentials or approval:
- **Follow-up docs & deploy**: Review the mentor-documentation follow-up PR, then authorize any deployment to Render/Vercel separately.
- **Docker smoke check**: Start Docker Desktop, build the root `Dockerfile`, then verify `/health/ready`; this was the only local executable readiness check blocked by the stopped daemon.
- **Managed secrets**: Supply `DATABASE_URL` (run `python -m api.migrate` before `FLOWCAST_ENV=production`), `FLOWCAST_ALLOW_ORIGINS`, and `GEMINI_API_KEY` in the target host secret manager.
- **External scope sign-off**: Confirm Northline timezone, provenance, redistribution permission and whether a live feed or external-corridor validation is required.
