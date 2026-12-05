"""Produce aggregate acceptance evidence and local figures without publishing raw data."""

import hashlib
import importlib.metadata
import json
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from ml.northline import HORIZONS_MINUTES  # noqa: E402
from ml.northline.service import ARTIFACTS, DATA, ROOT, evaluation  # noqa: E402


def generate_data_quality_report(
    data_dir: Path | None = None,
    output_path: Path | None = None,
) -> Path:
    """Write standalone Northline data-quality markdown audit from quality.json and rejected.csv."""
    source_dir = data_dir or DATA
    target_path = output_path or (ROOT / "docs/NORTHLINE_DATA_QUALITY.md")
    quality = json.loads((source_dir / "quality.json").read_text())
    rejected_path = source_dir / "rejected.csv"
    rejected = (
        pd.read_csv(rejected_path)
        if rejected_path.exists()
        else pd.DataFrame(columns=["source_file", "source_row", "reason"])
    )
    missing_before = quality.get("missing_before", {})
    missing_after = quality.get("missing_after", {})
    weather_before = quality.get("weather_missing_before", {})

    lines = [
        "# Northline Data Quality Report",
        "",
        "Generated directly from cleaned Northline ingestion telemetry (`quality.json` and "
        "`rejected.csv`). Original raw CSVs remain untouched outside Git; missing evaluation "
        "targets and labels are never fabricated.",
        "",
        "## 1. Source Integrity & Grid Coverage",
        "",
        f"- **Date range**: `{quality['range'][0]}` to `{quality['range'][1]}` "
        "(30-minute cadence).",
        f"- **Segments & complete grid**: `{quality['segments']}` segments, "
        f"`{quality['grid_rows']:,}` regular grid rows.",
        f"- **Duplicates removed**: `{quality['duplicates_removed']:,}` (policy: most-complete "
        "record wins, source row order breaks ties).",
        f"- **Explicit missing windows retained**: `{quality['missing_windows']:,}`.",
        f"- **Congestion labels derived**: `{quality['congestion_labels_derived']:,}` "
        "(disagreements with supplied labels: "
        f"`{quality.get('congestion_label_disagreements', 0)}`).",
        f"- **Join coverage**: weather `{quality['weather_join_coverage']:.1%}`, "
        f"calendar `{quality['calendar_join_coverage']:.1%}`.",
        "",
        "| Source File | Raw Rows | SHA-256 |",
        "|---|---:|---|",
    ]
    for name, meta in quality.get("sources", {}).items():
        lines.append(f"| `{name}` | {meta['rows']:,} | `{meta['sha256']}` |")

    lines += [
        "",
        "## 2. Rejected & Masked Input Audit",
        "",
        "| Source File | Reason | Records Flagged |",
        "|---|---|---:|",
    ]
    if not rejected.empty:
        grouped = (
            rejected.groupby(["source_file", "reason"], dropna=False)
            .size()
            .reset_index(name="count")
            .sort_values("count", ascending=False)
        )
        for row in grouped.itertuples():
            lines.append(f"| `{row.source_file}` | {row.reason} | {row.count:,} |")
    else:
        lines.append("| — | None | 0 |")

    lines += [
        "",
        "## 3. Before vs After Missing Values",
        "",
        "Because missing segment/time windows (`"
        + f"{quality['missing_windows']:,}` rows) are inserted explicitly onto the complete grid "
        "rather than interpolated across gaps, `missing_after` includes both missing raw fields "
        "and inserted grid gaps.",
        "",
        "| Field | Missing Before (Raw) | Missing After (Complete Grid) | Cleaning / Mask Rule |",
        "|---|---:|---:|---|",
    ]
    field_notes = {
        "traffic_volume": "Negative/non-finite masked; grid gaps preserved as NaN",
        "avg_speed": "Values outside [0, 200] masked; grid gaps preserved as NaN",
        "occupancy": "Values outside [0, 100] masked; grid gaps preserved as NaN",
        "congestion_level": "Missing derived strictly from V/C bands when volume is valid",
        "travel_time": "Non-positive masked; grid gaps preserved as NaN",
        "accident_count": "Negative/fractional masked; grid gaps preserved as NaN",
        "temperature": "Values outside [-90, 60] C masked; weather gaps un-imputed",
        "rainfall": "Negative values masked",
        "visibility": "Negative values masked; weather gaps un-imputed",
    }
    for col, note in field_notes.items():
        before_val = missing_before.get(col, weather_before.get(col, 0))
        after_val = missing_after.get(col, 0)
        lines.append(f"| `{col}` | {before_val:,} | {after_val:,} | {note} |")

    lines += [
        "",
        "## 4. Statistical Outlier Audit (Descriptive Only)",
        "",
        "Physical range violations are masked above; statistical extremes (IQR / Z-score) are "
        "audited here without silently deleting real traffic spikes.",
        "",
        "| Field | Q1 | Q3 | IQR Fences | IQR Flags | |Z| > 3 Flags |",
        "|---|---:|---:|---|---:|---:|",
    ]
    for col, stats in quality.get("descriptive_outliers", {}).items():
        q1 = f"{stats['q1']:.2f}" if stats.get("q1") is not None else "n/a"
        q3 = f"{stats['q3']:.2f}" if stats.get("q3") is not None else "n/a"
        lo = stats.get("iqr_lower_fence")
        hi = stats.get("iqr_upper_fence")
        fences = f"[{lo:.2f}, {hi:.2f}]" if lo is not None and hi is not None else "n/a"
        lines.append(
            f"| `{col}` | {q1} | {q3} | {fences} | "
            f"{stats['iqr_flags']:,} | {stats['zscore_flags']:,} |"
        )

    ablation = quality.get("causal_treatment_ablation")
    if ablation:
        lines += [
            "",
            "## 5. Causal Imputation & IQR Feature Treatment Evaluation",
            "",
            f"Evaluated strictly on chronological `{ablation['evaluation_split']}` (`h="
            f"{ablation['horizon_minutes']}m`, `targets_imputed={ablation['targets_imputed']}`). "
            "Training-partition IQR bounds are fitted solely before validation start and applied "
            "only to historical input features.",
            "",
            "| Variant | Ffill | IQR Cap | Imputed | Capped | Val MAE | Val RMSE | Val R² |",
            "|---|---:|---|---:|---:|---:|---:|---:|",
        ]
        for variant, item in ablation.get("variants", {}).items():
            lines.append(
                f"| `{variant}` | {item['causal_ffill_windows']} | "
                f"{'Yes' if item['iqr_capped'] else 'No'} | "
                f"{item['imputed_input_cells']:,} | {item['capped_input_cells']:,} | "
                f"{item['val_mae']:.2f} | {item['val_rmse']:.2f} | {item['val_r2']:.4f} |"
            )
        lines.append(f"\n- **Validation-lowest RMSE variant**: `{ablation['recommended_mode']}`.")

    lines += [
        "",
        "## 6. Alignment Rules & Unresolved Limitations",
        "",
        "- **Sensor timing**: Raw timestamps indicate 30-minute window start; features treat "
        "readings as available strictly at window end (`+30 min`).",
        "- **Weather timing**: Descriptive EDA uses the same clock hour; forecasting lags "
        "weather conservatively until hour end (`+1h`).",
        "- **Unresolved provenance limits**: Real-world origin/timezone is unverified; "
        "`travel_time` is supplied/derived rather than independent GPS telemetry; and no "
        "validated road-network order exists for end-to-end corridor travel-time summation.",
        "",
    ]
    target_path.write_text("\n".join(lines))
    return target_path


