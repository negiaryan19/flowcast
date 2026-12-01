# Security Architecture & Policy

FlowCast is an analytical forecasting and decision-support application. Even as a historical research platform, it enforces strict defaults for authentication, storage isolation, browser transport, and AI tool invocation.

## 1. Authentication & Session Handling

- **Password hashing**: Accounts in `api/auth.py` hash passwords with `hashlib.scrypt` using a unique per-user random salt. Plaintext passwords are never logged, echoed in validation errors, or stored.
- **Session cookies**: Active sessions are stored server-side as SHA-256 digests of random session tokens and delivered via `HttpOnly` cookies (`flowcast_session`).
- **Transport cookie flags**: Set `COOKIE_SECURE=true` in production HTTPS environments (see `.env.example`).
- **CSRF / Origin validation**: Mutating endpoints verify browser origin headers via `check_origin` alongside `SameSite` cookie protections and restrictive CORS methods.
- **Authentication throttling**: Repeated failed authentication requests are throttled to slow credential stuffing attempts.
- **Known account scope**: FlowCast local workspace accounts do not currently include external email verification or automated password recovery workflows; users should choose unique workspace passwords.

## 2. Database & Credential Protection

- **User-scoped persistence**: Saved weather counterfactual scenarios (`scenario_logs`), alert thresholds/acknowledgments (`alert_preferences`), and AI Copilot chat threads (`copilot_messages`) are isolated by authenticated `user_id` with foreign-key ownership checks on read, rename, and delete routes.
- **Remote SSL enforcement**: When `DATABASE_URL` points to PostgreSQL / Supabase on non-local hosts, `api/db.py` automatically enforces `sslmode=require` unless explicitly overridden.
- **Redacted error messages**: Database connection failures raise `StorageUnavailableError` with sanitized messages and `raise ... from None` so connection strings or passwords are never leaked to HTTP clients.
- **Local vs remote state**: `.env` is excluded via `.gitignore`; never commit secrets, service-role keys, or live `DATABASE_URL` credentials.

## 3. HTTP & Frontend Protections

- Security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, etc.) are attached to API responses and verified in `tests/test_api.py`.
- All SQL queries in `api/db.py` use parameterized bindings (`?` on SQLite, translated `%s` on PostgreSQL) with no dynamic SQL interpolation.

## 4. AI Copilot Guardrails

- The `/api/v1/copilot/chat` assistant executes strictly read-only, schema-validated functions against loaded model artifacts (`get_traffic_forecast`, `get_traffic_statistics`, `compare_models`, `get_model_health`, `simulate_weather_scenario`, etc.).
- Model prompts and user messages cannot execute shell commands, arbitrary SQL, or filesystem mutations.
- If `GEMINI_API_KEY` is absent on the server, Copilot fails closed with HTTP `503` and an honest status indicator rather than fabricating AI answers.

## 5. Dependency & Container Hygiene

- CI validates `ruff check` on backend code and `npm audit --audit-level=high` + `tsc -b` + `vite build` on frontend code.
- Update dependencies cautiously and never disable security checks (`--no-verify`, relaxed SSL, or public anonymous writes) in production.

## Reporting a Vulnerability

If you discover a security bug or credential exposure, do not open a public issue with exploit details or sensitive data. Report it privately to the repository maintainer so it can be verified and patched first.
