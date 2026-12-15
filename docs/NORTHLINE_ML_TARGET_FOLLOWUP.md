# ML target follow-up — 15 December 2026

**Both required targets remain unmet.** This follow-up implemented and evaluated
16 additional candidate fits across four horizons, without changing the labels,
forecast horizons, eligibility rules, serving models, or required thresholds.

## Changes and verification

`ml/northline/history.py` adds experimental target-clock daily/weekly traffic
profiles, trailing incident rates, observed-window counts, and a past-only
road/clock-slot incident rate. Unknown accident windows are excluded from rate
denominators instead of becoming fabricated negative labels. The existing serving
feature schema remains unchanged.

`scripts/evaluate_northline_history.py` fixes two candidates per target before
evaluation: ordinal boosting and regularized XGBoost for congestion; balanced
logistic regression and shallow additive boosting for accident risk. Each uses
training-fitted preprocessing and the same purged chronological train/validation
cohorts as the incumbents. Congestion class multipliers use validation only, as in
the incumbent pipeline. Calibration and test partitions are not scored.

Five regression cases verify all four horizon alignments, no cross-road mixing,
future-data invariance, unknown incident handling, and rejection of misaligned
input rows. Ruff passes for the three new Python files.

## Measured validation results

| Horizon | Existing congestion F1 | Best new congestion F1 | Existing risk AUC | Best new risk AUC |
| --- | ---: | ---: | ---: | ---: |
| 30 min | 0.7580 | 0.7537 | 0.5727 | 0.5840 |
| 60 min | 0.7512 | 0.7555 | 0.5837 | 0.5868 |
| 90 min | 0.7516 | 0.7525 | 0.5645 | 0.5996 |
| 120 min | 0.7528 | 0.7542 | 0.5792 | 0.5994 |

Required congestion macro-F1 is **0.80**; required accident-risk ROC-AUC is
**0.75**. History logistic regression improves validation ROC-AUC at every horizon,
but its PR-AUC is only 0.0110–0.0135 with approximately 0.84% positive prevalence.
At 30 minutes its PR-AUC decreases from 0.0121 to 0.0110. These results do not
establish reliable operational accident prediction.

The [aggregate evidence](evaluation-northline-history-2026-12-15.json) preserves
parameters, counts, source/artifact hashes, timings, and scores. It contains no raw
observations or model binaries. The experiment finished on 14 December; this
follow-up was documented on 15 December. Execution hashes are retained, with an
explicit note for the subsequent formatting-only runner change.

## Decision and next dependency

Keep the serving models unchanged. The small congestion improvements and larger
but insufficient risk improvements are exploratory validation evidence. Validation
has been reused across studies; the historical test split has also been inspected
in earlier development. Neither is an untouched independent acceptance set.
No new test scores or threshold achievement are claimed.

The supplied cleaning audit reports zero disagreements between known congestion
labels and recorded volume/capacity bins, and 25,943 missing labels derived from
those bins. This supports reviewing boundary errors, but does not justify using
future measured volume as a forecast input. Accident-label generation remains
unverified. These experiments do not prove an upper bound on achievable accuracy.

The next substantive input is the label-generation specification and additional
timestamped incident predictors available at issue time, such as incident alerts,
road closures, or visibility forecasts, plus a new chronological evaluation period.
Their usefulness must be measured; additional data cannot guarantee the targets.
Freeze candidate selection before evaluating that new period. Both thresholds
remain mandatory unless the user explicitly changes the acceptance criteria.

Reproduce locally with the private prepared data and incumbent artifacts:

```bash
python -m scripts.evaluate_northline_history \
  --output artifacts/submission/northline-history-study.json
pytest tests/test_northline_history.py
```
