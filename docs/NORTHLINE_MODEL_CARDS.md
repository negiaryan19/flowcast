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
| 30 | Volume | HistGradientBoosting | MAE 40.98, RMSE 59.94, R² 0.957, MAPE 9.56%, n=15,476 |
| 60 | Volume | HistGradientBoosting | MAE 42.81, RMSE 62.04, R² 0.954, MAPE 10.19%, n=15,460 |
| 90 | Volume | HistGradientBoosting | MAE 42.26, RMSE 61.20, R² 0.955, MAPE 10.01%, n=15,420 |
| 120 | Volume | HistGradientBoosting | MAE 44.07, RMSE 63.77, R² 0.951, MAPE 10.52%, n=15,395 |
| 30 | Speed | HistGradientBoosting | MAE 2.725 km/h, RMSE 3.546, R² 0.908 |
| 60 | Speed | HistGradientBoosting | MAE 2.756 km/h, RMSE 3.587, R² 0.906 |
| 90 | Speed | HistGradientBoosting | MAE 2.779 km/h, RMSE 3.603, R² 0.906 |
| 120 | Speed | HistGradientBoosting | MAE 2.790 km/h, RMSE 3.622, R² 0.905 |
| 30 | Travel time | XGBoost | MAE 0.454 min, RMSE 1.096, R² 0.835 |
| 60 | Travel time | Random Forest | MAE 0.458 min, RMSE 1.116, R² 0.829 |
| 90 | Travel time | HistGradientBoosting | MAE 0.464 min, RMSE 1.089, R² 0.838 |
| 120 | Travel time | Random Forest | MAE 0.467 min, RMSE 1.117, R² 0.830 |
| 30 | Congestion | Ordinal HistGradientBoosting | Macro-F1 0.769 (`0.772` raw), n=16,596 |
| 60 | Congestion | Ordinal HistGradientBoosting | Macro-F1 0.768, n=16,572 |
| 90 | Congestion | Ordinal HistGradientBoosting | Macro-F1 0.769, n=16,542 |
| 120 | Congestion | Ordinal HistGradientBoosting | Macro-F1 0.759 (`0.765` raw), n=16,527 |
| 30 | Accident risk | Balanced Bagging GBDT | ROC-AUC 0.591, PR-AUC 0.023, Brier 0.01066 |
| 60 | Accident risk | XGBoost | ROC-AUC 0.597, PR-AUC 0.022, Brier 0.01062 |
| 90 | Accident risk | Balanced Logistic Regression | ROC-AUC 0.543, PR-AUC 0.015, Brier 0.01047 |
| 120 | Accident risk | XGBoost | ROC-AUC 0.558, PR-AUC 0.015, Brier 0.01059 |

Volume meets the PRD MAPE goal. Congestion (`0.759–0.769` test vs `>= 0.80` target) and accident risk (`0.543–0.597` test vs `>= 0.75` target) remain **open unmet required targets**. A bounded validation-only screening (`scripts/evaluate_northline_candidates.py`) confirmed `balanced_extra_trees` and `regularized_balanced_boosting` did not exceed validation incumbents (`0.751–0.758` macro-F1; `0.565–0.584` risk ROC-AUC). Accident windows are ~0.84%–1.08% of known windows, so PR-AUC (`0.015–0.023`), Brier score, and prevalence must be read alongside ROC-AUC. Because the historical test split has been inspected during development, future model promotion requires an untouched temporal holdout. Travel time is a supplied derived label rather than independent GPS ground truth.

## Sequence benchmark cards

Each model starts from random weights. Candidate window lengths 12/24 and layer depths 1/2 are
selected on validation. Training uses AdamW, deterministic shuffled training batches, weight decay, dropout, gradient clipping, plateau
learning-rate reduction, early stopping and best-weight restoration. BiLSTM reads both directions
only inside the already observed input window; the TCN is left-padded and causal.

| Horizon | Best sequence (val / test RMSE) | Sequence RMSE | Classical RMSE | All 5 architectures beat classical? |
|---:|---|---:|---:|---|
| 30 | BiLSTM (54.96 val) | 56.83 | 59.94 | Yes (5/5) |
| 60 | BiLSTM (55.30 val) / GRU (57.68 test) | 57.90 (57.68) | 62.04 | Yes (5/5) |
| 90 | BiLSTM (55.81 val) | 57.84 | 61.20 | Yes (5/5) |
| 120 | BiLSTM (55.78 val) | 57.94 | 63.77 | Yes (5/5) |

All **20/20** deep sequence runs across `LSTM`, `GRU`, `BiLSTM`, `MultiTaskLSTM`, and `TCN` satisfy the fair-cohort benchmark and outperform every validation-selected classical champion across all four horizons (`56.83–59.05` test RMSE vs `59.94–63.77`). Serving continues to use the fast classical champions by default (`0.35–1.41s` inference).

## Intended use and limitations

FlowCast is historical decision-support research. It is not a live control or safety system.
Predictions apply only to the trained Northline segments and source-local timestamps. The supplied
timezone, real-world provenance, corridor ordering and independent segment lengths are unverified.
Do not aggregate segment travel times into an end-to-end route ETA without validated topology.
Weather scenarios are model estimates under changed inputs and are not causal effects.

Detailed intervals, subgroup errors, confusion matrices and risk operating points are in
[NORTHLINE_ERROR_ANALYSIS.md](NORTHLINE_ERROR_ANALYSIS.md). Full candidate scores and per-segment
metrics remain in the local `artifacts/northline/h*/evaluation.json` files.
