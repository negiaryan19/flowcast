# Deployment

## Local container run

Generate a model artifact before starting containers:

```bash
python -m ml.train
docker compose up --build
```

The dashboard is served at `http://localhost:5173` and the API at `http://localhost:8000`.

The Compose file mounts the local ignored `artifacts/` directory into the API container. It is intended for local demonstrations, where the historical model artifact has been trained on the same machine.

## Production checklist

- Set `FLOWCAST_ALLOW_ORIGINS` to the deployed dashboard origin.
- Set `FLOWCAST_COOKIE_SECURE=true` behind HTTPS.
- Store `DATABASE_URL` and any future provider keys only in the host secret manager.
- Use managed PostgreSQL with encrypted transport for user accounts and saved scenario logs.
- Train and validate model artifacts in CI or a controlled training job, then publish accepted artifacts through a registry or protected object storage.
- Put the API behind a reverse proxy that terminates HTTPS and applies request-size and rate controls.

## Limits

This repository does not provision cloud infrastructure, DNS, billing, or a managed database. The project owner must supply deployment credentials and confirm the target hosting environment.
