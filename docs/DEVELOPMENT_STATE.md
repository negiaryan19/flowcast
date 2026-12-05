# FlowCast Development State

Updated 6 December 2026 from measured repository evidence.

## Mentor-review readiness

- Existing UCI I-94 demo: complete local historical replay with five hourly horizons.
- Northline data pipeline: complete for 25 segments and four half-hour horizons.
- Required classical and recurrent model families: implemented, trained and honestly benchmarked.
- Volume accuracy target: met. Congestion, risk and sequence-superiority targets: not met.
- React, FastAPI and Streamlit surfaces: implemented and verified. The full local run passed
  **184 backend tests** with 3 PostgreSQL-only skips, all **12 Streamlit views**, and **22 browser
  workflows**, including real Northline artifact replay, SHAP, scenarios and responsive layout.
- Raw data provenance, timezone and redistribution permission: owner/mentor confirmation required.

## Production-release readiness

FlowCast is a local internship demonstration. Northline source data and models are not packaged in
the production Docker image, and deployment is intentionally outside this branch. A live Gemini call,
external PostgreSQL production instance and production hosting still require owner credentials and a
separate deployment decision. Historical assignment data must not be described as a live feed.
The production frontend build succeeds; MapLibre remains an intentionally lazy-loaded spatial
chunk (about 1.07 MB minified / 298 KB gzip) and triggers Vite's advisory threshold.
The local npm security audit reports zero vulnerabilities. A fresh Docker build could not be
executed in this session because Docker Desktop was not running; the Dockerfile and clean build
context were reviewed, but container runtime verification remains open.

## Evidence index

- [Northline requirements](NORTHLINE_REQUIREMENTS.md)
- [Data quality](NORTHLINE_DATA_QUALITY.md)
- [Model cards](NORTHLINE_MODEL_CARDS.md)
- [Technical report](NORTHLINE_TECHNICAL_REPORT.md)
- [Evaluation](NORTHLINE_EVALUATION.md)
- [Error analysis](NORTHLINE_ERROR_ANALYSIS.md)
- [Testing](TESTING.md)
- [Mentor demo](MENTOR_DEMO_GUIDE.md)

## Remaining owner tasks

1. Confirm with the mentor whether supplied Northline files may be redistributed or must stay local.
2. Confirm the Northline source timezone and whether the segment names/coordinates are synthetic.
3. Review the unmet PRD thresholds with the mentor; do not present them as achieved.
4. Provide a Gemini key only if a live provider demonstration is required.
5. Approve any deployment, production database connection or main-branch merge separately.
