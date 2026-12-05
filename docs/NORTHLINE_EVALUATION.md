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
| 30 min | random_forest | 40.10 | 59.23 | 0.958 | 9.31% | 15476 | 89.21% |
| 60 min | random_forest | 40.48 | 59.38 | 0.958 | 9.44% | 15460 | 89.17% |
| 90 min | gradient_boosting | 42.49 | 60.95 | 0.955 | 10.12% | 15420 | 89.17% |
| 120 min | gradient_boosting | 42.68 | 61.41 | 0.955 | 10.15% | 15395 | 88.73% |

## Random-initialized sequence benchmarks & convergence

Current runs evaluate residual-skip `lstm`, `gru`, `bilstm`, `multitask_lstm`, and causal dilated `tcn` (`MinMax` bounded + `StandardScaler` unbounded inputs, Adam + weight decay, plateau LR, gradient clipping, early stopping) tuned across sequence lengths `(12, 24)` and layer depths `(1, 2)` on validation.
BiLSTM reads both directions **within the past input window only**.

| Horizon | Model | Len | Hidden/L | Best Ep | Val RMSE | Test RMSE | Test MAE | Gap | Beats classical? |
|---|---|---:|---|---:|---:|---:|---:|---:|---|
| 30 | lstm | 12 | 48/1 | 10 | 62.90 | 65.53 | 46.75 | 0.0000 | No |
| 30 | gru | 24 | 48/2 | 10 | 63.94 | 65.50 | 46.84 | 0.0000 | No |
| 30 | bilstm | 24 | 48/2 | 10 | 59.26 | 61.29 | 43.52 | 0.0000 | No |
| 30 | multitask_lstm | 12 | 48/1 | 10 | 62.11 | 64.24 | 45.58 | 0.0000 | No |
| 30 | tcn | 24 | 48/2 | 10 | 59.57 | 62.34 | 44.01 | 0.0000 | No |
| 60 | lstm | 24 | 48/2 | 9 | 63.67 | 66.71 | 47.64 | 0.0013 | No |
| 60 | gru | 24 | 48/2 | 10 | 63.98 | 66.74 | 47.94 | 0.0000 | No |
| 60 | bilstm | 24 | 48/2 | 10 | 59.38 | 61.69 | 43.60 | 0.0000 | No |
| 60 | multitask_lstm | 12 | 48/1 | 10 | 63.61 | 65.43 | 47.31 | 0.0000 | No |
| 60 | tcn | 24 | 48/2 | 10 | 60.69 | 62.67 | 44.46 | 0.0000 | No |
| 90 | lstm | 24 | 48/2 | 9 | 66.62 | 70.24 | 49.82 | 0.0021 | No |
| 90 | gru | 24 | 48/2 | 10 | 65.85 | 69.24 | 49.47 | 0.0000 | No |
| 90 | bilstm | 12 | 48/1 | 9 | 64.64 | 66.20 | 46.94 | 0.0005 | No |
| 90 | multitask_lstm | 12 | 48/1 | 7 | 69.34 | 70.40 | 51.90 | 0.0179 | No |
| 90 | tcn | 24 | 48/2 | 10 | 63.50 | 65.87 | 47.88 | 0.0000 | No |
| 120 | lstm | 12 | 48/1 | 10 | 64.80 | 66.44 | 49.12 | 0.0000 | No |
| 120 | gru | 12 | 48/1 | 7 | 67.25 | 70.55 | 50.31 | 0.0021 | No |
| 120 | bilstm | 12 | 48/1 | 10 | 67.07 | 69.78 | 51.29 | 0.0000 | No |
| 120 | multitask_lstm | 12 | 48/1 | 10 | 63.57 | 65.04 | 46.93 | 0.0000 | No |
| 120 | tcn | 12 | 48/1 | 6 | 63.06 | 66.02 | 46.82 | 0.0021 | No |
- `h30` multi-task congestion head test macro-F1: `0.730`.
- `h60` multi-task congestion head test macro-F1: `0.738`.
- `h90` multi-task congestion head test macro-F1: `0.739`.
- `h120` multi-task congestion head test macro-F1: `0.748`.

