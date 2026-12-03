-- FlowCast PostgreSQL / Supabase schema.
-- Safe to run repeatedly with: python -m api.migrate
-- PostgreSQL automatic migration is disabled unless explicitly opted in.

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    salt BYTEA NOT NULL,
    password_hash BYTEA NOT NULL,
    created_at DOUBLE PRECISION NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at DOUBLE PRECISION NOT NULL
);

CREATE INDEX IF NOT EXISTS session_expiry ON sessions(expires_at);

CREATE TABLE IF NOT EXISTS scenario_logs (
    id BIGSERIAL PRIMARY KEY,
    user_id TEXT REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL DEFAULT '',
    model_version TEXT NOT NULL,
    overrides_json JSONB NOT NULL,
    context_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    baseline_prediction DOUBLE PRECISION NOT NULL,
    scenario_prediction DOUBLE PRECISION NOT NULL,
    difference DOUBLE PRECISION NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE scenario_logs ADD COLUMN IF NOT EXISTS user_id TEXT REFERENCES users(id) ON DELETE CASCADE;

ALTER TABLE scenario_logs ADD COLUMN IF NOT EXISTS name TEXT NOT NULL DEFAULT '';

ALTER TABLE scenario_logs ADD COLUMN IF NOT EXISTS context_json JSONB NOT NULL DEFAULT '{}'::jsonb;

CREATE INDEX IF NOT EXISTS scenario_logs_user_created_at_idx
    ON scenario_logs(user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS alert_preferences (
    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    volume_threshold DOUBLE PRECISION NOT NULL DEFAULT 5000,
    uncertainty_width_threshold DOUBLE PRECISION NOT NULL DEFAULT 1000,
    dismissed_ids_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS copilot_messages (
    id BIGSERIAL PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    tools_used_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS copilot_messages_user_idx
    ON copilot_messages(user_id, id DESC);

CREATE TABLE IF NOT EXISTS rate_limits (
    bucket_key TEXT PRIMARY KEY,
    attempts INTEGER NOT NULL,
    reset_at DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS rate_limits_expiry ON rate_limits(reset_at);
