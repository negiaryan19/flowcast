# FlowCast model card

Evaluation run: 2 December 2026; verification completed 3 December IST. Artifact schema 2; model versions 0.5.0-h1, h3, h6, h12, h24.

## Task, source and timing

Predict hourly I-94 westbound ATR 301 traffic volume in vehicles/hour at target time **issue time + horizon hours** for horizons 1, 3, 6, 12 and 24. Source: [UCI Metro Interstate Traffic Volume](https://archive.ics.uci.edu/dataset/492/metro+interstate+traffic+volume), John Hogue, CC BY 4.0. Source window is **2012-10-02 09:00:00 → 2018-09-30 23:00:00**, with 48,204 raw records and 52,551 regular hourly slots.

Timestamps preserve source-local wall-clock values. They are not UTC or Asia/Kolkata timestamps. DST ambiguity and actual feed availability delay are not established by this dataset. The evaluation assumes a recorded hourly observation is available at its timestamp.

Duplicate timestamps are aggregated before hourly reindexing. Missing traffic remains missing. Invalid weather becomes missing; past weather may be carried forward no more than three hours. Complete eligible rows require current volume, 24h/168h lags, 6h/24h trailing means, issue-time weather/calendar, both baseline predictions and the observed target. This common eligibility rule makes candidate comparisons fair but excludes difficult missing-data cases.

## Leakage controls and model selection

The 16 model features come exclusively from issue-time or earlier observations. No target-hour measured weather or intervening future volume is supplied. Calendar features describe issue time, which is known in advance. No learned imputer or scaler is fitted outside training.

The persistence baseline predicts volume at issue time. Weekly seasonal predicts the recorded volume at **target time minus 168h**, which is before issue time for all supported horizons. Both baselines and four learned candidates (linear regression, Ridge, Random Forest, histogram Gradient Boosting) are measured on identical rows within each horizon.

Chronological fractions are 70% train, 7.5% validation for champion selection, 7.5% independent interval calibration, 15% test. Rows whose labels are unavailable before the next partition begins are purged: **previous target maximum < next issue minimum**. The model is fitted only on training rows, selected by validation MAE, and not refitted using test data.

Random Forest won each validation comparison: 80 trees, max depth 14, min samples per leaf 4, random seed 42. Baselines remain eligible champions; none won here. Negative model outputs are floored at zero consistently in evaluation and serving.

## Held-out results

| Horizon | Champion / version | MAE (veh/h) | RMSE (veh/h) | WAPE | Test samples | 90% coverage |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| +1h | Random Forest / 0.5.0-h1 | 135.71 | 208.65 | 4.04% | 4,128 | 94.69% |
| +3h | Random Forest / 0.5.0-h3 | 172.52 | 278.12 | 5.14% | 4,121 | 96.41% |
| +6h | Random Forest / 0.5.0-h6 | 189.48 | 315.76 | 5.65% | 4,109 | 96.57% |
| +12h | Random Forest / 0.5.0-h12 | 205.66 | 364.07 | 6.12% | 4,096 | 96.34% |
| +24h | Random Forest / 0.5.0-h24 | 204.59 | 386.71 | 6.08% | 4,087 | 97.04% |

| Horizon | Persistence test MAE | Weekly seasonal test MAE | RF validation MAE | RF test MAE | Purged rows |
| --- | ---: | ---: | ---: | ---: | ---: |
| +1h | 587.60 | 297.79 | 163.06 | 135.71 | 3 |
| +3h | 1504.31 | 298.07 | 219.73 | 172.52 | 9 |
| +6h | 2407.42 | 296.47 | 250.15 | 189.48 | 18 |
| +12h | 3246.31 | 295.95 | 273.35 | 205.66 | 36 |
| +24h | 541.02 | 296.12 | 285.45 | 204.59 | 72 |

MAE and RMSE are vehicles/hour. WAPE = sum absolute error / sum actual volume × 100. These are regression errors, not “accuracy percentages.” Models are selected using validation, never the test leaderboard.

## Issue and target boundaries

Every row below records issue-time boundaries and the last target label after purging. Full target starts, dataset checksum, candidate metrics and counts are in [the evaluation snapshot](docs/evaluation-2026-12-02.json).

| Horizon | Partition | Issue-time start → end | Latest label target | Rows |
| --- | --- | --- | --- | ---: |
| +1h | train | 2012-10-12 14:00:00 → 2017-09-30 13:00:00 | 2017-09-30 14:00:00 | 19262 |
| +1h | validation | 2017-09-30 15:00:00 → 2018-01-01 13:00:00 | 2018-01-01 14:00:00 | 2063 |
| +1h | calibration | 2018-01-01 15:00:00 → 2018-04-07 01:00:00 | 2018-04-07 02:00:00 | 2063 |
| +1h | test | 2018-04-07 03:00:00 → 2018-09-30 22:00:00 | 2018-09-30 23:00:00 | 4128 |
| +3h | train | 2012-10-12 14:00:00 → 2017-09-30 12:00:00 | 2017-09-30 15:00:00 | 19225 |
| +3h | validation | 2017-09-30 16:00:00 → 2018-01-01 12:00:00 | 2018-01-01 15:00:00 | 2057 |
| +3h | calibration | 2018-01-01 16:00:00 → 2018-04-07 00:00:00 | 2018-04-07 03:00:00 | 2057 |
| +3h | test | 2018-04-07 04:00:00 → 2018-09-30 20:00:00 | 2018-09-30 23:00:00 | 4121 |
| +6h | train | 2012-10-12 17:00:00 → 2017-09-30 23:00:00 | 2017-10-01 05:00:00 | 19169 |
| +6h | validation | 2017-10-01 06:00:00 → 2018-01-01 17:00:00 | 2018-01-01 23:00:00 | 2048 |
| +6h | calibration | 2018-01-02 00:00:00 → 2018-04-07 06:00:00 | 2018-04-07 12:00:00 | 2049 |
| +6h | test | 2018-04-07 13:00:00 → 2018-09-30 17:00:00 | 2018-09-30 23:00:00 | 4109 |
| +12h | train | 2012-10-12 14:00:00 → 2017-10-01 14:00:00 | 2017-10-02 02:00:00 | 19098 |
| +12h | validation | 2017-10-02 03:00:00 → 2018-01-02 02:00:00 | 2018-01-02 14:00:00 | 2036 |
| +12h | calibration | 2018-01-02 15:00:00 → 2018-04-07 07:00:00 | 2018-04-07 19:00:00 | 2035 |
| +12h | test | 2018-04-07 20:00:00 → 2018-09-30 11:00:00 | 2018-09-30 23:00:00 | 4096 |
| +24h | train | 2012-10-12 14:00:00 → 2017-10-01 13:00:00 | 2017-10-02 13:00:00 | 19045 |
| +24h | validation | 2017-10-02 14:00:00 → 2018-01-01 19:00:00 | 2018-01-02 19:00:00 | 2019 |
| +24h | calibration | 2018-01-02 20:00:00 → 2018-04-06 16:00:00 | 2018-04-07 16:00:00 | 2019 |
| +24h | test | 2018-04-07 17:00:00 → 2018-09-29 23:00:00 | 2018-09-30 23:00:00 | 4087 |

## Prediction intervals

Absolute residual quantiles are fitted exclusively on the independent calibration split using finite-sample rank ceil((n+1) × level), capped at n. Bounds are prediction ± quantile with a zero lower floor. The held-out test period supplies only coverage and mean width measurements.

| Horizon | Calibration n | 80% coverage / width | 90% coverage / width | 95% coverage / width |
| --- | ---: | ---: | ---: | ---: |
| +1h | 2063 | 87.26% / 541.49 | 94.69% / 770.23 | 97.77% / 1042.67 |
| +3h | 2057 | 86.68% / 661.57 | 96.41% / 1084.02 | 98.59% / 1572.76 |
| +6h | 2049 | 87.10% / 720.29 | 96.57% / 1256.95 | 98.61% / 1844.36 |
| +12h | 2035 | 87.33% / 783.31 | 96.34% / 1336.54 | 98.17% / 1962.75 |
| +24h | 2019 | 89.70% / 872.39 | 97.04% / 1473.79 | 98.24% / 2026.44 |

Each entry is empirical coverage (%) / average width (vehicles/hour). These global intervals are conservative overall on the reported test period, while residual variance varies strongly by time of day. Subgroup audit coverage (`interval_subgroup_coverage`) on held-out targets:

| Horizon | 80% Peak / Night / High-vol | 90% Peak / Night / High-vol | 95% Peak / Night / High-vol |
| --- | --- | --- | --- |
| +1h | 73.33% / 98.14% / 82.19% | 88.77% / 99.41% / 93.20% | 95.56% / 99.80% / 97.47% |
| +3h | 78.48% / 98.43% / 84.94% | 95.32% / 99.22% / 97.08% | 98.48% / 99.61% / 99.29% |
| +6h | 78.61% / 97.17% / 85.41% | 95.18% / 98.93% / 97.64% | 98.00% / 99.61% / 99.35% |
| +12h | 78.60% / 97.84% / 85.41% | 93.57% / 99.71% / 97.07% | 97.31% / 99.80% / 99.15% |
| +24h | 84.22% / 98.22% / 89.45% | 95.05% / 99.41% / 98.37% | 97.29% / 99.61% / 99.54% |

Constant symmetric quantiles under-cover 80% peak weekday rush hours (`+1h..+12h`) and `+1h` 90% peak weekday (`88.77%`) while over-covering low-volume overnight hours (`00–05`). Conditional 3-group conformal calibration (`night`, `peak_weekday`, `daytime_other`) improved 80% peak coverage (`84.1%–94.7%`) in evaluation, though `+12h` night 90% dipped marginally (`89.8%`) under smaller group sample sizes (~500 calibration rows). Global calibration (`calibrate_intervals`) is preserved for `0.5.0` artifact compatibility; conditional/difficulty-normalized conformal intervals are deferred to V3. Time-series dependence and shift mean exchangeable-data conformal guarantees cannot be assumed for this corridor, and no live future coverage is claimed.

Hourly error diagnostics (`hourly_error`), weekday error diagnostics (`weekday_error`), and time-of-week segment slices (`peak_weekday`, `off_peak_weekday`, `weekend`) group held-out residuals by forecasted **target timestamp** (`target_time`), matching forecast labels.

## Explanations, scenarios and monitoring

SHAP uses the selected horizon's exact model and retained issue-time feature row. The expected model output plus all SHAP contributions reproduces the prediction; if a raw prediction needs non-negative clipping, an explicit output-floor adjustment preserves that identity. Baseline models without SHAP support return an unavailable state. Single-feature reference sensitivity is labeled separately and is not a SHAP decomposition or causal estimate.

Weather scenarios retain issue time, target time, horizon and model version. Only temperature, rain, snow and cloud inputs may change. Measured training ranges supply extrapolation warnings; invariant snow inputs explicitly lack learned variation. Traffic history and calendar remain fixed. User-owned saved scenarios retain context; legacy rows with no context are marked unavailable for context-bound duplication.

Isolation Forest and anomaly normalization are fitted on training data; rolling statistics use past observations. Anomaly timestamps identify observations at issue time, not later forecast targets. Alerts distinguish issued volume/interval forecasts from observed anomalies. Monitoring error windows include only issued forecasts whose targets have observations available by the selected issue time; fewer than 10 eligible observations produces an insufficient-data state. Whole-test drift diagnostics remain labeled retrospective, separate from the as-of window.

## Artifact reproduction and limitations

Run `python -m ml.train` after dataset acquisition; see [the testing guide](docs/TESTING.md) for the verified local interpreter and isolation options. Compressed artifact sizes range approximately 5.4–5.9 MiB per horizon, 28.3 MiB combined. Warm batch inference took approximately 11.6–14.5 ms over each full test partition on the local machine; this is not API p95 latency. No further size reduction is claimed: selecting Random Forest for +1h increases that artifact compared with the previous Gradient Boosting champion.

The model is a single-corridor historical benchmark, repeatedly inspected during development. A new temporal/spatial holdout is required for stronger generalization evidence. It does not estimate real-time traffic, vehicle trajectories, speed-based congestion, travel time or collision probability. Simulated vehicles in the UI illustrate volume. Source-local clock ambiguity, missing-data exclusion, synthetic weather interventions and unavailable production/provider verification remain explicit limitations.
