# FlowCast owner and mentor tasks

Updated 7 December 2026 IST. Routine local implementation, regression checks and the public UCI deployment are complete for the current AI/ML review. These remaining items require an owner decision or external evidence.

## Mentor decisions

1. Share [the current review report](../MENTOR_REVIEW_REPORT.md).
2. Confirm acceptance of the evaluated UCI historical volume benchmark and the separate Northline historical multi-output extension, including its unmet congestion/risk/sequence thresholds.
3. Confirm submission format, deadline and whether a local demo is acceptable. The working planning deadline remains 23 December 2026; it is not a newly confirmed mentor date.
4. Use [the seven-minute demo guide](MENTOR_DEMO_GUIDE.md) to record the final presentation once feedback is incorporated.

## Live Copilot credential correction

The Render service reaches Gemini, but the configured key receives HTTP `403`. In the Google project that owns the key, enable the Gemini Generative Language API and confirm the key's API/application restrictions permit that API. Then replace `GEMINI_API_KEY` in Render without pasting it into chat or committing it, redeploy, and submit one grounded forecast question. The local dashboard works when the provider is unavailable, and grounding/fallback behavior is covered by backend and browser tests.

## Branch, CI, and deployment gate

The deployed bundle commit is `d605d01` on `codex/deploy-model-bundle`. Follow-up readiness fixes through `aeed538` passed GitHub Actions before the branch was synchronized with `main`. Raw Northline data/artifacts, `reports/`, SQLite files and `.env` secrets remain excluded.

Remaining actions requiring explicit owner credentials or approval:
- **Readiness patch release**: Review the verified `codex/deploy-model-bundle` pull request before merging or redeploying the current fixes.
- **Managed secret**: Correct `GEMINI_API_KEY` in Render. `DATABASE_URL` and `FLOWCAST_ALLOW_ORIGINS` are already configured for the public UCI deployment.
- **External scope sign-off**: Confirm Northline timezone, provenance, redistribution permission and whether a live feed or external-corridor validation is required.
