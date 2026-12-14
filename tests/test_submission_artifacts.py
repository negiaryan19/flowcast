"""Opt-in integration checks of the actual locally retrained submission artifacts."""

from __future__ import annotations

import json
import os

import joblib
import numpy as np
import pandas as pd
import pytest

from ml.benchmark import regression_metrics
from ml.data import FEATURE_COLUMNS, build_features, chronological_split, clean_hourly, load_raw
from ml.download_data import CSV_PATH
from ml.forecast import select_forecast
from ml.intervals import (
    active_interval_calibration,
    calibrate_cqr_intervals,
    calibrate_intervals,
    interval_subgroup_coverage,
    predict_quantile_bounds,
)
from ml.shap_explain import explain_with_shap
from ml.train import SUPPORTED_HORIZONS, artifact_path, predict_champion, report_path
from ml.validation import verify_chronological_split

pytestmark = pytest.mark.skipif(
    os.getenv("FLOWCAST_VERIFY_ARTIFACTS") != "true",
    reason="Set FLOWCAST_VERIFY_ARTIFACTS=true after local training to verify real artifacts.",
)


@pytest.fixture(scope="module")
def hourly():
    return clean_hourly(load_raw(CSV_PATH))


@pytest.mark.parametrize("horizon", SUPPORTED_HORIZONS)
def test_submission_artifact_matches_data_evaluation_and_explanations(hourly, horizon) -> None:
    artifact = joblib.load(artifact_path(horizon))
    report = json.loads(report_path(horizon).read_text())
    features = build_features(hourly, horizon)
    split = chronological_split(features)
    verify_chronological_split(split)
    assert artifact["schema_version"] == 2
    assert report["champion"] == min(
        report["validation"], key=lambda name: report["validation"][name]["mae"]
    )
    assert report["rows"]["test"] == len(split.test)
    assert set(report["validation"]) == {
        "persistence",
        "seasonal",
        "linear_regression",
        "ridge",
        "random_forest",
        "gradient_boosting",
    }
    # Recompute held-out metrics and coverage with the current dependency stack;
    # loading a pickle alone cannot establish numeric compatibility.
    predicted = predict_champion(artifact, split.test)
    metrics = regression_metrics(split.test["target"], predicted)
    for key in ("mae", "rmse", "wape"):
        assert metrics[key] == report["test"][artifact["champion"]][key]
    calibrated = calibrate_intervals(
        split.calibration["target"], predict_champion(artifact, split.calibration),
        split.test["target"], predicted,
    )
    for level in ("80", "90", "95"):
        assert calibrated[level] == pytest.approx(artifact["prediction_intervals"][level])
    if artifact["champion"] == "random_forest":
        artifact["model"].n_jobs = 1
        np.testing.assert_allclose(predict_champion(artifact, split.test), predicted, atol=1e-9)
    for point in artifact["history"]:
        issue = pd.Timestamp(point["issue_time"])
        target = pd.Timestamp(point["target_time"])
        assert target - issue == pd.Timedelta(hours=horizon)
        assert point["actual"] == hourly.loc[target, "traffic_volume"]
        assert point["anomaly"]["timestamp"] == point["issue_time"]
        assert point["anomaly"]["actual"] == hourly.loc[issue, "traffic_volume"]
        assert point["features"] == features.loc[issue, FEATURE_COLUMNS].to_dict()
    for point in (artifact["history"][0], artifact["history"][-1]):
        selected = select_forecast(artifact, point["timestamp"])
        assert selected["predicted_volume"] == point["predicted"]
        assert selected["prediction_intervals"] == point["prediction_intervals"]
        if artifact.get("model") is not None:
            explanation = explain_with_shap(
                artifact["model"], selected["features"], artifact["feature_reference"]
            )
            assert explanation["prediction"] == pytest.approx(
                selected["predicted_volume"], abs=0.06
            )
            assert explanation["base_value"] + sum(
                c["shap_value"] for c in explanation["contributions"]
            ) == pytest.approx(explanation["prediction"], abs=0.01)
    for level in ("80", "90", "95"):
        interval = artifact["prediction_intervals"][level]
        assert interval["calibration_count"] == len(split.calibration)
        assert interval["test_count"] == len(split.test)
        assert 0 <= interval["test_coverage"] <= 100
        assert interval["mean_width"] > 0

    active = active_interval_calibration(artifact)
    if artifact.get("cqr_intervals"):
        assert active["method"] == "cqr"
        cal_q = predict_quantile_bounds(
            artifact["quantile_models"], split.calibration, feature_columns=FEATURE_COLUMNS
        )
        test_q = predict_quantile_bounds(
            artifact["quantile_models"], split.test, feature_columns=FEATURE_COLUMNS
        )
        recomputed_cqr = calibrate_cqr_intervals(
            split.calibration["target"], cal_q, split.test["target"], test_q
        )
        for level in ("80", "90", "95"):
            assert recomputed_cqr[level] == pytest.approx(artifact["cqr_intervals"][level])
            assert recomputed_cqr[level] == pytest.approx(report["cqr_intervals"][level])
        if "cqr_subgroup_coverage" in report:
            assert report["interval_subgroup_coverage_method"] == "residual_conformal"
            expected_cqr_subgroups = interval_subgroup_coverage(
                split.test, predicted, artifact["cqr_intervals"], quantiles=test_q
            )
            assert set(report["cqr_subgroup_coverage"]) == set(expected_cqr_subgroups)
            for level, groups in expected_cqr_subgroups.items():
                assert set(report["cqr_subgroup_coverage"][level]) == set(groups)
                for group, stats in groups.items():
                    assert report["cqr_subgroup_coverage"][level][group] == pytest.approx(stats)
    else:
        assert active["method"] == "residual_conformal"
