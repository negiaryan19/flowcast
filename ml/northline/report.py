"""Produce aggregate acceptance evidence and local figures without publishing raw data."""

import hashlib
import importlib.metadata
import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from ml.northline import HORIZONS_MINUTES  # noqa: E402
from ml.northline.service import ARTIFACTS, DATA, ROOT, evaluation  # noqa: E402


def generate():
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
            obs_lookup = observations[
                ["road_id", "timestamp", "weather_condition"]
            ].rename(columns={"timestamp": "target_time"})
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
            weather_summary = ", ".join(
                f"{cond}: {val:.2f}" for cond, val in by_weather.items()
            )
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
