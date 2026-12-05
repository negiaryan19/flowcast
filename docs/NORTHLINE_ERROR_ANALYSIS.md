# Northline Multi-Horizon Error and Calibration Analysis

All results use the held-out test partition. Volume is vehicles per 30-minute window. Subgroups are diagnostic slices of the same test predictions, not model-selection data.

## 30 minutes

- Volume residual bias `0.98`, RMSE `59.23`, p95 absolute error `127.19`.
- Peak MAE `68.62`; off-peak MAE `30.54`.
- Weekday MAE `44.37`; weekend MAE `31.44`.
- Weather-condition MAE: clear `39.57`, cloudy `39.28`, fog `53.15`, rain `49.84`
- Congestion champion `gradient_boosting_balanced` macro-F1 `0.766`; confusion matrix order Free-flow/Moderate/Heavy/Severe: `[[9246, 655, 0, 0], [222, 3495, 383, 20], [0, 249, 918, 422], [0, 1, 220, 765]]`.
- Risk champion `gradient_boosting` threshold `0.01785`; positive precision/recall/F1 `0.020`/`0.088`/`0.032`; ROC-AUC `0.590` and PR-AUC `0.018`.

### Prediction interval calibration

| Nominal interval | Empirical coverage | Mean width | Calibration samples |
|---:|---:|---:|---:|
| 80% | 78.86% | 123.12 | 15,386 |
| 90% | 89.21% | 185.21 | 15,386 |
| 95% | 94.25% | 242.65 | 15,386 |

## 60 minutes

- Volume residual bias `0.91`, RMSE `59.38`, p95 absolute error `127.98`.
- Peak MAE `67.97`; off-peak MAE `31.24`.
- Weekday MAE `44.83`; weekend MAE `31.64`.
- Weather-condition MAE: clear `39.62`, cloudy `39.82`, fog `60.88`, rain `53.14`
- Congestion champion `gradient_boosting` macro-F1 `0.757`; confusion matrix order Free-flow/Moderate/Heavy/Severe: `[[9509, 362, 0, 1], [487, 3367, 237, 25], [0, 387, 812, 400], [0, 7, 237, 741]]`.
- Risk champion `xgboost` threshold `0.01192`; positive precision/recall/F1 `0.019`/`0.306`/`0.036`; ROC-AUC `0.600` and PR-AUC `0.019`.

### Prediction interval calibration

| Nominal interval | Empirical coverage | Mean width | Calibration samples |
|---:|---:|---:|---:|
| 80% | 78.51% | 124.86 | 15,369 |
| 90% | 89.17% | 185.55 | 15,369 |
| 95% | 94.40% | 245.05 | 15,369 |

## 90 minutes

- Volume residual bias `0.45`, RMSE `60.95`, p95 absolute error `131.00`.
- Peak MAE `71.00`; off-peak MAE `32.89`.
- Weekday MAE `46.79`; weekend MAE `33.79`.
- Weather-condition MAE: clear `41.26`, cloudy `42.32`, fog `65.57`, rain `58.01`
- Congestion champion `random_forest_balanced` macro-F1 `0.755`; confusion matrix order Free-flow/Moderate/Heavy/Severe: `[[9120, 730, 0, 0], [266, 3443, 389, 15], [0, 277, 958, 351], [0, 3, 300, 690]]`.
- Risk champion `random_forest` threshold `0.01387`; positive precision/recall/F1 `0.019`/`0.237`/`0.035`; ROC-AUC `0.551` and PR-AUC `0.014`.

### Prediction interval calibration

| Nominal interval | Empirical coverage | Mean width | Calibration samples |
|---:|---:|---:|---:|
| 80% | 78.77% | 131.09 | 15,347 |
| 90% | 89.17% | 192.46 | 15,347 |
| 95% | 94.59% | 254.51 | 15,347 |

## 120 minutes

- Volume residual bias `0.62`, RMSE `61.41`, p95 absolute error `131.87`.
- Peak MAE `71.11`; off-peak MAE `33.09`.
- Weekday MAE `47.01`; weekend MAE `33.93`.
- Weather-condition MAE: clear `41.36`, cloudy `42.53`, fog `65.07`, rain `59.70`
- Congestion champion `gradient_boosting_balanced` macro-F1 `0.765`; confusion matrix order Free-flow/Moderate/Heavy/Severe: `[[9240, 594, 0, 0], [271, 3360, 453, 22], [0, 205, 1017, 367], [0, 0, 280, 718]]`.
- Risk champion `random_forest` threshold `0.01335`; positive precision/recall/F1 `0.039`/`0.056`/`0.046`; ROC-AUC `0.572` and PR-AUC `0.017`.

### Prediction interval calibration

| Nominal interval | Empirical coverage | Mean width | Calibration samples |
|---:|---:|---:|---:|
| 80% | 78.14% | 130.07 | 15,339 |
| 90% | 88.73% | 188.74 | 15,339 |
| 95% | 94.36% | 253.42 | 15,339 |
