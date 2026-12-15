"""Train leakage-safe traffic forecasting artifacts for supported horizons."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from ml.analysis import data_quality_summary, segment_error_analysis
from ml.anomaly import fit_anomaly_detector, score_anomalies
from ml.benchmark import (
    JOBLIB_COMPRESSION,
    candidate_models,
    evaluate_models_on_test,
    fit_and_measure,
    optional_challenger_models,
    regression_metrics,
)
from ml.data import FEATURE_COLUMNS, build_features, chronological_split, clean_hourly, load_raw
from ml.diagnostics import historical_drift_report, model_diagnostics
from ml.download_data import CSV_PATH, download
from ml.explain import global_feature_importance
from ml.intervals import (
    calibrate_cqr_intervals,
    calibrate_intervals,
    forecast_intervals,
    interval_subgroup_coverage,
    predict_quantile_bounds,
    train_quantile_models,
)
from ml.patterns import hourly_weekday_pattern, traffic_pattern_summary
from ml.validation import verify_chronological_split

ROOT = Path(__file__).resolve().parents[1]
SUPPORTED_HORIZONS = (1, 3, 6, 12, 24)
UCI_MODEL_VERSION_PREFIX = "0.6.0"


def artifact_path(horizon: int) -> Path:
    """Return the stable artifact location for one supported forecast horizon."""
    if horizon not in SUPPORTED_HORIZONS:
        raise ValueError(f"Unsupported horizon: {horizon}. Use one of {SUPPORTED_HORIZONS}.")
    return ROOT / "artifacts" / f"traffic_volume_{horizon}h.joblib"


def report_path(horizon: int) -> Path:
    """Keep the established 1h report name and version all other reports by horizon."""
    if horizon == 1:
        return ROOT / "reports" / "model_metrics.json"
    if horizon not in SUPPORTED_HORIZONS:
        raise ValueError(f"Unsupported horizon: {horizon}. Use one of {SUPPORTED_HORIZONS}.")
    return ROOT / "reports" / f"model_metrics_{horizon}h.json"


def metrics(actual: pd.Series, predicted: np.ndarray | pd.Series) -> dict[str, float]:
    return regression_metrics(actual, np.asarray(predicted))


def predict_champion(artifact: dict, frame: pd.DataFrame) -> np.ndarray:
    champion = artifact["champion"]
    if artifact.get("model") is not None:
        return np.maximum(0, artifact["model"].predict(frame[FEATURE_COLUMNS]))
    return frame[f"{champion}_baseline"].to_numpy()


def train(horizon: int = 1) -> dict:
    """Train one model without using any target-time observations as features."""
    if horizon not in SUPPORTED_HORIZONS:
        raise ValueError(f"Unsupported horizon: {horizon}. Use one of {SUPPORTED_HORIZONS}.")
    csv_path = CSV_PATH if CSV_PATH.exists() else download()
    raw = load_raw(csv_path)
    hourly = clean_hourly(raw)
    prepared = build_features(hourly, horizon=horizon)
    split = chronological_split(prepared)
    verified_periods = verify_chronological_split(split)

    validation_results = {
        "persistence": metrics(
            split.validation["target"], split.validation["persistence_baseline"]
        ),
        "seasonal": metrics(split.validation["target"], split.validation["seasonal_baseline"]),
    }
    trained_models: dict[str, object] = {}
    for name, candidate in candidate_models().items():
        trained, result = fit_and_measure(
            candidate,
            split.train[FEATURE_COLUMNS],
            split.train["target"],
            split.validation[FEATURE_COLUMNS],
            split.validation["target"],
        )
        trained_models[name] = trained
        validation_results[name] = result
    champion = min(validation_results, key=lambda name: validation_results[name]["mae"])
    champion_model = trained_models.get(champion)

    optional_validation: dict[str, dict[str, float]] = {}
    optional_test: dict[str, dict[str, float]] = {}
    for opt_name, opt_candidate in optional_challenger_models().items():
        opt_trained, opt_val = fit_and_measure(
            opt_candidate,
            split.train[FEATURE_COLUMNS],
            split.train["target"],
            split.validation[FEATURE_COLUMNS],
            split.validation["target"],
        )
        optional_validation[opt_name] = opt_val
        optional_test.update(
            evaluate_models_on_test(
                {opt_name: opt_trained},
                split.test[FEATURE_COLUMNS],
                split.test["target"],
            )
        )

    artifact = {
        "schema_version": 2,
        "model_version": f"{UCI_MODEL_VERSION_PREFIX}-h{horizon}",
        "trained_at": datetime.now(UTC).isoformat(),
        "champion": champion,
        "model": champion_model,
        "feature_columns": FEATURE_COLUMNS,
        "horizon_hours": horizon,
        "target": "traffic_volume",
        "units": "vehicles/hour",
        "data_mode": "historical",
        "source": "UCI Metro Interstate Traffic Volume",
        "source_period": {
            "start": str(hourly.index.min()),
            "end": str(hourly.index.max()),
        },
        "location": {
            "id": "i94-atr-301-westbound",
            "name": "I-94 ATR 301 Westbound",
            "region": "Minneapolis–St Paul, Minnesota, USA",
            "latitude": 44.9537,
            "longitude": -93.0900,
            "coordinate_note": "Approximate corridor display anchor",
        },
        "latest_features": prepared.iloc[-1][FEATURE_COLUMNS].to_dict(),
        "latest_issue_time": prepared.index[-1].isoformat(),
        "latest_target_time": prepared.iloc[-1]["target_time"].isoformat(),
    }
    test_predictions = predict_champion(artifact, split.test)
    train_predictions = predict_champion(artifact, split.train)
    assert split.calibration is not None
    calibration_predictions = predict_champion(artifact, split.calibration)
    test_candidates = evaluate_models_on_test(
        trained_models, split.test[FEATURE_COLUMNS], split.test["target"]
    )
    test_results = {
        "persistence": metrics(split.test["target"], split.test["persistence_baseline"]),
        "seasonal": metrics(split.test["target"], split.test["seasonal_baseline"]),
        **test_candidates,
        "champion": metrics(split.test["target"], test_predictions),
    }
    artifact["evaluation"] = {
        "validation": validation_results,
        "test": test_results,
    }
    artifact["error_analysis"] = segment_error_analysis(split.test, test_predictions)
    artifact["diagnostics"] = model_diagnostics(split.test, test_predictions)
    artifact["monitoring"] = historical_drift_report(
        split.train,
        split.test,
        train_predictions,
        test_predictions,
        validation_results[champion]["mae"],
        test_results["champion"]["mae"],
    )
    artifact["prediction_intervals"] = calibrate_intervals(
        split.calibration["target"],
        calibration_predictions,
        split.test["target"],
        test_predictions,
    )
    quantile_models = train_quantile_models(split.train[FEATURE_COLUMNS], split.train["target"])
    cal_quantiles = predict_quantile_bounds(
        quantile_models, split.calibration, feature_columns=FEATURE_COLUMNS
    )
    test_quantiles = predict_quantile_bounds(
        quantile_models, split.test, feature_columns=FEATURE_COLUMNS
    )
    artifact["quantile_models"] = quantile_models
    artifact["cqr_intervals"] = calibrate_cqr_intervals(
        split.calibration["target"],
        cal_quantiles,
        split.test["target"],
        test_quantiles,
    )
    artifact["interval_subgroup_coverage"] = interval_subgroup_coverage(
        split.test, test_predictions, artifact["prediction_intervals"]
    )
    artifact["interval_subgroup_coverage_method"] = "residual_conformal"
    artifact["cqr_subgroup_coverage"] = interval_subgroup_coverage(
        split.test, test_predictions, artifact["cqr_intervals"], quantiles=test_quantiles
    )
    artifact["data_quality"] = data_quality_summary(raw, hourly, prepared)
    artifact["traffic_patterns"] = hourly_weekday_pattern(hourly)
    artifact["traffic_pattern_summary"] = traffic_pattern_summary(hourly)
    artifact["feature_reference"] = split.train[FEATURE_COLUMNS].median().to_dict()
    artifact["weather_training_support"] = {
        name: {"min": float(split.train[name].min()), "max": float(split.train[name].max())}
        for name in ("temp", "rain_1h", "snow_1h", "clouds_all")
    }
    artifact["weather_input_policy"] = "Issue-time observed weather; past-only fill up to 3 hours"
    artifact["global_feature_importance"] = (
        global_feature_importance(
            champion_model, split.validation[FEATURE_COLUMNS], split.validation["target"]
        )
        if champion_model is not None
        else []
    )
    anomaly_detector = fit_anomaly_detector(split.train)
    artifact["anomaly_detector"] = anomaly_detector
    anomaly_feature_reference = (
        split.train[["volume_now", "volume_lag_24h", "volume_lag_168h", "rain_1h", "snow_1h"]]
        .median()
        .to_dict()
    )
    anomaly_volume_scale = float(split.train["volume_now"].std(ddof=0) or 1.0)
    artifact["anomaly_feature_reference"] = anomaly_feature_reference
    artifact["anomaly_volume_scale"] = anomaly_volume_scale
    artifact["anomaly_training_period"] = [
        str(split.train.index.min()),
        str(split.train.index.max()),
    ]
    artifact["latest_baselines"] = {
        "persistence": float(prepared.iloc[-1]["persistence_baseline"]),
        "seasonal": float(prepared.iloc[-1]["seasonal_baseline"]),
    }

    history = split.test.tail(72).copy()
    history_predictions = predict_champion(artifact, history)
    anomaly_scores = score_anomalies(
        anomaly_detector,
        history,
        anomaly_feature_reference,
        volume_scale=anomaly_volume_scale,
    )
    artifact["history"] = [
        {
            "timestamp": target_time.isoformat(),
            "issue_time": issue_time.isoformat(),
            "target_time": target_time.isoformat(),
            "horizon_hours": horizon,
            "model_version": artifact["model_version"],
            "features": row[FEATURE_COLUMNS].to_dict(),
            "baselines": {
                name: float(row[f"{name}_baseline"]) for name in ("persistence", "seasonal")
            },
            "actual": round(float(actual), 1),
            "predicted": round(float(predicted), 1),
            "prediction_intervals": forecast_intervals(
                float(predicted),
                artifact["prediction_intervals"],
                feature_row=row[FEATURE_COLUMNS].to_dict(),
                quantile_models=quantile_models,
                cqr_calibration=artifact["cqr_intervals"],
                feature_columns=FEATURE_COLUMNS,
            ),
            "anomaly": {
                **anomaly,
                "timestamp": issue_time.isoformat(),
                "actual": float(row["volume_now"]),
                "value_kind": "observed",
            },
        }
        for (issue_time, row), target_time, actual, predicted, anomaly in zip(
            history.iterrows(),
            history["target_time"],
            history["target"],
            history_predictions,
            anomaly_scores,
            strict=True,
        )
    ]

    report = {
        "generated_at": artifact["trained_at"],
        "rows": {
            "raw": len(raw),
            "hourly": len(hourly),
            "prepared": len(prepared),
            "train": len(split.train),
            "validation": len(split.validation),
            "calibration": len(split.calibration),
            "test": len(split.test),
            "purged": len(prepared) - sum(len(frame) for frame in split.periods().values()),
        },
        "periods": {
            "train": [str(split.train.index.min()), str(split.train.index.max())],
            "validation": [str(split.validation.index.min()), str(split.validation.index.max())],
            "calibration": [str(split.calibration.index.min()), str(split.calibration.index.max())],
            "test": [str(split.test.index.min()), str(split.test.index.max())],
        },
        "validation": validation_results,
        "champion": champion,
        "test": test_results,
        "error_analysis": artifact["error_analysis"],
        "diagnostics": artifact["diagnostics"],
        "monitoring": artifact["monitoring"],
        "prediction_intervals": artifact["prediction_intervals"],
        "cqr_intervals": artifact["cqr_intervals"],
        "optional_challengers": {
            "validation": optional_validation,
            "test": optional_test,
        },
        "interval_subgroup_coverage": artifact["interval_subgroup_coverage"],
        "interval_subgroup_coverage_method": artifact["interval_subgroup_coverage_method"],
        "cqr_subgroup_coverage": artifact["cqr_subgroup_coverage"],
        "global_feature_importance": artifact["global_feature_importance"],
        "data_quality": artifact["data_quality"],
        "traffic_patterns": artifact["traffic_patterns"],
        "traffic_pattern_summary": artifact["traffic_pattern_summary"],
        "anomaly_training_period": artifact["anomaly_training_period"],
        "source_period": artifact["source_period"],
        "model_version": artifact["model_version"],
        "horizon_hours": horizon,
        "target_periods": {
            name: [str(frame["target_time"].min()), str(frame["target_time"].max())]
            for name, frame in split.periods().items()
        },
        "weather_input_policy": artifact["weather_input_policy"],
    }

    artifact["evaluation_periods"] = report["periods"]
    artifact["chronological_split_verified"] = verified_periods
    artifact["row_counts"] = report["rows"]

    model_path = artifact_path(horizon)
    metrics_path = report_path(horizon)
    model_path.parent.mkdir(parents=True, exist_ok=True)
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, model_path, compress=JOBLIB_COMPRESSION)
    artifact_size_kb = round(model_path.stat().st_size / 1024, 2)
    report["artifact_size_kb"] = artifact_size_kb
    metrics_path.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    print(f"Saved model artifact: {model_path}")
    return report


def train_all() -> dict[int, dict]:
    """Build every supported horizon independently for reproducible comparison."""
    return {horizon: train(horizon) for horizon in SUPPORTED_HORIZONS}


if __name__ == "__main__":
    train_all()
