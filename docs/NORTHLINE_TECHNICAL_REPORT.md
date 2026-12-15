# FlowCast Northline Technical Report

## Objective and scope

FlowCast forecasts 30–120 minute traffic conditions for 25 Northline segments from three supplied
tables: half-hour sensor records, hourly weather observations and daily calendar events. It produces
volume, speed, travel-time, congestion and accident-risk outputs. The existing hourly UCI I-94 demo
remains a separate workspace.

## Data engineering

The deterministic pipeline validates schemas and physical ranges, parses mixed date formats,
normalizes weather categories, retains the most complete duplicate key record and expands every
segment onto a complete half-hour grid. It records 1,767 duplicate rows, 4,499 missing windows,
239 invalid volumes, 236 invalid speeds and 229 invalid occupancy values. Same-hour weather and
calendar joins cover 100% of grid keys. Null weather fields and sensor targets remain null.

Congestion is filled only when its label is missing and valid recorded volume/capacity supports the
data dictionary's V/C bands. Every derived label carries `congestion_label_source`. A validation
ablation compared raw missingness indicators, two-window past-only forward fill and training-fit IQR
feature caps. Training-fit IQR caps produced the lowest 30-minute validation RMSE; no variant changed
ground-truth targets. See [NORTHLINE_DATA_QUALITY.md](NORTHLINE_DATA_QUALITY.md).

## Forecast identity and leakage control

Sensor timestamps mark window starts. A row becomes available at window end, and a target window
starts at issue time plus the selected horizon. Hourly accumulated weather becomes available at hour
end. Segment-local lag/rolling features, corridor aggregates, weather, calendar and capacity features
use only information available by issue time.

All segments share global chronological train, validation, calibration and test boundaries. Training,
validation and calibration rows are purged when their future target would not be available before the
next partition. Candidate models share eligible samples for fair comparison. Test results never select
models, class multipliers, risk thresholds or probability calibrators.

## Models and mathematics

The classical engine benchmarks persistence, weekly seasonality, Linear/Logistic Regression,
Decision Tree, Random Forest, histogram gradient boosting, XGBoost and SVM. It includes a NumPy MSE
gradient-descent implementation with explicit `Xw+b`, loss and gradient calculations. Bounded purged
expanding folds tune candidate hyperparameters inside training.

The sequence engine trains LSTM, GRU, past-window BiLSTM, multi-task LSTM and causal TCN models from
random weights. Candidate sequence length, depth and hidden size are selected on validation. Every
sequence test score uses the same eligible cohort as the classical volume benchmark.

## Measured results

Volume MAPE is **9.56–10.52%**, meeting the PRD's 12% goal across all four horizons. Congestion macro-F1 sits at **0.759–0.769** test (`0.750–0.758` validation via `ordinal_gradient_boosting`) against the required **>= 0.80** gate. Accident-risk ROC-AUC sits at **0.543–0.597** test (`0.565–0.584` validation) with **0.015–0.023** PR-AUC (~0.84%–1.08% prevalence) against the required **>= 0.75** gate; train feature correlations peak at `|r| = 0.0368`, and an earlier exploratory same-timestamp run (`~0.60` validation / `~0.64` test ROC-AUC) indicates weak feature-label separability rather than establishing a mathematical ceiling. Bounded validation screening (`scripts/evaluate_northline_candidates.py`) confirmed neither `balanced_extra_trees` nor `regularized_balanced_boosting` beat validation incumbents, and existing test reuse is disclosed. After fixing segment-sorted DataLoader shuffling and adding `AdamW` with vectorized batch sampling, **all 20/20 deep sequence runs (`LSTM`, `GRU`, `BiLSTM`, `MultiTaskLSTM`, `TCN` across +30 to +120m) beat the classical champions (`56.83–59.05` RMSE vs `59.94–63.77`)**. Both unmet gates remain explicitly flagged pending mentor decision or richer data.

Independent calibration supplies 80/90/95% regression prediction intervals. Volume's empirical 90%
coverage is **88.74–89.48%**. Detailed subgroup errors, residual
plots, confusion matrices and risk operating points are in
[NORTHLINE_ERROR_ANALYSIS.md](NORTHLINE_ERROR_ANALYSIS.md).

## Product surfaces

FastAPI loads persisted models for replay, scenarios, TreeSHAP and retrospective monitoring. React
provides the primary corridor workspace. Streamlit provides the PRD's twelve local views, including
upload validation, prediction, confidence, comparisons, quality evidence and an explicit local
training control. UI text distinguishes recorded observations, forecasts, simulated scenarios and
estimated risks. No surface claims to show live vehicle GPS positions.

## Reproduction and verification

```bash
python -m pip install -r requirements-dev.txt
python -m pip install -r requirements-northline.txt
python scripts/reproduce_northline.py --source /path/to/supplied-folder
```

The source CSVs, processed row-level data and model artifacts are intentionally ignored by Git until
the owner confirms redistribution rights. Repository tests use synthetic fixtures; opt-in artifact
checks run locally. See [TESTING.md](TESTING.md) and [NORTHLINE_MODEL_CARDS.md](NORTHLINE_MODEL_CARDS.md).
