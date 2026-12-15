# Northline requirements traceability and acceptance evidence

Sources: supplied `FlowCast_PRD.docx` v1.0 and `FlowCast_Data_Dictionary.docx` v1.0.
Original datasets (`traffic_sensor_log.csv`, `weather_observations.csv`, `calendar_events.csv`)
remain unmodified and excluded from Git along with generated local binaries/CSVs.
Existing hourly UCI I-94 workflows (`0.6.0-h{1,3,6,12,24}` CQR release; `0.5.0-h*` live prior bundle) are preserved intact.

## Functional requirements (FR-01 – FR-18)

| ID | PRD Requirement | Priority | Status | Verified Implementation & Measured Evidence |
| --- | --- | --- | --- | --- |
| FR-01 | Ingest sensor, weather, and calendar tables | M | Done | `ml/northline/data.py` (`prepare`) loads 178,468 sensor, 10,872 weather, 151 calendar rows cleanly without mutating originals. |
| FR-02 | Validate schema, types, ranges, log rejections | M | Done | Range checks mask 239 negative/invalid volumes, 236 speeds `>200`, 229 occupancies `>100`, invalid weather values/categories; audited in `rejected.csv` (`data/processed/northline/rejected.csv`). |
| FR-03 | Resolve missing readings, duplicates, outliers | M | Done | 1,767 duplicate `road_id + timestamp` rows deduplicated (most complete kept); 4,499 missing half-hour windows preserved in 181,200-row grid without fabricating ground truth; statistical IQR/Z-score outlier counts reported in `quality.json`. |
| FR-04 | Merge sources into segment × 30-min table | M | Done | Many-to-one joins parse mixed `DD/MM/YYYY` weather dates and normalized categories (`weather_join_coverage = 100.0%`, `calendar_join_coverage = 100.0%`). |
| FR-05 | Generate lag, rolling, calendar, weather features | M | Done | `ml/northline/features.py` builds segment-local lags (`0, 1, 2, 48, 336`), rolling means/stds (`4, 8`), capacity ratios/headroom, causal hour-end weather (`temperature, rainfall, visibility, rain_flag, low_visibility`), and cyclical `24h`/`7d` + `holiday_peak` features. |
| FR-06 | Persist versioned dataset & data-quality report | S | Done | `data/processed/northline/{observations.csv,rejected.csv,quality.json}` (`schema_version=1`, SHA-256 checksums, before/after missingness). |
| FR-07 | Train LR, DT, RF, Gradient Boosting (XGBoost) | M | Done | `ml/northline/train.py` + `ml/northline/tuning.py` benchmark Persistence, Weekly Seasonal, `LinearRegression`, NumPy `LinearGradientDescent`, `DecisionTree`, `RandomForest`, `HistGradientBoosting`, and `XGBoost` with 2-fold purged expanding CV inside `train`. |
| FR-08 | Train congestion & risk classifiers incl. SVM | M | Done | Benchmarks `LogisticRegression`, `DecisionTree`, `RandomForest`, `HistGradientBoosting`, `LinearSVC`, and `XGBoost` on identical cohorts; risk ranks/selects via validation `ROC-AUC`. |
| FR-09 | Implement & train LSTM/GRU from scratch | M | Done | `ml/northline/sequence.py` trains PyTorch `LSTM`, `GRU`, and past-window `BiLSTM` from scratch (`length=12`, dropout `0.15`, Adam, LR plateau, early stopping, validation tuning of `(24, 0.003)` vs `(16, 0.001)`). |
| FR-10 | Volume, congestion, travel-time, accident-risk outputs | M | Done | All 25 segments × 4 horizons (`30, 60, 90, 120` min) predict `traffic_volume`, `avg_speed`, `travel_time`, `congestion_level` (derived when blank via V/C ratio), and `accident_risk` probability. |
| FR-11 | Attach confidence/uncertainty intervals | S | Done | 80/90/95% conformal intervals calibrated on held-out calibration partition (`88.52%–89.22%` empirical 90% coverage on volume); class probabilities reported for classification. |
| FR-12 | Persist trained models & reload without retraining | M | Done | `artifacts/northline/h{30,60,90,120}/*.joblib` + `sequences/*.pt` loaded via `ml/northline/service.py` and verified by `test_real_northline_artifacts`. |
| FR-13 | Present near-term predictions per segment on dashboard | M | Done | FastAPI `/api/v1/northline/*` (`api/northline.py`), React `Northline corridor` view (`frontend/src/components/Northline.tsx`), and Streamlit (`dashboard/northline.py`). |
| FR-14 | Historical trends, congestion heatmap, road comparison | M | Done | Implemented across `dashboard/northline.py` and React with recorded-data labels, replay-day range binding, and stale-response guards. |
| FR-15 | Model metrics, feature importance & forecast plots | M | Done | `dashboard/northline.py` (`Model performance`, `Feature importance` with impurity/TreeSHAP fallback across all 4 horizons, `Forecast visualisation`), `ml/northline/report.py` plots, and React `Explain Northline forecast (SHAP)`. |
| FR-16 | Weather-vs-traffic analysis view | S | Done | Streamlit and React descriptive weather tables plus an interactive counterfactual simulator; both explicitly distinguish association/model estimates from causal effects. |
| FR-17 | Upload new CSVs and trigger prediction run | S | Done | `dashboard/northline.py` (`Upload and predict` validates uploaded 3-CSV sets in ephemeral temp dir via `service.forecast_uploaded` + `Local training` explicit job trigger via `ml/northline/jobs.py`). |
| FR-18 | Export insights/report summary of selected range | C | Done | React JSON forecast and formula-safe multi-road/date CSV exports, Streamlit forecast/history/upload-quality downloads, plus generated [NORTHLINE_EVALUATION.md](NORTHLINE_EVALUATION.md). |

