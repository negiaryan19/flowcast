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
| 30 | Volume | Random Forest | MAE 40.10, RMSE 59.23, R² 0.958, MAPE 9.31%, n=15,476 |
| 60 | Volume | Random Forest | MAE 40.48, RMSE 59.38, R² 0.958, MAPE 9.44%, n=15,460 |
| 90 | Volume | HistGradientBoosting | MAE 42.49, RMSE 60.95, R² 0.955, MAPE 10.12%, n=15,420 |
| 120 | Volume | HistGradientBoosting | MAE 42.68, RMSE 61.41, R² 0.955, MAPE 10.15%, n=15,395 |
| 30 | Speed | HistGradientBoosting | MAE 2.744 km/h, RMSE 3.576, R² 0.907 |
| 60 | Speed | XGBoost | MAE 2.765 km/h, RMSE 3.598, R² 0.906 |
| 90 | Speed | XGBoost | MAE 2.779 km/h, RMSE 3.613, R² 0.905 |
| 120 | Speed | HistGradientBoosting | MAE 2.745 km/h, RMSE 3.571, R² 0.907 |
| 30 | Travel time | Random Forest | MAE 0.444 min, RMSE 1.089, R² 0.838 |
| 60 | Travel time | Random Forest | MAE 0.445 min, RMSE 1.094, R² 0.836 |
| 90 | Travel time | Random Forest | MAE 0.445 min, RMSE 1.080, R² 0.841 |
| 120 | Travel time | Random Forest | MAE 0.447 min, RMSE 1.081, R² 0.841 |
| 30 | Congestion | Balanced HistGradientBoosting | Macro-F1 0.766, n=16,596 |
| 60 | Congestion | HistGradientBoosting | Macro-F1 0.757, n=16,572 |
| 90 | Congestion | Balanced Random Forest | Macro-F1 0.755, n=16,542 |
| 120 | Congestion | Balanced HistGradientBoosting | Macro-F1 0.765, n=16,527 |
| 30 | Accident risk | HistGradientBoosting | ROC-AUC 0.590, PR-AUC 0.018, Brier 0.01066 |
| 60 | Accident risk | XGBoost | ROC-AUC 0.600, PR-AUC 0.019, Brier 0.01061 |
| 90 | Accident risk | Random Forest | ROC-AUC 0.551, PR-AUC 0.014, Brier 0.01047 |
| 120 | Accident risk | Random Forest | ROC-AUC 0.572, PR-AUC 0.017, Brier 0.01059 |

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
| 30 | BiLSTM | 61.29 | 59.23 | No |
| 60 | BiLSTM | 61.69 | 59.38 | No |
| 90 | TCN | 65.87 | 60.95 | No |
| 120 | Multi-task LSTM | 65.04 | 61.41 | No |

The sequence models satisfy the implementation and fair-cohort benchmark requirements. They do
not satisfy the PRD goal of beating the strongest tabular model. Serving continues to use the
validation-selected classical champions.

## Intended use and limitations

FlowCast is historical decision-support research. It is not a live control or safety system.
Predictions apply only to the trained Northline segments and source-local timestamps. The supplied
timezone, real-world provenance, corridor ordering and independent segment lengths are unverified.
Do not aggregate segment travel times into an end-to-end route ETA without validated topology.
Weather scenarios are model estimates under changed inputs and are not causal effects.

Detailed intervals, subgroup errors, confusion matrices and risk operating points are in
[NORTHLINE_ERROR_ANALYSIS.md](NORTHLINE_ERROR_ANALYSIS.md). Full candidate scores and per-segment
metrics remain in the local `artifacts/northline/h*/evaluation.json` files.