def generate_error_analysis(
    artifact_dir: Path | None = None,
    observations_path: Path | None = None,
    output_path: Path | None = None,
) -> Path:
    """Write all-horizon subgroup/calibration analysis and residual figures."""
    source = artifact_dir or ARTIFACTS
    observations_file = observations_path or (DATA / "observations.csv")
    target = output_path or (ROOT / "docs/NORTHLINE_ERROR_ANALYSIS.md")
    observations = pd.read_csv(
        observations_file, usecols=["road_id", "timestamp", "weather_condition"]
    )
    observations["target_time"] = pd.to_datetime(observations.pop("timestamp"))
    lines = [
        "# Northline Multi-Horizon Error and Calibration Analysis",
        "",
        "All results use the held-out test partition. Volume is vehicles per 30-minute window. "
        "Subgroups are diagnostic slices of the same test predictions, not model-selection data.",
        "",
    ]
    figures = source / "figures"
    figures.mkdir(parents=True, exist_ok=True)
    for horizon in HORIZONS_MINUTES:
        report = json.loads((source / f"h{horizon}/evaluation.json").read_text())
        predictions = pd.read_csv(source / f"h{horizon}/test_predictions.csv")
        volume = predictions.loc[predictions.target.eq("traffic_volume")].copy()
        volume["target_time"] = pd.to_datetime(volume.target_time)
        volume["residual"] = volume.observed - volume.forecast
        volume["absolute_error"] = volume.residual.abs()
        volume = volume.merge(
            observations, on=["road_id", "target_time"], how="left", validate="many_to_one"
        )
        peak = volume.target_time.dt.hour.isin([7, 8, 9, 17, 18, 19])
        weekend = volume.target_time.dt.dayofweek.ge(5)
        intervals = report["targets"]["traffic_volume"]["intervals"]
        congestion = report["targets"]["congestion_level"]
        congestion_score = congestion["candidates"][congestion["champion"]]["test"]
        risk = report["targets"]["accident_risk"]
        risk_score = risk["candidates"][risk["champion"]]["test"]
        lines += [
            f"## {horizon} minutes",
            "",
            f"- Volume residual bias `{volume.residual.mean():.2f}`, RMSE "
            f"`{np.sqrt(np.mean(volume.residual**2)):.2f}`, p95 absolute error "
            f"`{volume.absolute_error.quantile(0.95):.2f}`.",
            f"- Peak MAE `{volume.loc[peak, 'absolute_error'].mean():.2f}`; off-peak MAE "
            f"`{volume.loc[~peak, 'absolute_error'].mean():.2f}`.",
            f"- Weekday MAE `{volume.loc[~weekend, 'absolute_error'].mean():.2f}`; weekend MAE "
            f"`{volume.loc[weekend, 'absolute_error'].mean():.2f}`.",
            "- Weather-condition MAE: "
            + ", ".join(
                f"{name} `{value:.2f}`"
                for name, value in volume.groupby("weather_condition", dropna=False)
                .absolute_error.mean()
                .items()
            ),
            f"- Congestion champion `{congestion['champion']}` macro-F1 "
            f"`{congestion_score['macro_f1']:.3f}`; confusion matrix order "
            f"Free-flow/Moderate/Heavy/Severe: `{congestion_score['confusion_matrix']}`.",
            f"- Risk champion `{risk['champion']}` threshold "
            f"`{risk['threshold_tuning']['operating_threshold']:.5f}`; positive "
            "precision/recall/F1 "
            f"`{risk_score.get('positive_precision', 0):.3f}`/"
            f"`{risk_score.get('positive_recall', 0):.3f}`/"
            f"`{risk_score.get('positive_f1', 0):.3f}`; ROC-AUC "
            f"`{risk_score.get('roc_auc', float('nan')):.3f}` and PR-AUC "
            f"`{risk_score.get('pr_auc', float('nan')):.3f}`.",
            "",
            "### Prediction interval calibration",
            "",
            "| Nominal interval | Empirical coverage | Mean width | Calibration samples |",
            "|---:|---:|---:|---:|",
        ]
        for nominal, stats in intervals.items():
            lines.append(
                f"| {float(nominal):.0%} | {stats['coverage']:.2%} | "
                f"{stats['mean_width']:.2f} | {stats['calibration_count']:,} |"
            )
        lines.append("")
        figure, axes = plt.subplots(1, 2, figsize=(11, 4))
        axes[0].hist(volume.residual, bins=50)
        axes[0].axvline(0, color="black", linestyle="--")
        axes[0].set(title=f"h{horizon} volume residuals", xlabel="Observed - forecast")
        nominal = [float(level) for level in intervals]
        empirical = [intervals[level]["coverage"] for level in intervals]
        axes[1].plot(nominal, nominal, linestyle="--", label="ideal")
        axes[1].plot(nominal, empirical, marker="o", label="measured")
        axes[1].set(title="Prediction interval calibration", xlabel="Nominal", ylabel="Empirical")
        axes[1].legend()
        figure.tight_layout()
        figure.savefig(figures / f"h{horizon}-residuals.png")
        plt.close(figure)
    target.write_text("\n".join(lines).rstrip() + "\n")
    return target


