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
| 30 min | xgboost | 42.41 | 62.12 | 0.954 | 9.92% | 15476 | 88.52% |
| 60 min | gradient_boosting | 42.76 | 62.96 | 0.952 | 10.04% | 15460 | 88.94% |
| 90 min | xgboost | 43.67 | 63.24 | 0.952 | 10.31% | 15420 | 88.80% |
| 120 min | gradient_boosting | 44.75 | 65.08 | 0.949 | 10.65% | 15395 | 88.80% |

## Random-initialized sequence benchmarks & convergence

Current runs evaluate residual-skip `lstm`, `gru`, `bilstm`, `multitask_lstm`, and causal dilated `tcn` (`MinMax` bounded + `StandardScaler` unbounded inputs, Adam + weight decay, plateau LR, gradient clipping, early stopping) tuned across sequence lengths `(12, 24)` and layer depths `(1, 2)` on validation.
BiLSTM reads both directions **within the past input window only**.

| Horizon | Model | Len | Hidden/L | Best Ep | Val RMSE | Test RMSE | Test MAE | Gap | Beats classical? |
|---|---|---:|---|---:|---:|---:|---:|---:|---|
| 30 | lstm | 24 | 48/2 | 10 | 59.45 | 62.02 | 43.59 | 0.0000 | Yes |
| 30 | gru | 24 | 48/2 | 7 | 60.00 | 62.51 | 43.78 | 0.0007 | No |
| 30 | bilstm | 24 | 48/2 | 3 | 62.52 | 64.91 | 45.93 | 0.0046 | No |
| 30 | multitask_lstm | 24 | 48/2 | 10 | 61.75 | 64.12 | 45.09 | 0.0000 | No |
| 30 | tcn | 12 | 48/1 | 10 | 59.84 | 62.46 | 44.57 | 0.0000 | No |
| 60 | lstm | 24 | 48/2 | 10 | 61.60 | 64.01 | 45.06 | 0.0000 | No |
| 60 | gru | 24 | 48/2 | 10 | 60.70 | 63.19 | 44.04 | 0.0000 | No |
| 60 | bilstm | 24 | 48/2 | 3 | 64.67 | 67.46 | 47.56 | 0.0027 | No |
| 60 | multitask_lstm | 24 | 48/2 | 6 | 62.25 | 64.51 | 45.78 | 0.0035 | No |
| 60 | tcn | 24 | 48/2 | 10 | 59.78 | 62.68 | 43.66 | 0.0000 | Yes |
| 90 | lstm | 24 | 48/2 | 10 | 63.38 | 66.01 | 46.09 | 0.0000 | No |
| 90 | gru | 24 | 48/2 | 6 | 64.50 | 66.92 | 47.40 | 0.0102 | No |
| 90 | bilstm | 12 | 48/1 | 8 | 63.77 | 65.23 | 46.34 | 0.0032 | No |
| 90 | multitask_lstm | 12 | 48/1 | 7 | 64.57 | 66.84 | 47.62 | 0.0025 | No |
| 90 | tcn | 24 | 48/2 | 9 | 62.07 | 64.49 | 46.18 | 0.0000 | No |
| 120 | lstm | 12 | 48/1 | 10 | 64.97 | 67.55 | 47.31 | 0.0000 | No |
| 120 | gru | 24 | 48/2 | 6 | 64.74 | 67.35 | 47.39 | 0.0070 | No |
| 120 | bilstm | 12 | 48/1 | 9 | 64.34 | 66.71 | 47.15 | 0.0007 | No |
| 120 | multitask_lstm | 24 | 48/2 | 7 | 62.54 | 66.08 | 46.55 | 0.0056 | No |
| 120 | tcn | 12 | 48/1 | 10 | 62.28 | 65.38 | 46.10 | 0.0000 | No |
- `h30` multi-task congestion head test macro-F1: `0.736`.
- `h60` multi-task congestion head test macro-F1: `0.742`.
- `h90` multi-task congestion head test macro-F1: `0.749`.
- `h120` multi-task congestion head test macro-F1: `0.733`.

## Other targets

| Horizon | Target | Champion | Test result |
|---|---|---|---|
| 30 | avg_speed | random_forest | MAE 2.730; RMSE 3.550; R² 0.908 |
| 30 | travel_time | random_forest | MAE 0.453; RMSE 1.108; R² 0.832 |
| 30 | congestion_level | gradient_boosting | macro-F1 0.764 |
| 30 | accident_risk | gradient_boosting_balanced | ROC-AUC 0.583; PR-AUC 0.016; Brier 0.01066; P/R 0.022/0.099 |
| 60 | avg_speed | random_forest | MAE 2.763; RMSE 3.593; R² 0.906 |
| 60 | travel_time | random_forest | MAE 0.453; RMSE 1.104; R² 0.833 |
| 60 | congestion_level | gradient_boosting | macro-F1 0.755 |
| 60 | accident_risk | xgboost | ROC-AUC 0.591; PR-AUC 0.018; Brier 0.01062; P/R 0.019/0.267 |
| 90 | avg_speed | xgboost | MAE 2.866; RMSE 3.713; R² 0.900 |
| 90 | travel_time | random_forest | MAE 0.455; RMSE 1.090; R² 0.838 |
| 90 | congestion_level | gradient_boosting | macro-F1 0.765 |
| 90 | accident_risk | logistic | ROC-AUC 0.551; PR-AUC 0.017; Brier 0.01047; P/R 0.019/0.079 |
| 120 | avg_speed | xgboost | MAE 2.870; RMSE 3.721; R² 0.899 |
| 120 | travel_time | random_forest | MAE 0.462; RMSE 1.105; R² 0.834 |
| 120 | congestion_level | gradient_boosting | macro-F1 0.762 |
| 120 | accident_risk | xgboost | ROC-AUC 0.572; PR-AUC 0.017; Brier 0.01059; P/R 0.018/0.050 |

## Error analysis (h=30 volume & congestion)

- Residual mean bias: `-4.82`, residual std: `61.94`, p95 abs error: `133.38` veh/30min.
- Peak-hour MAE (`07–09, 17–19`): `71.65` vs off-peak MAE: `32.60`.
- Weekday MAE: `46.82` vs weekend MAE: `33.47`.
- Volume MAE by target weather: clear: 41.44, cloudy: 42.53, fog: 61.03, rain: 53.54.
- Congestion (`gradient_boosting`) confusion matrix [Free, Mod, Heavy, Severe]: `[[9518, 383, 0, 0], [475, 3343, 285, 17], [0, 327, 911, 351], [0, 4, 274, 708]]`.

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
- Honest PRD acceptance summary: volume MAPE (`9.92%–10.65%` vs `<= 12%`), congestion macro-F1 (`0.755–0.765` vs `>= 0.80`), accident-risk ROC-AUC (`0.551–0.591` vs `>= 0.75`), and sequence RMSE (`62.02–67.55` vs classical `62.12–65.08`). Cross-account saved Northline scenarios remain outside React.

## Reproduction

```bash
python scripts/reproduce_northline.py --source /path/to/supplied-folder --epochs 10
streamlit run dashboard/northline.py
```
