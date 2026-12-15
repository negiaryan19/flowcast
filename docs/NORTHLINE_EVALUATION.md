# Northline measured evaluation and model card

This report concerns the supplied assignment dataset, not live I-94 traffic.
Original datasets are unchanged and excluded from Git. Generated models and row-level
prediction exports also remain local. Source redistribution permission is unverified.

## Data quality

- Source traffic rows: 178,468.
- Segments: 25; complete grid: 181,200 rows.
- Duplicate records removed: 1,767.
- Missing windows retained explicitly: 4,499.
- Missing congestion labels derived: 25,943.
- Invalid fields masked: `{'traffic_volume': 239, 'avg_speed': 236, 'occupancy': 229, 'travel_time': 0, 'accident_count': 0, 'road_capacity': 0}`.
- Weather/calendar key coverage: 100.0% / 100.0%. Missing field values are not invented.

## Volume forecast acceptance

Counts are vehicles per **30-minute window**, not hourly volumes. Test cohorts are
identical across classical candidates and recurrent models for each horizon.

| Horizon | Classical champion | MAE | RMSE | R² | MAPE nonzero | n | 90% coverage |
|---|---|---:|---:|---:|---:|---:|---:|
| 30 min | gradient_boosting | 40.98 | 59.94 | 0.957 | 9.56% | 15476 | 88.74% |
| 60 min | gradient_boosting | 42.81 | 62.04 | 0.954 | 10.19% | 15460 | 89.48% |
| 90 min | gradient_boosting | 42.26 | 61.20 | 0.955 | 10.01% | 15420 | 88.99% |
| 120 min | gradient_boosting | 44.07 | 63.77 | 0.951 | 10.52% | 15395 | 89.29% |

## Random-initialized sequence benchmarks & convergence

Current runs evaluate residual-skip `lstm`, `gru`, `bilstm`, `multitask_lstm`, and causal dilated `tcn` (`MinMax` bounded + `StandardScaler` unbounded inputs, Adam + weight decay, plateau LR, gradient clipping, early stopping) tuned across sequence lengths `(12, 24)` and layer depths `(1, 2)` on validation.
BiLSTM reads both directions **within the past input window only**.

| Horizon | Model | Len | Hidden/L | Best Ep | Val RMSE | Test RMSE | Test MAE | Gap | Beats classical? |
|---|---|---:|---|---:|---:|---:|---:|---:|---|
| 30 | lstm | 12 | 48/1 | 9 | 55.60 | 57.67 | 39.32 | 0.0003 | Yes |
| 30 | gru | 24 | 64/2 | 9 | 55.05 | 57.75 | 39.77 | 0.0019 | Yes |
| 30 | bilstm | 24 | 64/2 | 10 | 54.96 | 56.83 | 38.92 | 0.0000 | Yes |
| 30 | multitask_lstm | 24 | 64/2 | 9 | 55.29 | 57.55 | 39.52 | 0.0008 | Yes |
| 30 | tcn | 24 | 64/2 | 10 | 55.09 | 57.11 | 39.26 | 0.0000 | Yes |
| 60 | lstm | 24 | 64/2 | 8 | 55.53 | 57.86 | 39.67 | 0.0008 | Yes |
| 60 | gru | 12 | 48/1 | 8 | 55.44 | 57.68 | 39.73 | 0.0003 | Yes |
| 60 | bilstm | 24 | 64/2 | 8 | 55.30 | 57.90 | 39.54 | 0.0017 | Yes |
| 60 | multitask_lstm | 24 | 64/2 | 9 | 55.78 | 57.94 | 39.89 | 0.0000 | Yes |
| 60 | tcn | 24 | 64/2 | 10 | 56.32 | 58.92 | 40.39 | 0.0000 | Yes |
| 90 | lstm | 12 | 48/1 | 9 | 55.85 | 58.17 | 40.06 | 0.0006 | Yes |
| 90 | gru | 24 | 64/2 | 8 | 56.30 | 58.58 | 40.58 | 0.0009 | Yes |
| 90 | bilstm | 12 | 48/1 | 10 | 55.81 | 57.84 | 39.94 | 0.0000 | Yes |
| 90 | multitask_lstm | 24 | 64/2 | 10 | 56.29 | 58.21 | 40.27 | 0.0000 | Yes |
| 90 | tcn | 24 | 64/2 | 10 | 56.12 | 57.99 | 39.90 | 0.0000 | Yes |
| 120 | lstm | 12 | 48/1 | 10 | 56.78 | 58.87 | 40.48 | 0.0000 | Yes |
| 120 | gru | 24 | 64/2 | 8 | 56.03 | 59.05 | 40.54 | 0.0007 | Yes |
| 120 | bilstm | 24 | 64/2 | 9 | 55.78 | 57.94 | 39.75 | 0.0010 | Yes |
| 120 | multitask_lstm | 24 | 64/2 | 9 | 56.53 | 58.94 | 40.57 | 0.0003 | Yes |
| 120 | tcn | 24 | 64/2 | 9 | 56.56 | 58.95 | 40.67 | 0.0006 | Yes |
- `h30` multi-task congestion head test macro-F1: `0.761`.
- `h60` multi-task congestion head test macro-F1: `0.767`.
- `h90` multi-task congestion head test macro-F1: `0.760`.
- `h120` multi-task congestion head test macro-F1: `0.765`.

## Other targets

