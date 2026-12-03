# FlowCast interaction audit

Readiness audit started 3 December 2026 IST from the actual worktree. Tests use the five existing 0.5.0 artifacts, a temporary local SQLite database and disabled external providers unless a test explicitly mocks provider transport. Browser and production checks below are separate.

| Page / surface | Interactions covered | Evidence |
| --- | --- | --- |
| Login | Sign-in/register tabs, required form fields, invalid login, password reveal/hide, help open/close, demo entry, session restore/logout | Existing auth/backend tests; `flowcast.spec.ts`, `readiness.spec.ts` |
| Global workspace | All ten navigation destinations, hash routing, mobile navigation, search button/keyboard/filter/empty result/close/Escape, refresh/retry, all five horizons, CSV export, notification dismissal | `readiness.spec.ts` |
| Overview | All 24/48/72-record windows, slider, replay play/pause, chart click/keyboard selection, observed/forecast/interval synchronization, 80/90/95% selectors | `flowcast.spec.ts`, `forecast-context.spec.ts`, `readiness.spec.ts` |
| Network explorer | 2D/3D, zoom in/out, recenter, buildings and simulated-flow toggles, fullscreen/exit/rejection, sensor/details card, history/model-lab navigation | Real MapLibre engine with deterministic test basemap in `readiness.spec.ts`; public tile availability is external |
| Explainability | SHAP/sensitivity selection, exact replay identity, pending state, unsupported response, delayed response after timestamp change | `forecast-context.spec.ts`; backend real-artifact SHAP tests |
| Forecast history | Record window, chart selection, date/time filtering, empty filter, observation ledger and full-identity export | `readiness.spec.ts` |
| Traffic intelligence | All/weekdays/weekends heatmap, heatmap CSV, timestamped anomalies and loading/error/empty states | `flowcast.spec.ts`, `readiness.spec.ts`; supporting backend tests |
| Model lab | Candidate metrics, residual/feature diagnostics, four numeric weather fields/sliders, run/reset, range warnings, saved scenario retry, duplicate/original-context restriction, rename/delete/export | Both main E2E suites; supporting backend tests |
| AI Copilot | Disabled-key state, status retry, form and four suggestions, selected context, wrong-context refusal, clear success/failure, delayed saved history | `forecast-context.spec.ts`, `readiness.spec.ts`; provider transport is mocked for these UI checks |
| System health | Loading/error, artifact/metric cards, observation availability, drift scope/windows/counts | Main E2E suites and monitoring backend tests; live readiness probes tracked separately |
| Reports | History CSV content, evaluation JSON content, print action and summary | `readiness.spec.ts`; print invocation is verified, OS print dialog is not automated |
| Data sources | Provenance, feature/audit cards, dataset link destination/new-tab attributes | `readiness.spec.ts`; external UCI site availability is not an application test |
| Settings | 3D/reduced-motion/compact-number switches, persistence/reload, reset, logout/back-to-login | `readiness.spec.ts` |
| Failure and responsive behavior | Offline/retry dashboard, unavailable WebGL, stale responses, failed saved-data requests, all ten views at phone/tablet/desktop widths | `forecast-context.spec.ts`, `readiness.spec.ts` |

The static control inventory was reviewed against `App.tsx` and every imported component. Read-only charts/tables and informational badges are not represented as actionable controls. Pixel-perfect output, physical mobile hardware, every keyboard/assistive-technology combination and external provider uptime are not implied by this checklist. Final counts, browser engines, fixes and limitations are recorded in `TESTING.md` and the readiness report.

## Unused-code review

- Every runtime frontend dependency is imported by an active entry/component. Build/test dependencies are used by the checked scripts.
- Ruff checks Python unused imports; TypeScript now enables unused local/parameter checks.
- Removed committed generated `vite.config.js` / `.d.ts`: Vite was actually loading the stale JavaScript configuration instead of `vite.config.ts`. A configuration integration test now verifies the selected file and proxy targets; TypeScript config uses `noEmit`.
- Removed `utils/helpers.py`: its sole formatting helper had no imports, entry points, tests or documented consumers. Removed its package inclusion.
- Retained all existing model families, tests, documentation, screenshots and ignored artifacts. Unrelated `reports/axontra-2026-12-01/` content is preserved.
