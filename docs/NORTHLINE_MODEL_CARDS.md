# Northline Model Cards

These cards describe the locally generated Northline artifacts. They do not describe the
separate UCI I-94 demonstration models. Raw assignment data and generated model binaries stay
outside Git; source hashes and artifact hashes are recorded in the local manifest.

## Shared lineage and evaluation contract

- Dataset: 25 segments, 30-minute windows, 1 January–31 May 2025, 181,200 complete-grid rows.
- Horizons: 30, 60, 90 and 120 minutes from forecast issue time.
- Targets: volume, average speed, travel time, four-class congestion and binary accident risk.
- Split: globally chronological 70% train, 10% validation, 10% calibration, 10% test.
- Leakage guard: earlier partitions drop labels unavailable before the next partition starts.
- Selection: validation RMSE for regression, macro-F1 for congestion and ROC-AUC for risk.
- Calibration: regression residual quantiles and risk Platt calibration use calibration only.
- Missing targets remain unknown. Input imputers, scalers and IQR caps fit training rows only.
- Reproducibility: seed 42 and deterministic PyTorch algorithms; model version
  `northline-1-h{minutes}`.

## Validation-selected classical champions

| Horizon | Target | Champion | Held-out test evidence |
|---:|---|---|---|
| 30 | Volume | XGBoost | MAE 42.41, RMSE 62.12, R² 0.954, MAPE 9.92%, n=15,476 |
| 60 | Volume | HistGradientBoosting | MAE 42.76, RMSE 62.96, R² 0.952, MAPE 10.04%, n=15,460 |
| 90 | Volume | XGBoost | MAE 43.67, RMSE 63.24, R² 0.952, MAPE 10.31%, n=15,420 |
| 120 | Volume | HistGradientBoosting | MAE 44.75, RMSE 65.08, R² 0.949, MAPE 10.65%, n=15,395 |
| 30 | Speed | Random Forest | MAE 2.730 km/h, RMSE 3.550, R² 0.908 |
| 60 | Speed | Random Forest | MAE 2.763 km/h, RMSE 3.593, R² 0.906 |
| 90 | Speed | XGBoost | MAE 2.866 km/h, RMSE 3.713, R² 0.900 |
| 120 | Speed | XGBoost | MAE 2.870 km/h, RMSE 3.721, R² 0.899 |
| 30 | Travel time | Random Forest | MAE 0.453 min, RMSE 1.108, R² 0.832 |
| 60 | Travel time | Random Forest | MAE 0.453 min, RMSE 1.104, R² 0.833 |
| 90 | Travel time | Random Forest | MAE 0.455 min, RMSE 1.090, R² 0.838 |
| 120 | Travel time | Random Forest | MAE 0.462 min, RMSE 1.105, R² 0.834 |
| 30 | Congestion | HistGradientBoosting | Macro-F1 0.764, n=16,596 |
| 60 | Congestion | HistGradientBoosting | Macro-F1 0.755, n=16,572 |
| 90 | Congestion | HistGradientBoosting | Macro-F1 0.765, n=16,542 |
| 120 | Congestion | HistGradientBoosting | Macro-F1 0.762, n=16,527 |
| 30 | Accident risk | Balanced HistGradientBoosting | ROC-AUC 0.583, PR-AUC 0.016, Brier 0.01066 |
| 60 | Accident risk | XGBoost | ROC-AUC 0.591, PR-AUC 0.018, Brier 0.01062 |
| 90 | Accident risk | Logistic Regression | ROC-AUC 0.551, PR-AUC 0.017, Brier 0.01047 |
| 120 | Accident risk | XGBoost | ROC-AUC 0.572, PR-AUC 0.017, Brier 0.01059 |

Volume meets the PRD MAPE goal. Congestion and risk do not meet their PRD thresholds. Accident
windows are about 0.85% of known windows, so PR-AUC, calibration and positive-class recall must
be considered with ROC-AUC. Travel time is a supplied derived label rather than independent GPS
ground truth.

## Sequence benchmark cards

Each model starts from random weights. Candidate window lengths 12/24 and layer depths 1/2 are
selected on validation. Training uses Adam, weight decay, dropout, gradient clipping, plateau
learning-rate reduction, early stopping and best-weight restoration. BiLSTM reads both directions
only inside the already observed input window; the TCN is left-padded and causal.

| Horizon | Best sequence by test RMSE | Sequence RMSE | Classical RMSE | Sequence wins? |
|---:|---|---:|---:|---|
| 30 | LSTM | 62.02 | 62.12 | Yes |
| 60 | TCN | 62.68 | 62.96 | Yes |
| 90 | TCN | 64.49 | 63.24 | No |
| 120 | TCN | 65.38 | 65.08 | No |

The sequence models satisfy the implementation and fair-cohort benchmark requirements and beat the
classical champion at 30 and 60 minutes. They remain behind at 90 and 120 minutes. Serving continues
to use the validation-selected classical champions.

## Intended use and limitations

FlowCast is historical decision-support research. It is not a live control or safety system.
Predictions apply only to the trained Northline segments and source-local timestamps. The supplied
timezone, real-world provenance, corridor ordering and independent segment lengths are unverified.
Do not aggregate segment travel times into an end-to-end route ETA without validated topology.
Weather scenarios are model estimates under changed inputs and are not causal effects.

Detailed intervals, subgroup errors, confusion matrices and risk operating points are in
[NORTHLINE_ERROR_ANALYSIS.md](NORTHLINE_ERROR_ANALYSIS.md). Full candidate scores and per-segment
metrics remain in the local `artifacts/northline/h*/evaluation.json` files.
