# FlowCast owner and mentor tasks

Updated 7 December 2026 IST. Routine local implementation, regression checks and the public UCI deployment are complete for the current AI/ML review. These remaining items require an owner decision or external evidence.

## Mentor decisions

1. Share [the current review report](../MENTOR_REVIEW_REPORT.md).
2. Confirm acceptance of the evaluated UCI historical volume benchmark and the separate Northline historical multi-output extension (20/20 deep sequence wins and 9.56%–10.52% volume MAPE met; honest congestion macro-F1 `0.759–0.769 < 0.80` and dataset-limited accident-risk ROC-AUC `0.543–0.597 < 0.75` documented).
3. Confirm submission format, deadline and whether a local demo is acceptable. The working planning deadline remains 23 December 2026; it is not a newly confirmed mentor date.
4. Use [the seven-minute demo guide](MENTOR_DEMO_GUIDE.md) to record the final presentation once feedback is incorporated.

## Live Copilot credential correction

The Render service reaches Gemini, but the configured `GEMINI_API_KEY` receives HTTP `403`. In the Google project that owns the key, enable the Gemini Generative Language API and confirm the key's API/application restrictions permit server-side header authentication (`x-goog-api-key`) without HTTP-referrer blocking. Then replace `GEMINI_API_KEY` in Render without pasting it into chat or committing it, redeploy, and submit one grounded forecast question. The local dashboard works when the provider is unavailable, and grounding/fallback behavior is covered by backend and browser tests.

## Branch, CI, and deployment gate

Production `main` is at `3b48058` (auto-deployed on Render). Stabilization fixes, security hardening, `0.4.0` version alignment, 15-tool Copilot expansion, cross-browser/Docker CI checks, and Northline Phase 3 ML/sequence optimizations are verified locally on `fix/production-stabilization`. Meanwhile, the public Vercel site serves stale deployment `dpl_Aqc9nJ8t3HKqowNoYJsukyk4mUVp` (built prior to PR #24 merge) and GitHub has stale historical `codex/*` and `fix/docker-render-build` remote branches. Raw Northline data/artifacts, `reports/`, SQLite files and `.env` secrets remain excluded.

Remaining actions requiring explicit owner credentials or approval:
- **Review & release `fix/production-stabilization`**: Authorize pushing `fix/production-stabilization`, opening and merging its pull request into `main` after CI passes (including `containers` Docker smoke tests and 3-browser Playwright), and redeploying Render.
- **Vercel redeployment & Git integration**: Authorize redeploying the Vercel frontend (`flowcast-traffic-operations`) and verify its GitHub->Vercel push hook targets `main` cleanly.
- **Managed secrets (`Render`)**: Update `GEMINI_API_KEY` (valid Generative Language API key without referrer blocks) and confirm `FLOWCAST_TRUSTED_PROXIES` matches Render's edge proxy CIDR if tighter per-IP rate limiting is desired (`DATABASE_URL` and `FLOWCAST_ALLOW_ORIGINS` are already configured).
- **Optional branch hygiene**: Authorize deleting merged/stale remote `origin/codex/*` and `origin/fix/docker-render-build` branches.
- **External scope sign-off**: Confirm Northline timezone, provenance, redistribution permission and whether a live feed or external-corridor validation is required.