def generate():
    generate_data_quality_report()
    generate_error_analysis()
    quality = json.loads((DATA / "quality.json").read_text())
    observations = pd.read_csv(DATA / "observations.csv")
    figures = ARTIFACTS / "figures"
    figures.mkdir(parents=True, exist_ok=True)
    numeric = ["traffic_volume", "avg_speed", "occupancy", "travel_time", "rainfall", "visibility"]
    observations[numeric].describe().to_csv(ARTIFACTS / "descriptive_statistics.csv")
    observations[numeric].corr().to_csv(ARTIFACTS / "correlation.csv")
    observations[numeric].cov().to_csv(ARTIFACTS / "covariance.csv")
    observations[numeric].hist(bins=40, figsize=(12, 8))
    plt.tight_layout()
    plt.savefig(figures / "distributions.png")
    plt.close("all")
    lines = [
        "# Northline measured evaluation and model card",
        "",
        "This report concerns the supplied assignment dataset, not live I-94 traffic.",
        "Original datasets are unchanged and excluded from Git. Generated models and row-level",
        "prediction exports also remain local. Source redistribution permission is unverified.",
        "",
        "## Data quality",
        "",
        f"- Source traffic rows: {quality['sources']['traffic_sensor_log.csv']['rows']:,}.",
        f"- Segments: {quality['segments']}; complete grid: {quality['grid_rows']:,} rows.",
        f"- Duplicate records removed: {quality['duplicates_removed']:,}.",
        f"- Missing windows retained explicitly: {quality['missing_windows']:,}.",
        f"- Missing congestion labels derived: {quality['congestion_labels_derived']:,}.",
        f"- Invalid fields masked: `{quality['invalid_values']}`.",
        f"- Weather/calendar key coverage: {quality['weather_join_coverage']:.1%} / "
        f"{quality['calendar_join_coverage']:.1%}. Missing field values are not invented.",
        "",
        "## Volume forecast acceptance",
        "",
        "Counts are vehicles per **30-minute window**, not hourly volumes. Test cohorts are",
        "identical across classical candidates and recurrent models for each horizon.",
        "",
        "| Horizon | Classical champion | MAE | RMSE | R² | MAPE nonzero | n | 90% coverage |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    sequence_lines = [
        "",
        "## Random-initialized sequence benchmarks & convergence",
        "",
        "Current runs evaluate residual-skip `lstm`, `gru`, `bilstm`, `multitask_lstm`, and "
        "causal dilated `tcn` (`MinMax` bounded + `StandardScaler` unbounded inputs, Adam + "
        "weight decay, plateau LR, gradient clipping, early stopping) tuned across sequence "
        "lengths `(12, 24)` and layer depths `(1, 2)` on validation.",
        "BiLSTM reads both directions **within the past input window only**.",
        "",
        (
            "| Horizon | Model | Len | Hidden/L | Best Ep | Val RMSE | "
            "Test RMSE | Test MAE | Gap | Beats classical? |"
        ),
        "|---|---|---:|---|---:|---:|---:|---:|---:|---|",
    ]
    dl_cards = {}
    targets_lines = [
        "",
        "## Other targets",
        "",
        "| Horizon | Target | Champion | Test result |",
        "|---|---|---|---|",
    ]
    error_lines = [
        "",
        "## Error analysis (h=30 volume & congestion)",
        "",
    ]
    vol_mapes, cls_rmses, dl_all_rmses, cong_f1s, risk_aucs = [], [], [], [], []
    multitask_notes = []
    for horizon in HORIZONS_MINUTES:
        report = evaluation(horizon)
        volume = report["targets"]["traffic_volume"]
        score = volume["candidates"][volume["champion"]]["test"]
        coverage = volume["intervals"]["0.9"]["coverage"]
        vol_mapes.append(score["mape_nonzero"])
        cls_rmses.append(score["rmse"])
        lines.append(
            f"| {horizon} min | {volume['champion']} | {score['mae']:.2f} | "
            f"{score['rmse']:.2f} | {score['r2']:.3f} | {score['mape_nonzero']:.2f}% | "
            f"{score['sample_count']} | {coverage:.2%} |"
        )
        sequence = json.loads((ARTIFACTS / f"h{horizon}/sequences/evaluation.json").read_text())
        dl_cards[f"h{horizon}"] = {}
        dl_rmses = {volume["champion"]: score["rmse"]}
        for name, entry in sequence["models"].items():
            s = entry["scores"]["test"]
            conv = entry.get("convergence", {})
            best_ep = conv.get("best_epoch", len(entry.get("training_curve", [])))
            gap = conv.get("generalization_gap", 0.0)
            seq_len = entry.get("length", sequence.get("length", 12))
            layers = entry.get("num_layers", 1)
            sequence_lines.append(
                f"| {horizon} | {name} | {seq_len} | {entry.get('hidden_size', 24)}/{layers} | "
                f"{best_ep} | {entry['scores']['validation']['rmse']:.2f} | "
                f"{s['rmse']:.2f} | {s['mae']:.2f} | {gap:.4f} | "
                f"{'Yes' if s['rmse'] < score['rmse'] else 'No'} |"
            )
            dl_rmses[name] = s["rmse"]
            dl_all_rmses.append(s["rmse"])
            if name == "multitask_lstm" and "congestion_macro_f1" in s:
                multitask_notes.append(
                    f"- `h{horizon}` multi-task congestion head test macro-F1: "
                    f"`{s['congestion_macro_f1']:.3f}`."
                )
            if entry.get("model_card"):
                dl_cards[f"h{horizon}"][name] = entry["model_card"]
            curve = pd.DataFrame(entry["training_curve"]).set_index("epoch")
            ax = curve.plot(title=f"h{horizon} {name} convergence (best epoch {best_ep})")
            ax.axvline(best_ep, linestyle="--", alpha=0.6)
            ax.set_ylabel("Scaled MSE loss")
            ax.grid(alpha=0.25)
            plt.tight_layout()
            plt.savefig(figures / f"h{horizon}-{name}-curve.png")
            plt.close("all")
        pd.Series(dl_rmses).plot(
            kind="bar", title=f"h{horizon}: Classical champion vs DL test RMSE"
        )
        plt.ylabel("RMSE (veh / 30 min)")
        plt.tight_layout()
        plt.savefig(figures / f"h{horizon}-dl-comparison.png")
        plt.close("all")
        for target, entry in report["targets"].items():
            if target == "traffic_volume":
                continue
            s = entry["candidates"][entry["champion"]]["test"]
            if target == "accident_risk":
                risk_aucs.append(float(s.get("roc_auc", float("nan"))))
                p_val = s.get("positive_precision", 0.0)
                r_val = s.get("positive_recall", 0.0)
                value = (
                    f"ROC-AUC {s.get('roc_auc', float('nan')):.3f}; "
                    f"PR-AUC {s.get('pr_auc', float('nan')):.3f}; "
                    f"Brier {s['brier']:.5f}; "
                    f"P/R {p_val:.3f}/{r_val:.3f}"
                )
            elif target == "congestion_level":
                cong_f1s.append(float(s["macro_f1"]))
                value = f"macro-F1 {s['macro_f1']:.3f}"
            else:
                value = f"MAE {s['mae']:.3f}; RMSE {s['rmse']:.3f}; R² {s['r2']:.3f}"
            targets_lines.append(f"| {horizon} | {target} | {entry['champion']} | {value} |")
        predictions = pd.read_csv(ARTIFACTS / f"h{horizon}/test_predictions.csv")
        selected = predictions.loc[
            predictions.target.eq("traffic_volume") & predictions.road_id.eq("NL-001")
        ].tail(96)
        selected.set_index("target_time")[["observed", "forecast"]].plot(
            title=f"NL-001 h{horizon}: vehicles / 30min", figsize=(12, 4)
        )
        plt.tight_layout()
        plt.savefig(figures / f"h{horizon}-predictions.png")
        plt.close("all")
        if horizon == HORIZONS_MINUTES[0]:
            vol = predictions.loc[predictions.target.eq("traffic_volume")].copy()
            vol["target_ts"] = pd.to_datetime(vol.target_time)
            vol["abs_err"] = (vol.observed - vol.forecast).abs()
            vol["residual"] = vol.observed - vol.forecast
            obs_lookup = observations[["road_id", "timestamp", "weather_condition"]].rename(
                columns={"timestamp": "target_time"}
            )
            vol = vol.merge(obs_lookup, on=["road_id", "target_time"], how="left")
            peak = vol.target_ts.dt.hour.isin([7, 8, 9, 17, 18, 19])
            weekend = vol.target_ts.dt.dayofweek.ge(5)
            error_lines += [
                f"- Residual mean bias: `{vol.residual.mean():.2f}`, "
                f"residual std: `{vol.residual.std():.2f}`, "
                f"p95 abs error: `{vol.abs_err.quantile(0.95):.2f}` veh/30min.",
                f"- Peak-hour MAE (`07–09, 17–19`): `{vol.loc[peak, 'abs_err'].mean():.2f}` vs "
                f"off-peak MAE: `{vol.loc[~peak, 'abs_err'].mean():.2f}`.",
                f"- Weekday MAE: `{vol.loc[~weekend, 'abs_err'].mean():.2f}` vs "
                f"weekend MAE: `{vol.loc[weekend, 'abs_err'].mean():.2f}`.",
            ]
            by_weather = vol.groupby("weather_condition", dropna=False)["abs_err"].mean()
            weather_summary = ", ".join(f"{cond}: {val:.2f}" for cond, val in by_weather.items())
            error_lines.append(f"- Volume MAE by target weather: {weather_summary}.")
            cong = report["targets"]["congestion_level"]
            cm = cong["candidates"][cong["champion"]]["test"]["confusion_matrix"]
            error_lines.append(
                f"- Congestion (`{cong['champion']}`) confusion matrix "
                f"[Free, Mod, Heavy, Severe]: `{cm}`."
            )
    lines += sequence_lines + multitask_notes + targets_lines + error_lines
    acceptance_summary = (
        f"- Honest PRD acceptance summary: volume MAPE (`{min(vol_mapes):.2f}%–"
        f"{max(vol_mapes):.2f}%` vs `<= 12%`), congestion macro-F1 (`{min(cong_f1s):.3f}–"
        f"{max(cong_f1s):.3f}` vs `>= 0.80`), accident-risk ROC-AUC (`{min(risk_aucs):.3f}–"
        f"{max(risk_aucs):.3f}` vs `>= 0.75`), and sequence RMSE (`{min(dl_all_rmses):.2f}–"
        f"{max(dl_all_rmses):.2f}` vs classical `{min(cls_rmses):.2f}–{max(cls_rmses):.2f}`). "
        "Cross-account saved Northline scenarios remain outside React."
    )
    lines += [
        "",
        "## Model card and limitations",
        "",
        "- Global chronological split: 70% train, 10% validation, 10% calibration, 10% test.",
        "- Training and validation labels must be available strictly before the next partition.",
        "- Sensor availability is window end (+30 minutes); weather waits until hour end.",
        "- Scaling/imputation fit training rows only; missing ground-truth targets are excluded.",
        "- Candidate hyperparameters are selected inside training via 2-fold purged expanding "
        "CV (`ml/northline/tuning.py`); partition selection uses validation RMSE "
        "(regression), validation macro-F1 (congestion), and validation ROC-AUC (accident risk).",
        "- Sequence candidates (LSTM, GRU, BiLSTM, Multi-Task LSTM, and causal TCN) are "
        "benchmarked on the exact classical test cohorts (`ml/northline/sequence.py`), with "
        "per-model convergence summaries stored in `dl_model_cards.json`.",
        "- Independent calibration generates 80/90/95% regression prediction intervals; coverage",
        "  and mean width for every target are in each local evaluation.json.",
        "- Travel time is supplied derived data, not independent GPS travel-time ground truth.",
        "- No validated corridor route order/length is supplied; segment sums are not presented",
        "  as a real end-to-end route ETA.",
        "- Source timezone and real-world data provenance are unverified.",
        "- Model outputs may extrapolate outside physical ranges; raw regression predictions and",
        "  intervals are reported without silently clipping evaluation results.",
        "- Source hashes, package versions and artifact checksums are in local manifest.json.",
        "- Serving surfaces: Streamlit (`dashboard/northline.py`, 12 views verified via "
        "`AppTest`) handles upload/validation, local retraining (`ml/northline/jobs.py`), "
        "prediction confidence, global importance, and CSV range exports; React "
        "(`frontend/src/components/Northline.tsx`) handles 25-segment replay, TreeSHAP "
        "explanations, weather scenarios, and monitoring; UCI V2 features remain unchanged.",
        acceptance_summary,
        "",
        "## Reproduction",
        "",
        "```bash",
        "python -m ml.northline.data --source /path/to/supplied-folder",
        "python -m ml.northline.train",
        "python -m ml.northline.sequence",
        "python -m ml.northline.report",
        "streamlit run dashboard/northline.py",
        "```",
        "",
    ]
    (ROOT / "docs/NORTHLINE_EVALUATION.md").write_text("\n".join(lines))
    (ARTIFACTS / "dl_model_cards.json").write_text(json.dumps(dl_cards, indent=2) + "\n")
    manifest = {
        "sources": quality["sources"],
        "seed": 42,
        "packages": {
            name: importlib.metadata.version(name)
            for name in ("numpy", "pandas", "scikit-learn", "torch", "xgboost", "streamlit")
        },
        "files": {
            str(path.relative_to(ARTIFACTS)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(ARTIFACTS.rglob("*"))
            if path.is_file() and path.name != "manifest.json"
        },
    }
    (ARTIFACTS / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    generate()
