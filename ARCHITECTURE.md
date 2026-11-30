# FlowCast architecture

FlowCast is a React dashboard backed by a FastAPI service and reproducible Python model pipeline.

```mermaid
flowchart LR
  D[UCI traffic dataset] --> P[Cleaning and feature pipeline]
  P --> T[Horizon model training]
  T --> A[Versioned local model artifacts]
  A --> API[FastAPI]
  API --> UI[React traffic workspace]
  API --> DB[(SQLite or PostgreSQL)]
  DB --> S[Accounts, sessions, saved scenarios]
```

## Data and model boundary

The source represents a historical I-94 traffic recorder near Minneapolis–St Paul. FlowCast forecasts hourly traffic volume for that corridor only. The pipeline keeps train, validation, and test periods chronological. It provides one to 24-hour model artifacts, where artifacts have been generated and evaluated.

## Service boundary

The frontend requests public historical forecast data and uses cookie-backed sessions for local accounts. SQLite is the local default. `DATABASE_URL` selects PostgreSQL for supported production storage. Scenario history queries are always scoped to the authenticated user id.

## Security boundary

Passwords are salted and hashed with scrypt. Session tokens are opaque and stored as hashes. Mutation endpoints reject unexpected browser origins. Production deployments require HTTPS and secure session cookies.
