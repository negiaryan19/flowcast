# Northline Multi-Horizon Error and Calibration Analysis

All results use the held-out test partition. Volume is vehicles per 30-minute window. Subgroups are diagnostic slices of the same test predictions, not model-selection data.

## 30 minutes

- Volume residual bias `-4.82`, RMSE `62.12`, p95 absolute error `133.38`.
- Peak MAE `71.65`; off-peak MAE `32.60`.
- Weekday MAE `46.82`; weekend MAE `33.47`.
- Weather-condition MAE: clear `41.44`, cloudy `42.53`, fog `61.03`, rain `53.54`
- Congestion champion `gradient_boosting` macro-F1 `0.764`; confusion matrix order Free-flow/Moderate/Heavy/Severe: `[[9518, 383, 0, 0], [475, 3343, 285, 17], [0, 327, 911, 351], [0, 4, 274, 708]]`.
- Risk champion `gradient_boosting_balanced` threshold `0.01796`; positive precision/recall/F1 `0.022`/`0.099`/`0.036`; ROC-AUC `0.583` and PR-AUC `0.016`.

### Prediction interval calibration

| Nominal interval | Empirical coverage | Mean width | Calibration samples |
|---:|---:|---:|---:|
| 80% | 78.17% | 128.02 | 15,386 |
| 90% | 88.52% | 191.99 | 15,386 |
| 95% | 94.28% | 254.44 | 15,386 |

## 60 minutes

- Volume residual bias `-5.21`, RMSE `62.96`, p95 absolute error `133.19`.
- Peak MAE `71.56`; off-peak MAE `33.08`.
- Weekday MAE `47.53`; weekend MAE `33.06`.
- Weather-condition MAE: clear `41.29`, cloudy `43.05`, fog `71.58`, rain `59.00`
- Congestion champion `gradient_boosting` macro-F1 `0.755`; confusion matrix order Free-flow/Moderate/Heavy/Severe: `[[9397, 475, 0, 0], [399, 3457, 236, 24], [0, 391, 833, 375], [0, 8, 269, 708]]`.
- Risk champion `xgboost` threshold `0.01296`; positive precision/recall/F1 `0.019`/`0.267`/`0.035`; ROC-AUC `0.591` and PR-AUC `0.018`.

### Prediction interval calibration

| Nominal interval | Empirical coverage | Mean width | Calibration samples |
|---:|---:|---:|---:|
| 80% | 78.20% | 129.24 | 15,369 |
| 90% | 88.94% | 193.79 | 15,369 |
| 95% | 94.57% | 257.79 | 15,369 |

## 90 minutes

- Volume residual bias `-4.26`, RMSE `63.24`, p95 absolute error `134.81`.
- Peak MAE `72.48`; off-peak MAE `33.97`.
- Weekday MAE `48.26`; weekend MAE `34.39`.
- Weather-condition MAE: clear `42.13`, cloudy `43.79`, fog `70.95`, rain `61.92`
- Congestion champion `gradient_boosting` macro-F1 `0.765`; confusion matrix order Free-flow/Moderate/Heavy/Severe: `[[9293, 557, 0, 0], [305, 3515, 280, 13], [0, 343, 947, 296], [0, 7, 320, 666]]`.
- Risk champion `logistic` threshold `0.01888`; positive precision/recall/F1 `0.019`/`0.079`/`0.031`; ROC-AUC `0.551` and PR-AUC `0.017`.

### Prediction interval calibration

| Nominal interval | Empirical coverage | Mean width | Calibration samples |
|---:|---:|---:|---:|
| 80% | 78.20% | 133.89 | 15,347 |
| 90% | 88.80% | 195.78 | 15,347 |
| 95% | 94.31% | 259.67 | 15,347 |

## 120 minutes

- Volume residual bias `-6.49`, RMSE `65.08`, p95 absolute error `138.65`.
- Peak MAE `73.30`; off-peak MAE `35.13`.
- Weekday MAE `49.82`; weekend MAE `34.54`.
- Weather-condition MAE: clear `43.16`, cloudy `44.83`, fog `79.14`, rain `62.93`
- Congestion champion `gradient_boosting` macro-F1 `0.762`; confusion matrix order Free-flow/Moderate/Heavy/Severe: `[[9422, 412, 0, 0], [482, 3305, 303, 16], [0, 323, 979, 287], [0, 3, 336, 659]]`.
- Risk champion `xgboost` threshold `0.01970`; positive precision/recall/F1 `0.018`/`0.050`/`0.027`; ROC-AUC `0.572` and PR-AUC `0.017`.

### Prediction interval calibration

| Nominal interval | Empirical coverage | Mean width | Calibration samples |
|---:|---:|---:|---:|
| 80% | 78.10% | 135.63 | 15,339 |
| 90% | 88.80% | 201.03 | 15,339 |
| 95% | 94.47% | 268.50 | 15,339 |
