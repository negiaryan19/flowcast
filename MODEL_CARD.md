# FlowCast V2 Model Card

## Model Overview

FlowCast trains and selects horizon-specific supervised regression models to forecast **hourly interstate traffic volume (vehicles/hour)** on **I-94 Westbound (ATR 301), Minneapolis–St. Paul** using historical issue-time observations.

- **Supported horizons**: `+1h`, `+3h`, `+6h`, `+12h`, `+24h`
- **Model families evaluated**: Persistence baseline, Weekly seasonal baseline (`t - 168h`), Linear Regression, Ridge Regression, Random Forest Regressor (`n_estimators=80, max_depth=14, min_samples_leaf=4`), and Histogram Gradient Boosting Regressor (`HistGradientBoostingRegressor`)
- **Champion selection policy**: Lowest chronological validation MAE; held-out test split is never used for training, tuning, or champion selection.

## Dataset & Chronological Split

- **Source**: UCI Machine Learning Repository — *Metro Interstate Traffic Volume* (CC BY 4.0)
- **Observed window**: `2012-10-12` to `2018-09-30` (`48,204` raw records -> `52,551` regular hourly slots -> `27,519` forecast-ready +1h rows)
- **+1h Chronological partition**:
  - **Train**: `2012-10-12 14:00:00` to `2017-09-30 14:00:00` (`19,263` rows)
  - **Validation**: `2017-09-30 15:00:00` to `2018-04-07 02:00:00` (`4,128` rows)
  - **Held-out Test**: `2018-04-07 03:00:00` to `2018-09-30 22:00:00` (`4,128` rows)

### Leakage Prevention

- Only observations available at forecast issue time `t` (plus backward-looking lags and rolling windows) are used to predict `traffic_volume` at `t + h`.
- Missing traffic hours are never interpolated from future observations; weather forward-filling uses past values only.
- Chronological non-overlap and anti-leakage perturbation invariants across all five horizons (`1, 3, 6, 12, 24`) are verified in `tests/test_data.py`, `tests/test_validation.py`, and `tests/test_diagnostics.py`.

## Multi-Horizon Evaluation Summary (`reports/model_metrics*.json`)

| Horizon | Champion | Val MAE (veh/h) | Test MAE (veh/h) | Test RMSE (veh/h) | Test R² | WAPE | 90% Interval Coverage (Width) | Artifact Size |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `+1h` | Gradient Boosting | 167.19 | 136.95 | 206.83 | 0.989 | 4.08% | 94.36% (763.1 veh/h) | 591.91 KB |
| `+3h` | Random Forest | 223.69 | 172.60 | 278.41 | 0.980 | 5.14% | 95.54% (1,014.7 veh/h) | 5,611.90 KB |
| `+6h` | Random Forest | 253.13 | 189.40 | 315.64 | 0.975 | 5.65% | 95.72% (1,131.2 veh/h) | 5,538.65 KB |
| `+12h` | Random Forest | 272.12 | 205.52 | 363.73 | 0.966 | 6.12% | 95.70% (1,244.6 veh/h) | 6,007.03 KB |
| `+24h` | Random Forest | 288.53 | 204.58 | 386.46 | 0.962 | 6.08% | 96.43% (1,370.8 veh/h) | 5,825.58 KB |

### +1h Benchmark Comparison (MAE in veh/h)

| Model | Validation MAE | Test MAE |
| :--- | :---: | :---: |
| Persistence baseline | 593.32 | 587.60 |
| Weekly seasonal baseline | 394.44 | 297.79 |
| Linear Regression | 458.14 | 445.21 |
| Ridge Regression | 457.97 | 445.12 |
| Random Forest Regressor | 167.26 | 135.73 |
| Gradient Boosting (Champion) | 167.19 | 136.95 |

## Uncertainty, Explainability & Monitoring

- **Conformal intervals (`ml/intervals.py`)**: Split-conformal absolute residual quantiles calibrated on validation (`80%`, `90%`, `95%`), floored at `0 veh/h`.
  - +1h held-out test coverage / mean width: `80%` -> `85.56%` (`510.03 veh/h`), `90%` -> `94.36%` (`763.09 veh/h`), `95%` -> `97.82%` (`1,023.87 veh/h`).
- **Explainability (`ml/shap_explain.py`, `ml/explain.py`)**: Uses `shap.TreeExplainer` with background expectations to decompose individual forecasts (`base_value + sum(shap_values)`) into additive feature attributions plus single-feature counterfactual sensitivity and global permutation importance. Attributions describe statistical model associations, not causal transport laws.
- **Anomaly & Drift Replay (`ml/anomaly.py`, `ml/diagnostics.py`)**: Combines Isolation Forest normality scoring with trailing Z-score volume spikes and PSI / Z-shift historical replay drift checks (`monitoring_mode = historical_replay`).

## Scope & Ethical / Operational Limitations

- Forecasts apply strictly to historical ATR 301 hourly traffic volumes (2012–2018).
- Does **not** measure or predict live traffic, vehicle speeds, corridor congestion indices, trip travel times, or crash/accident risk.
- Weather counterfactual simulation explores what-if issue-time weather sensitivity inside historical covariate ranges and displays warnings when inputs exceed typical I-94 observations.