## Other targets

| Horizon | Target | Champion | Test result |
|---|---|---|---|
| 30 | avg_speed | gradient_boosting | MAE 2.744; RMSE 3.576; R² 0.907 |
| 30 | travel_time | random_forest | MAE 0.444; RMSE 1.089; R² 0.838 |
| 30 | congestion_level | gradient_boosting_balanced | macro-F1 0.766 |
| 30 | accident_risk | gradient_boosting | ROC-AUC 0.590; PR-AUC 0.018; Brier 0.01066; P/R 0.020/0.088 |
| 60 | avg_speed | xgboost | MAE 2.765; RMSE 3.598; R² 0.906 |
| 60 | travel_time | random_forest | MAE 0.445; RMSE 1.094; R² 0.836 |
| 60 | congestion_level | gradient_boosting | macro-F1 0.757 |
| 60 | accident_risk | xgboost | ROC-AUC 0.600; PR-AUC 0.019; Brier 0.01061; P/R 0.019/0.306 |
| 90 | avg_speed | xgboost | MAE 2.779; RMSE 3.613; R² 0.905 |
| 90 | travel_time | random_forest | MAE 0.445; RMSE 1.080; R² 0.841 |
| 90 | congestion_level | random_forest_balanced | macro-F1 0.755 |
| 90 | accident_risk | random_forest | ROC-AUC 0.551; PR-AUC 0.014; Brier 0.01047; P/R 0.019/0.237 |
| 120 | avg_speed | gradient_boosting | MAE 2.745; RMSE 3.571; R² 0.907 |
| 120 | travel_time | random_forest | MAE 0.447; RMSE 1.081; R² 0.841 |
| 120 | congestion_level | gradient_boosting_balanced | macro-F1 0.765 |
| 120 | accident_risk | random_forest | ROC-AUC 0.572; PR-AUC 0.017; Brier 0.01059; P/R 0.039/0.056 |

## Error analysis snapshot (h=30 volume & congestion)

- Residual mean bias: `0.98`, residual std: `59.23`, p95 abs error: `127.19` veh/30min.
- Peak-hour MAE (`07–09, 17–19`): `68.62` vs off-peak MAE: `30.54`.
- Weekday MAE: `44.37` vs weekend MAE: `31.44`.
- Volume MAE by target weather: clear: 39.57, cloudy: 39.28, fog: 53.15, rain: 49.84.
- Congestion (`gradient_boosting_balanced`) confusion matrix [Free, Mod, Heavy, Severe]: `[[9246, 655, 0, 0], [222, 3495, 383, 20], [0, 249, 918, 422], [0, 1, 220, 765]]`.

All-horizon residuals, subgroup errors, calibration tables, confusion matrices and risk operating
points are in [NORTHLINE_ERROR_ANALYSIS.md](NORTHLINE_ERROR_ANALYSIS.md).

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
- Serving surfaces: Streamlit (`dashboard/northline.py`, 12 views verified via `AppTest`) handles upload/validation, local retraining (`ml/northline/jobs.py`), prediction confidence, global importance, and CSV range exports; React (`frontend/src/components/Northline.tsx`) handles 25-segment replay, congestion heatmap, road comparison, model/sequence scoreboard, interval calibration, descriptive weather analysis, formula-safe range exports, TreeSHAP explanations, weather scenarios, and monitoring; UCI V2 features remain unchanged.
- Honest PRD acceptance summary: volume MAPE (`9.31%–10.15%` vs `<= 12%`), congestion macro-F1 (`0.755–0.766` vs `>= 0.80`), accident-risk ROC-AUC (`0.551–0.600` vs `>= 0.75`), and sequence RMSE (`61.29–70.55` vs classical `59.23–61.41`). Cross-account saved Northline scenarios remain outside React.

## Reproduction

```bash
python scripts/reproduce_northline.py --source /path/to/supplied-folder --epochs 10
streamlit run dashboard/northline.py
```