## PRD Section 3.3 Success Criteria & NFRs

| Dimension | PRD Target | Measured Result | Met? |
| --- | --- | --- | --- |
| Volume forecast accuracy | MAPE `<= 12%` | **`9.56%`, `10.19%`, `10.01%`, `10.52%`** for +30/+60/+90/+120m | **Yes** |
| Congestion classification | Macro-F1 `>= 0.80` | **Unmet (Open Required Gate):** `0.759–0.769` test (`0.750–0.758` val) via `ordinal_gradient_boosting`; bounded balanced challengers scored `0.731–0.744` val; narrow `0.20` V/C Heavy bin overlaps Moderate/Severe | **No (Unmet Gap)** |
| Accident-risk ranking | ROC-AUC `>= 0.75` | **Unmet (Open Required Gate):** `0.543–0.597` test (`0.565–0.584` val), PR-AUC `0.015–0.023` (`~0.84%–1.08%` positive rate); balanced challengers scored `0.516–0.563` val | **No (Unmet Gap)** |
| DL vs classical benchmark | Sequence RMSE `<` classical RMSE | **All 20/20 sequence models win across +30/+60/+90/+120m** (`56.83–59.05` vs `59.94–63.77`); sequence SHAP/scenarios/monitoring stay explicitly disabled to prevent model misattribution | **Yes** |
| Corridor inference speed | `<= 30 s` for all 25 segments | **`0.35–1.41 s`** per segment/horizon; `2.343 s` full-corridor batch | **Yes** |
| Memory footprint | `>= 150k` rows on 16 GB RAM | **181,200 rows**, peak process RSS **`658.4 MB`** | **Yes** |
| Reproducibility | Seeded & deterministic rerun | `seed=42`, `torch.use_deterministic_algorithms(True)`, full checksums in `manifest.json` | **Yes** |
| Reliability | `0` silent input drops | Every dropped/masked/duplicate row logged with source file & row in `rejected.csv` | **Yes** |
| Dashboard views | All 9 PRD views + supporting modules | 12 Streamlit views verified error-free via `AppTest`; **81/81** cross-browser Playwright workflows passed across Chrome, Firefox, and WebKit (**27** specs including 4 real-Northline and submission CQR/context workflows) | **Yes** |

## Honest Scope Notes & Remaining Gaps

- **Unmet required quantitative ML thresholds**: Congestion macro-F1 (`0.759–0.769` test / `0.750–0.758` validation) and accident-risk ROC-AUC (`0.543–0.597` test / `0.565–0.584` validation; `0.015–0.023` test PR-AUC under `~0.84%–1.08%` rare-event prevalence) remain below mandatory PRD thresholds (`0.80` and `0.75`) under strict leakage-safe holdouts. A bounded validation-only follow-up (`scripts/evaluate_northline_candidates.py` in `artifacts/submission/northline-validation-study.json`) tested `balanced_extra_trees` and `regularized_balanced_boosting` across all four horizons without touching test labels; neither beat the validation incumbents (`0.731–0.744` congestion macro-F1; `0.516–0.563` risk ROC-AUC). Note that an earlier exploratory same-timestamp XGBoost experiment observed `~0.60` validation / `~0.64` test ROC-AUC; that exploratory run shows weak linear/univariate signal (`train |r| <= 0.0368`), not a proven theoretical upper bound. Because the existing historical test partition has been inspected repeatedly across development cycles, genuine threshold validation requires mentor scope sign-off or additional labeled temporal holdout data with richer incident covariates.
- **Model-analysis consistency**: Sequence volume models (`northline-1-h*-seq`) explicitly report `analysis_capabilities = {"explanation": false, "scenario": false, "monitoring": false}` so classical TreeSHAP or scenarios are never silently presented as sequence attributions.
- **Data limitations**: `travel_time` is supplied derived data (not independent GPS ground truth); segment topology/lengths for corridor-sum ETA are not supplied (`ml/northline/graph.py` remains a coordinate-proximity prototype); source-local timestamps lack an explicit timezone label (`Northline · assignment dataset`).
- **Environment note**: On macOS ARM64, importing `torch` before `xgboost` caused a native `libomp` segfault when unpickling XGBoost artifacts; `ml/northline/sequence.py`, `ml/northline/service.py`, and `tests/test_northline.py` now preload `xgboost` before `torch` when both are installed.

## Reproduction

```bash
python -m pip install -r requirements-dev.txt
python -m pip install -r requirements-northline.txt
python scripts/reproduce_northline.py --source /path/to/supplied-folder
FLOWCAST_VERIFY_NORTHLINE=true pytest tests/test_northline.py -ra
streamlit run dashboard/northline.py
```