| Horizon | Target | Champion | Test result |
|---|---|---|---|
| 30 | avg_speed | gradient_boosting | MAE 2.725; RMSE 3.546; R² 0.908 |
| 30 | travel_time | xgboost | MAE 0.454; RMSE 1.096; R² 0.835 |
| 30 | congestion_level | ordinal_gradient_boosting | macro-F1 0.769 |
| 30 | accident_risk | balanced_bagging | ROC-AUC 0.591; PR-AUC 0.023; Brier 0.01066; P/R 0.026/0.061 |
| 60 | avg_speed | gradient_boosting | MAE 2.756; RMSE 3.587; R² 0.906 |
| 60 | travel_time | random_forest | MAE 0.458; RMSE 1.116; R² 0.829 |
| 60 | congestion_level | ordinal_gradient_boosting | macro-F1 0.768 |
| 60 | accident_risk | xgboost | ROC-AUC 0.597; PR-AUC 0.022; Brier 0.01062; P/R 0.018/0.161 |
| 90 | avg_speed | gradient_boosting | MAE 2.779; RMSE 3.603; R² 0.906 |
| 90 | travel_time | gradient_boosting | MAE 0.464; RMSE 1.089; R² 0.838 |
| 90 | congestion_level | ordinal_gradient_boosting | macro-F1 0.769 |
| 90 | accident_risk | logistic_balanced | ROC-AUC 0.543; PR-AUC 0.015; Brier 0.01047; P/R 0.020/0.147 |
| 120 | avg_speed | gradient_boosting | MAE 2.790; RMSE 3.622; R² 0.905 |
| 120 | travel_time | random_forest | MAE 0.467; RMSE 1.117; R² 0.830 |
| 120 | congestion_level | ordinal_gradient_boosting | macro-F1 0.759 |
| 120 | accident_risk | xgboost | ROC-AUC 0.558; PR-AUC 0.015; Brier 0.01059; P/R 0.021/0.073 |

## Error analysis (h=30 volume & congestion)

- Residual mean bias: `-4.03`, residual std: `59.81`, p95 abs error: `130.70` veh/30min.
- Peak-hour MAE (`07–09, 17–19`): `69.86` vs off-peak MAE: `31.30`.
- Weekday MAE: `45.32` vs weekend MAE: `32.18`.
- Volume MAE by target weather: clear: 40.17, cloudy: 40.80, fog: 61.63, rain: 50.78.
- Congestion (`ordinal_gradient_boosting`) confusion matrix [Free, Mod, Heavy, Severe]: `[[9387, 514, 0, 0], [329, 3500, 276, 15], [0, 316, 939, 334], [0, 2, 291, 693]]`.

## Model card and limitations

- Global chronological split: 70% train, 10% validation, 10% calibration, 10% test.
- Training and validation labels must be available strictly before the next partition.
- Sensor availability is window end (+30 minutes); weather waits until hour end.
- Scaling/imputation fit training rows only; missing ground-truth targets are excluded.
- Candidate hyperparameters are selected inside training via 2-fold purged expanding CV (`ml/northline/tuning.py`); partition selection uses validation RMSE (regression), validation macro-F1 (congestion), and validation ROC-AUC (accident risk).
- Sequence candidates (LSTM, GRU, BiLSTM, Multi-Task LSTM, and causal TCN) are benchmarked on the exact classical test cohorts (`ml/northline/sequence.py`), with per-model convergence summaries stored in `dl_model_cards.json`.
- Independent calibration generates 80/90/95% regression prediction intervals; coverage
  and mean width for every target are in each local evaluation.json.
- Travel time is supplied derived data, not independent GPS travel-time ground truth.
- No validated corridor route order/length is supplied; segment sums are not presented
  as a real end-to-end route ETA.
- Source timezone and real-world data provenance are unverified.
- Model outputs may extrapolate outside physical ranges; raw regression predictions and
  intervals are reported without silently clipping evaluation results.
- Source hashes, package versions and artifact checksums are in local manifest.json.
- Serving surfaces: Streamlit (`dashboard/northline.py`, 12 views verified via `AppTest`) handles upload/validation, local retraining (`ml/northline/jobs.py`), prediction confidence, global importance, and CSV range exports; React (`frontend/src/components/Northline.tsx`) handles 25-segment replay, TreeSHAP explanations, weather scenarios, and monitoring; UCI V2 features remain unchanged.
- Honest PRD acceptance summary & validation study: volume MAPE (`9.56%–10.52%` vs `<= 12%`, met) and sequence RMSE (`56.83–59.05` vs classical `59.94–63.77`, `20/20` wins, met). Required thresholds remaining **unmet**: congestion macro-F1 (`0.759–0.769` test, `0.750–0.758` val vs `>= 0.80`) and accident-risk ROC-AUC (`0.543–0.597` test, `0.565–0.584` val, `0.015–0.023` PR-AUC under `~0.84%–1.08%` prevalence vs `>= 0.75`). Bounded validation screening (`scripts/evaluate_northline_candidates.py` in `artifacts/submission/northline-validation-study.json`) tested `balanced_extra_trees` (`0.731–0.737` val F1; `0.531–0.553` val ROC-AUC) and `regularized_balanced_boosting` (`0.740–0.744` val F1; `0.516–0.563` val ROC-AUC) without touching test; incumbents remained highest across all 4 horizons, and historical test reuse is disclosed. Saved Northline scenarios remain outside React, and sequence forecast mode explicitly disables classical-only SHAP, scenarios, and monitoring (`analysis_context`).

## Reproduction

```bash
python -m ml.northline.data --source /path/to/supplied-folder
python -m ml.northline.train
python -m ml.northline.sequence
python -m ml.northline.report
streamlit run dashboard/northline.py
```
