# Northline Multi-Horizon Error and Calibration Analysis

All results use the held-out test partition. Volume is vehicles per 30-minute window. Subgroups are diagnostic slices of the same test predictions, not model-selection data. This historical test split has been inspected across development cycles rather than remaining an untouched holdout; treat these metrics as internal diagnostic evidence until evaluated on a newer temporal slice.

**Threshold status:** `congestion_level` macro-F1 (`0.759`–`0.769` vs `>= 0.80`) and `accident_risk` ROC-AUC (`0.543`–`0.597` vs `>= 0.75`, positive rate `0.84%–0.85%`, PR-AUC `0.015–0.023`) remain **open unmet targets** after the train/validation challenger study (`scripts/evaluate_northline_candidates.py`).

The [15 December history-feature follow-up](NORTHLINE_ML_TARGET_FOLLOWUP.md)
adds 16 candidate fits and five passing feature-integrity regression cases.
Validation risk ROC-AUC improves to `0.5840–0.5996`, while both required thresholds
remain unmet. Serving models and the historical test results below are unchanged.

## 30 minutes

- Volume residual bias `-4.03`, RMSE `59.94`, p95 absolute error `130.70`.
- Peak MAE `69.86`; off-peak MAE `31.30`.
- Weekday MAE `45.32`; weekend MAE `32.18`.
- Weather-condition MAE: clear `40.17`, cloudy `40.80`, fog `61.63`, rain `50.78`
- Congestion champion `ordinal_gradient_boosting` macro-F1 `0.769`; confusion matrix order Free-flow/Moderate/Heavy/Severe: `[[9387, 514, 0, 0], [329, 3500, 276, 15], [0, 316, 939, 334], [0, 2, 291, 693]]`.
- Risk champion `balanced_bagging` threshold `0.02054`; positive precision/recall/F1 `0.026`/`0.061`/`0.036`; ROC-AUC `0.591` and PR-AUC `0.023`.

### Prediction interval calibration

| Nominal interval | Empirical coverage | Mean width | Calibration samples |
|---:|---:|---:|---:|
| 80% | 77.98% | 124.03 | 15,386 |
| 90% | 88.74% | 185.51 | 15,386 |
| 95% | 94.37% | 250.36 | 15,386 |

## 60 minutes

- Volume residual bias `-4.45`, RMSE `62.04`, p95 absolute error `131.99`.
- Peak MAE `70.47`; off-peak MAE `33.52`.
- Weekday MAE `47.20`; weekend MAE `33.90`.
- Weather-condition MAE: clear `41.59`, cloudy `42.81`, fog `72.09`, rain `56.49`
- Congestion champion `ordinal_gradient_boosting` macro-F1 `0.768`; confusion matrix order Free-flow/Moderate/Heavy/Severe: `[[9399, 473, 0, 0], [357, 3453, 289, 17], [0, 328, 1015, 256], [0, 5, 354, 626]]`.
- Risk champion `xgboost` threshold `0.01431`; positive precision/recall/F1 `0.018`/`0.161`/`0.033`; ROC-AUC `0.597` and PR-AUC `0.022`.

### Prediction interval calibration

| Nominal interval | Empirical coverage | Mean width | Calibration samples |
|---:|---:|---:|---:|
| 80% | 78.55% | 131.86 | 15,369 |
| 90% | 89.48% | 196.58 | 15,369 |
| 95% | 94.72% | 258.71 | 15,369 |

## 90 minutes

- Volume residual bias `-4.94`, RMSE `61.20`, p95 absolute error `131.98`.
- Peak MAE `70.56`; off-peak MAE `32.73`.
- Weekday MAE `46.77`; weekend MAE `33.15`.
- Weather-condition MAE: clear `40.58`, cloudy `42.73`, fog `74.38`, rain `60.31`
- Congestion champion `ordinal_gradient_boosting` macro-F1 `0.769`; confusion matrix order Free-flow/Moderate/Heavy/Severe: `[[9360, 490, 0, 0], [368, 3415, 315, 15], [0, 310, 1020, 256], [0, 2, 348, 643]]`.
- Risk champion `logistic_balanced` threshold `0.01383`; positive precision/recall/F1 `0.020`/`0.147`/`0.035`; ROC-AUC `0.543` and PR-AUC `0.015`.

### Prediction interval calibration

| Nominal interval | Empirical coverage | Mean width | Calibration samples |
|---:|---:|---:|---:|
| 80% | 78.26% | 129.17 | 15,347 |
| 90% | 88.99% | 191.50 | 15,347 |
| 95% | 94.40% | 253.68 | 15,347 |

## 120 minutes

- Volume residual bias `-4.70`, RMSE `63.77`, p95 absolute error `136.36`.
- Peak MAE `71.99`; off-peak MAE `34.65`.
- Weekday MAE `48.91`; weekend MAE `34.29`.
- Weather-condition MAE: clear `42.58`, cloudy `43.58`, fog `80.09`, rain `63.05`
- Congestion champion `ordinal_gradient_boosting` macro-F1 `0.759`; confusion matrix order Free-flow/Moderate/Heavy/Severe: `[[9397, 437, 0, 0], [414, 3381, 286, 25], [0, 343, 867, 379], [0, 2, 266, 730]]`.
- Risk champion `xgboost` threshold `0.01859`; positive precision/recall/F1 `0.021`/`0.073`/`0.032`; ROC-AUC `0.558` and PR-AUC `0.015`.

### Prediction interval calibration

| Nominal interval | Empirical coverage | Mean width | Calibration samples |
|---:|---:|---:|---:|
| 80% | 78.21% | 134.07 | 15,339 |
| 90% | 89.29% | 200.30 | 15,339 |
| 95% | 94.54% | 263.93 | 15,339 |
