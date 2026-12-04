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
| 30 min | random_forest | 40.93 | 60.11 | 0.957 | 9.47% | 15476 | 89.00% |
| 60 min | gradient_boosting | 42.89 | 61.77 | 0.954 | 10.19% | 15460 | 88.91% |
| 90 min | gradient_boosting | 42.65 | 61.10 | 0.955 | 10.21% | 15420 | 89.22% |
| 120 min | gradient_boosting | 42.97 | 61.62 | 0.954 | 10.27% | 15395 | 88.52% |

## Random-initialized recurrent benchmarks

Current runs evaluate one-layer LSTM, GRU, and BiLSTM (12 past windows,
Adam + weight decay, dropout 0.15, gradient clipping, plateau LR reduction,
eight-epoch maximum, early stopping with best-weight restoration) across
two validation-selected trial configs (`(24, 0.003)` vs `(16, 0.001)`).
BiLSTM reads both directions **within the past input window only**.

| Horizon | Model | Hidden | Val RMSE | Test RMSE | Test MAE | Test n | Beats classical? |
|---|---|---:|---:|---:|---:|---:|---|
| 30 | lstm | 24 | 61.77 | 65.54 | 44.48 | 15476 | No |
| 30 | gru | 24 | 66.68 | 71.33 | 49.36 | 15476 | No |
| 30 | bilstm | 16 | 61.15 | 63.67 | 44.40 | 15476 | No |
| 60 | lstm | 24 | 61.84 | 63.48 | 43.65 | 15460 | No |
| 60 | gru | 24 | 66.46 | 71.50 | 49.83 | 15460 | No |
| 60 | bilstm | 16 | 62.06 | 65.23 | 45.34 | 15460 | No |
| 90 | lstm | 24 | 64.18 | 66.79 | 45.87 | 15420 | No |
| 90 | gru | 24 | 66.56 | 71.83 | 49.14 | 15420 | No |
| 90 | bilstm | 24 | 62.74 | 66.80 | 46.37 | 15420 | No |
| 120 | lstm | 16 | 64.85 | 69.60 | 47.61 | 15395 | No |
| 120 | gru | 24 | 67.91 | 74.13 | 51.25 | 15395 | No |
| 120 | bilstm | 24 | 62.24 | 66.02 | 45.67 | 15395 | No |

## Other targets

| Horizon | Target | Champion | Test result |
|---|---|---|---|
| 30 | avg_speed | xgboost | MAE 2.792; RMSE 3.633; R² 0.904 |
| 30 | travel_time | random_forest | MAE 0.441; RMSE 1.089; R² 0.838 |
| 30 | congestion_level | gradient_boosting | macro-F1 0.765 |
| 30 | accident_risk | decision_tree | ROC-AUC 0.570; PR-AUC 0.014; Brier 0.01088 |
| 60 | avg_speed | gradient_boosting | MAE 2.738; RMSE 3.563; R² 0.907 |
| 60 | travel_time | gradient_boosting | MAE 0.455; RMSE 1.072; R² 0.842 |
| 60 | congestion_level | gradient_boosting | macro-F1 0.765 |
| 60 | accident_risk | gradient_boosting | ROC-AUC 0.583; PR-AUC 0.019; Brier 0.01064 |
| 90 | avg_speed | gradient_boosting | MAE 2.735; RMSE 3.549; R² 0.908 |
| 90 | travel_time | gradient_boosting | MAE 0.477; RMSE 1.087; R² 0.838 |
| 90 | congestion_level | gradient_boosting | macro-F1 0.769 |
| 90 | accident_risk | decision_tree | ROC-AUC 0.553; PR-AUC 0.014; Brier 0.01054 |
| 120 | avg_speed | gradient_boosting | MAE 2.739; RMSE 3.556; R² 0.908 |
| 120 | travel_time | gradient_boosting | MAE 0.477; RMSE 1.088; R² 0.838 |
| 120 | congestion_level | gradient_boosting | macro-F1 0.767 |
| 120 | accident_risk | decision_tree | ROC-AUC 0.548; PR-AUC 0.015; Brier 0.01066 |

## Error analysis (h=30 volume & congestion)

- Residual mean bias: `0.42`, residual std: `60.11`, p95 abs error: `129.80` veh/30min.
- Peak-hour MAE (`07–09, 17–19`): `69.76` vs off-peak MAE: `31.27`.
- Weekday MAE: `44.95` vs weekend MAE: `32.79`.
- Volume MAE by target weather: clear: 40.34, cloudy: 40.41, fog: 54.67, rain: 50.02.
- Congestion (`gradient_boosting`) confusion matrix [Free, Mod, Heavy, Severe]: `[[9435, 466, 0, 0], [382, 3447, 281, 10], [0, 341, 1001, 247], [0, 2, 368, 616]]`.

## Model card and limitations

- Global chronological split: 70% train, 10% validation, 10% calibration, 10% test.
- Training and validation labels must be available strictly before the next partition.
- Sensor availability is window end (+30 minutes); weather waits until hour end.
- Scaling/imputation fit training rows only; missing ground-truth targets are excluded.
- Candidate hyperparameters are selected inside training via 2-fold purged expanding CV (`ml/northline/tuning.py`); partition selection uses validation RMSE (regression), validation macro-F1 (congestion), and validation ROC-AUC (accident risk).
- Recurrent sequence candidates are benchmarked with validation trial selection on the exact classical test cohorts (`ml/northline/sequence.py`), and remain separate from the tabular served champions unless a sequence model beats classical test RMSE.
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
- Honest PRD acceptance gaps: volume MAPE (`9.47%–10.27%`) meets `<= 12%`; congestion macro-F1 (`0.765–0.769` vs `>= 0.80`), accident-risk ROC-AUC (`0.548–0.583` vs `>= 0.75`), and recurrent sequence RMSE (`63.48–74.13` vs classical `60.11–61.77`) remain below their PRD target thresholds. Cross-account saved Northline scenarios remain outside React.

## Reproduction

```bash
python -m ml.northline.data --source /path/to/supplied-folder
python -m ml.northline.train
python -m ml.northline.sequence
python -m ml.northline.report
streamlit run dashboard/northline.py
```
