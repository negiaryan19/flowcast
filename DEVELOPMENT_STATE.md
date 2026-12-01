# Development state

Updated: 1 December 2026

## Complete and merged

- Historical one-hour traffic forecasting with chronological evaluation.
- React 3D traffic workspace, replay controls, reporting, local accounts, and weather sensitivity scenarios.
- SQLite and PostgreSQL account/session adapter with user-scoped saved scenario history.
- Multi-horizon training framework for 1, 3, 6, 12, and 24 hours.
- Model candidate benchmark framework and calibrated prediction-interval framework.
- Feature-importance and forecast sensitivity framework.
- Compressed model artifacts with measured serialized size in each evaluation report.
- Explicit chronological split verification before every training run.
- Observed weekday-hour traffic pattern heatmap framework.
- GitHub Actions backend and frontend checks.

## Requires a fresh model-training run

The current local artifact predates the multi-horizon, interval, explanation, and traffic-pattern fields. Run `python -m ml.train` from the project environment to generate the current artifacts before demonstrating those features.

## Next implementation priorities

1. Train and review every horizon artifact; publish measured results.
2. Add residual diagnostics and anomaly detection. **Completed:** the Isolation Forest is fitted only on the chronological training split and exposes held-out anomaly scores after retraining.
3. Add traffic alert preferences after a user-preferences data model is complete.
4. Add browser acceptance tests and deployment smoke checks.

## External requirements

- A Supabase/Postgres connection string is required to exercise PostgreSQL persistence.
- HTTPS hosting is required before setting secure cookies.
- No live traffic, incident, travel-time, or accident-risk claim is supported by the current dataset.
