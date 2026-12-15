# FlowCast Model Card (UCI I-94 Volume Benchmark)

Evaluation refreshed: 14 December 2026 (`0.6.0-h1..h24`, deterministic CQR release bundle). Previously deployed baseline bundle: `0.5.0-h1..h24` (symmetric residual conformal only; trained 2 December 2026). Artifact schema: `2`.

## Task, source and timing

Predict hourly I-94 westbound ATR 301 traffic volume in `vehicles/hour` at target time **`issue_time + horizon_hours`** for horizons `1, 3, 6, 12, and 24`.

- **Source**: [UCI Metro Interstate Traffic Volume](https://archive.ics.uci.edu/dataset/492/metro+interstate+traffic+volume), John Hogue, CC BY 4.0 (`uci_dataset_id: 492`, CSV SHA-256 `749c90d720360a4215bb15345526073c079ba4cc95e3fa558796d083f85fce9e`).
- **Source window**: `2012-10-02 09:00:00` → `2018-09-30 23:00:00` (48,204 raw records; 52,551 regular hourly slots).
- **Timestamp policy**: Source-local wall-clock timestamps preserved for historical replay (distinct from external live Open-Meteo `UTC` weather telemetry in `SystemHealth`). Actual source feed delay is unestablished; evaluation assumes hourly observations are available at their timestamp.

Duplicate timestamps are aggregated before hourly reindexing. Missing traffic remains missing; invalid weather becomes missing and past weather may carry forward at most three hours. Complete eligible rows require current volume, 24h/168h lags, 6h/24h trailing means, issue-time weather/calendar, both baseline predictions, and the observed target.

## Leakage controls and model selection

All 16 model features come strictly from issue-time or earlier observations (no target-hour measured weather or future volume). Persistence predicts issue-time volume; weekly seasonal predicts recorded volume at `target_time - 168h`.

Chronological fractions are **70% train / 7.5% validation / 7.5% calibration / 15% test**, purged across every boundary (`previous target maximum < next issue minimum`), removing `3 / 9 / 18 / 36 / 72` rows for `+1h / +3h / +6h / +12h / +24h`.

Validation MAE selected **Random Forest** (`n_estimators=80`, `max_depth=14`, `min_samples_leaf=4`, `random_state=42`) at all five horizons. Optional **LightGBM** (`4.7.0`, ~217–219 KB vs ~7.1–7.8 MB RF) was benchmarked alongside core candidates and trailed RF validation MAE across every horizon.

## Held-out point-forecast results (`0.6.0-h1..h24`)

| Horizon | Champion / version | Val MAE | Test MAE | Test RMSE | Test WAPE | Test R² | Test n |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| +1h | Random Forest / 0.6.0-h1 | 163.06 | 135.71 | 208.65 | 4.04% | 0.9889 | 4,128 |
| +3h | Random Forest / 0.6.0-h3 | 219.73 | 172.52 | 278.12 | 5.14% | 0.9803 | 4,121 |
| +6h | Random Forest / 0.6.0-h6 | 250.15 | 189.48 | 315.76 | 5.65% | 0.9746 | 4,109 |
| +12h | Random Forest / 0.6.0-h12 | 273.35 | 205.66 | 364.07 | 6.12% | 0.9663 | 4,096 |
| +24h | Random Forest / 0.6.0-h24 | 285.45 | 204.59 | 386.71 | 6.08% | 0.9618 | 4,087 |

### Baseline & optional LightGBM challenger comparison (vehicles/hour)

| Horizon | Persistence test MAE | Weekly seasonal test MAE | LightGBM val MAE | LightGBM test MAE | LightGBM test RMSE | Purged rows |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| +1h | 587.60 | 297.79 | 166.35 | 137.17 | 206.93 | 3 |
| +3h | 1504.31 | 298.07 | 227.09 | 177.53 | 279.84 | 9 |
| +6h | 2407.42 | 296.47 | 259.03 | 195.66 | 320.46 | 18 |
| +12h | 3246.31 | 295.95 | 286.54 | 210.87 | 370.78 | 36 |
| +24h | 541.02 | 296.12 | 299.20 | 214.34 | 388.35 | 72 |

## Uncertainty intervals: CQR vs. Residual Conformal

Each `0.6.0` artifact serves **Conformalized Quantile Regression (CQR)** using training-fitted `HistGradientBoostingRegressor` quantile curves calibrated independently on the calibration split (legacy residual conformal bundles remain supported when quantile models are absent; partial CQR artifacts fail closed). Bounds are floored at `0`.

### Active CQR held-out coverage & width (`interval_method = "cqr"`, quantile `p50_mae`)

| Horizon | Cal n | Test n | CQR 80% cov / width | CQR 90% cov / width | CQR 95% cov / width | P50 MAE |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| +1h | 2,063 | 4,128 | 84.30% / 503.18 | 91.96% / 754.45 | 96.58% / 1167.57 | 134.48 |
| +3h | 2,057 | 4,121 | 83.94% / 686.47 | 91.94% / 1065.54 | 97.14% / 1565.91 | 180.56 |
| +6h | 2,049 | 4,109 | 85.62% / 764.96 | 93.28% / 1153.99 | 97.20% / 1726.36 | 194.78 |
| +12h | 2,035 | 4,096 | 84.11% / 746.78 | 93.36% / 1210.62 | 97.22% / 1723.88 | 203.16 |
| +24h | 2,019 | 4,087 | 84.93% / 785.37 | 93.05% / 1152.29 | 96.72% / 1541.78 | 200.00 |

### Legacy symmetric residual conformal (`0.5.0` fallback baseline)

| Horizon | Residual 80% cov / width | Residual 90% cov / width | Residual 95% cov / width |
| --- | ---: | ---: | ---: |
| +1h | 87.26% / 541.49 | 94.69% / 770.23 | 97.77% / 1042.67 |
| +3h | 86.68% / 661.57 | 96.41% / 1084.02 | 98.59% / 1572.76 |
| +6h | 87.10% / 720.29 | 96.57% / 1256.95 | 98.61% / 1844.36 |
| +12h | 87.33% / 783.31 | 96.34% / 1336.54 | 98.17% / 1962.75 |
| +24h | 89.70% / 872.39 | 97.04% / 1473.79 | 98.24% / 2026.44 |

### Subgroup coverage audit (evaluated separately per served method)

CQR subgroup coverage (`cqr_subgroup_coverage`, Peak weekday / Night / High-vol) evaluated directly from served CQR bounds:

| Horizon | CQR 80% Peak / Night / High-vol | CQR 90% Peak / Night / High-vol | CQR 95% Peak / Night / High-vol |
| --- | --- | --- | --- |
| +1h | 75.91% / 88.36% / 82.32% | 86.32% / 93.64% / 90.93% | 92.87% / 97.75% / 95.85% |
| +3h | 79.06% / 85.59% / 83.05% | 85.96% / 94.71% / 90.13% | 92.40% / 98.92% / 95.91% |
| +6h | 79.44% / 88.79% / 85.08% | 89.07% / 94.74% / 93.26% | 93.77% / 98.54% / 96.86% |
| +12h | 78.36% / 85.88% / 84.95% | 89.01% / 95.59% / 93.88% | 94.97% / 99.02% / 97.79% |
| +24h | 79.51% / 88.56% / 84.57% | 89.87% / 94.77% / 93.29% | 94.82% / 97.73% / 97.20% |

Compared with symmetric residual conformal (`+1h` 90% Night `99.41%`, Peak `88.77%`), CQR eliminates extreme overnight over-coverage and narrows global 90% intervals across every horizon, while empirical 80%/90% coverage during weekday rush hours (`75.9%–79.5%` at 80%, `86.0%–89.9%` at 90%) still sits slightly below nominal due to higher daytime traffic volatility and temporal autocorrelation.

## Issue and target boundaries

| Horizon | Partition | Issue-time start → end | Latest label target | Rows |
| --- | --- | --- | --- | ---: |
| +1h | train / val / cal / test | `2012-10-12 14:00` .. `2018-09-30 22:00` | `2018-09-30 23:00` | 19,262 / 2,063 / 2,063 / 4,128 |
| +3h | train / val / cal / test | `2012-10-12 14:00` .. `2018-09-30 20:00` | `2018-09-30 23:00` | 19,225 / 2,057 / 2,057 / 4,121 |
| +6h | train / val / cal / test | `2012-10-12 17:00` .. `2018-09-30 17:00` | `2018-09-30 23:00` | 19,169 / 2,048 / 2,049 / 4,109 |
| +12h | train / val / cal / test | `2012-10-12 14:00` .. `2018-09-30 11:00` | `2018-09-30 23:00` | 19,098 / 2,036 / 2,035 / 4,096 |
| +24h | train / val / cal / test | `2012-10-12 14:00` .. `2018-09-29 23:00` | `2018-09-30 23:00` | 19,045 / 2,019 / 2,019 / 4,087 |

## Explanations, scenarios, monitoring & limitations

- **SHAP**: Uses the horizon's exact `0.6.0` champion and issue-time row; expected value plus additive contributions (with explicit output-floor adjustment if needed) equals the prediction.
- **Scenarios**: Fix issue time, target time, horizon, and model version; mutate only temperature, rain, snow, and clouds while surfacing measured training-range extrapolation warnings (including invariant snow).
- **Anomalies & monitoring**: Isolation Forest + rolling Z-score refitted strictly on `train`; as-of monitoring excludes targets later than the selected issue time.
- **Limitations**: Single historical US interstate recorder ending 2018; repeatedly evaluated during development; not calibrated for external corridors, real-time congestion/speed/travel-time/risk claims, or live feeds. Simulated 3D map vehicles are visual only.
