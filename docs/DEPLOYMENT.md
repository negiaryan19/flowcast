# Deployment

## Local container run

Generate local artifacts before local development if desired (`python -m ml.train`), or start containers cleanly from a self-contained build context:

```bash
docker compose up --build
```

The dashboard is served at `http://localhost:5173` and the API at `http://localhost:8000`.

Root `.dockerignore` allowlists only runtime source, `config/`, `db/`, and `scripts/install_model_bundle.py` (excluding local `artifacts/`, `data/`, `reports/`, `docs/`, and `.env`), while the root `Dockerfile` downloads and SHA-256-verifies the UCI model bundle (`scripts/install_model_bundle.py`). Docker and CI now pin the published `models-v0.6.0` CQR prerelease (`flowcast-models-v0.6.0.clean.tar.gz`), SHA-256 `70e3f4d560877c185091566ab020df849b5ee21dd2cb0fc30e2675c907031027`. The application deployment is still the prior release until the submission source is merged and deployed. Packaging provenance is recorded in the external release manifest; the training source commit is explicitly unknown. Northline assignment datasets and artifacts are not bundled into the public cloud container, so `/api/v1/northline/*` routes fail closed with HTTP `503` in hosted builds while UCI forecasting runs live. The container runs as non-root `flowcast`, checks `/health/ready`, and listens on `${PORT:-8000}`.

## Vercel Frontend + Hosted API Deployment

FlowCast splits cleanly between a static React/Vite frontend (deployable to Vercel Hobby/Pro) and a Python FastAPI + scikit-learn/SHAP backend:

- **Why the API hosts outside Vercel Serverless**: Installed ML dependencies (`scikit-learn`, `scipy`, `shap`, `pandas`, `numpy`) plus multi-horizon `.joblib` artifacts (~35.6 MiB combined locally for `0.6.0`) exceed Vercel Python serverless unzipped bundle size limits. Host FastAPI on Cloud Run, Render (`render.yaml`), Fly.io, Railway, or a Docker VM using the root `Dockerfile`.
- **Frontend (`frontend/`) on Vercel**:
  1. Set Vercel Root Directory to `frontend` (includes `frontend/vercel.json` SPA routing rewrite).
  2. Set `VITE_API_URL` in Vercel Project Settings to your HTTPS backend origin (or add `/api/:path*` + `/health` destination rewrites in `frontend/vercel.json`).
- **Cookie & CORS configuration for split hosting**:
  - **Cross-domain (`VITE_API_URL=https://api.example.com`)**: Set `FLOWCAST_ALLOW_ORIGINS=https://your-app.vercel.app`, `FLOWCAST_COOKIE_SECURE=true`, and `FLOWCAST_COOKIE_SAMESITE=none` on the backend so `HttpOnly` session cookies work over cross-origin HTTPS requests.
  - **Same-origin proxy**: Keep `FLOWCAST_COOKIE_SAMESITE=strict` and `FLOWCAST_COOKIE_SECURE=true` if `/api/*` is reverse-proxied from the Vercel domain.

## Production checklist

- Set `FLOWCAST_ENV=production` and `FLOWCAST_AUTO_MIGRATE=false` (apply [db/schema.sql](../db/schema.sql) in an explicit migration step before booting replicas; `render.yaml` enforces both defaults).
- Set `FLOWCAST_ALLOW_ORIGINS` to the deployed dashboard origin (never `*` in production).
- Set `FLOWCAST_COOKIE_SECURE=true` behind HTTPS (and `FLOWCAST_COOKIE_SAMESITE=none` if hosting frontend and API on separate origins).
- Set `FLOWCAST_TRUSTED_PROXIES` to explicit reverse-proxy CIDRs (never `*`) so `api/rate_limit.py` parses `X-Forwarded-For` right-to-left without trusting spoofed client headers.
- Store `DATABASE_URL` and `GEMINI_API_KEY` only in the host secret manager — never commit `.env`. Gemini requests authenticate via the `x-goog-api-key` HTTP header cleanly.
- Use managed PostgreSQL / Supabase (Session Pooler URI; SSL `sslmode=require` is automatically enforced for remote hosts) for `users`, `sessions`, `scenario_logs`, `alert_preferences`, and `copilot_messages`.
- Set `FLOWCAST_LOG_SCENARIOS=true` if running on local SQLite and scenario persistence is desired (PostgreSQL persists scenarios automatically).
- Train and validate model artifacts in CI or a controlled training job (`python -m ml.train`), then publish accepted artifacts through a container build or protected object storage.
- Put the API behind a reverse proxy that terminates HTTPS and applies request-size and rate controls.

## Limits

This repository does not provision cloud infrastructure, DNS, billing, or a managed database. The project owner must supply deployment credentials and confirm the target hosting environment.
# Frontend/API compatibility and hosted verification

Deploy or roll back the frontend and API as a compatible pair. A new frontend
rejects analysis responses from older APIs that omit validated model context;
refreshing cannot repair that version mismatch. Do not bypass the context check.

The Python smoke command checks HTML metadata and the supplied API endpoint
independently. Before declaring the hosted dashboard verified, also open the
deployed UI, inspect its browser Network requests, and confirm forecast/model
requests use the intended backend origin and return the expected CQR version.
Exercise sign-in, session persistence and saved scenarios on those hosted origins.
Successful independent smoke probes alone do not prove the UI's API routing.
