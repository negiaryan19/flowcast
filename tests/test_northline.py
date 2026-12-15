"""Northline clock alignment and data-quality regression contracts."""

import json

import numpy as np
import pandas as pd
import pytest

from ml.northline.data import prepare
from ml.northline.features import build_features, sequence_indices, split_partitions


@pytest.fixture
def northline_source(tmp_path):
    times = pd.date_range("2025-01-01", periods=400, freq="30min")
    rows = []
    for road in ("NL001", "NL002"):
        for index, time in enumerate(times):
            rows.append(
                {
                    "road_id": road,
                    "road_name": road,
                    "latitude": 28.6,
                    "longitude": 77.2,
                    "weather_station_id": "WS-NORTH",
                    "road_capacity": 1000,
                    "date": str(time.date()),
                    "time": time.strftime("%H:%M"),
                    "traffic_volume": index,
                    "avg_speed": 50,
                    "occupancy": 20,
                    "congestion_level": None,
                    "travel_time": 5,
                    "accident_count": 0,
                    "vehicle_type_dist": json.dumps(
                        {"2W": 0.4, "Car": 0.4, "LCV": 0.1, "HCV": 0.1}
                    ),
                }
            )
    pd.DataFrame(rows).to_csv(tmp_path / "traffic_sensor_log.csv", index=False)
    weather_times = pd.date_range(times.min(), times.max(), freq="h")
    pd.DataFrame(
        {
            "station_id": "WS-NORTH",
            "date": weather_times.strftime("%d/%m/%Y"),
            "time": weather_times.strftime("%H:%M"),
            "weather_condition": "RAIN ",
            "temperature": np.linspace(10, 30, len(weather_times)),
            "rainfall": 1,
            "visibility": 2000,
        }
    ).to_csv(tmp_path / "weather_observations.csv", index=False)
    pd.DataFrame(
        {
            "date": pd.date_range(times.min().date(), times.max().date()).strftime("%Y-%m-%d"),
            "public_holiday": 0,
            "event_flag": 0,
            "roadwork_flag": 0,
        }
    ).to_csv(tmp_path / "calendar_events.csv", index=False)
    return tmp_path


def test_cleaning_preserves_unknown_targets_and_records_rejections(northline_source):
    path = northline_source / "traffic_sensor_log.csv"
    data = pd.read_csv(path)
    data.loc[0, "traffic_volume"] = -1
    data.loc[1, "avg_speed"] = 230
    data.loc[2, "occupancy"] = 110
    data = pd.concat([data.drop(index=3), data.iloc[[4]]])
    data.to_csv(path, index=False)
    frame, quality, rejected = prepare(northline_source)
    assert quality["duplicates_removed"] == 1
    assert quality["missing_windows"] == 1
    assert len(rejected) == 4
    assert pd.isna(frame.iloc[0].traffic_volume)
    assert pd.isna(frame.iloc[0].congestion_level)
    assert not frame.iloc[3].observed_window
    assert pd.isna(frame.iloc[3].travel_time)
    assert frame.weather_condition.eq("rain").all()
    assert quality["weather_join_coverage"] == 1
    assert quality["calendar_join_coverage"] == 1

    # Inject invalid weather temperature and unknown category to confirm weather audit rejections.
    w_path = northline_source / "weather_observations.csv"
    weather = pd.read_csv(w_path)
    weather.loc[0, "temperature"] = 120
    weather.loc[1, "weather_condition"] = "hailstorm"
    weather.to_csv(w_path, index=False)
    w_frame, w_quality, w_rejected = prepare(northline_source)
    assert pd.isna(w_frame.loc[0, "temperature"])
    assert w_quality["unknown_weather_categories"] == 1
    assert set(w_rejected.loc[w_rejected.source_file.eq("weather_observations.csv"), "reason"]) == {
        "invalid temperature",
        "unknown weather category",
    }


@pytest.mark.parametrize("horizon", [30, 60, 90, 120])
def test_exact_elapsed_time_and_purged_partitions(northline_source, horizon):
    data, _, _ = prepare(northline_source)
    frame, _ = build_features(data, horizon)
    assert frame.iloc[0].issue_time == pd.Timestamp("2025-01-01 00:30")
    assert frame.iloc[0].target_traffic_volume == horizon // 30 + 1
    assert (frame.target_time - frame.issue_time).eq(pd.Timedelta(minutes=horizon)).all()
    partitions, _ = split_partitions(frame)
    for earlier, later in zip(
        ("train", "validation", "calibration"), ("validation", "calibration", "test"), strict=True
    ):
        assert (
            frame.loc[partitions[earlier], "target_available_time"].max()
            < frame.loc[partitions[later], "issue_time"].min()
        )
    assert pd.isna(frame.iloc[0].temperature)
    known = frame.weather_available_time.notna()
    assert frame.loc[known, "weather_available_time"].le(frame.loc[known, "issue_time"]).all()


def test_segment_boundaries_and_sequences(northline_source):
    data, _, _ = prepare(northline_source)
    frame, _ = build_features(data, 30)
    assert pd.isna(frame.loc[400, "traffic_volume_lag_1"])
    windows = sequence_indices(frame, 48)
    assert windows.shape == (706, 48)
    assert all(frame.loc[window, "road_id"].nunique() == 1 for window in windows)
    assert windows[0, -1] == 47
    with pytest.raises(ValueError, match="complete half-hour"):
        build_features(data.drop(index=1), 30)
    assert pd.isna(frame.loc[400, "vc_ratio_lag_1"])
    assert "corridor_mean_vc" in frame.columns
    assert "target_hour" in frame.columns


def test_class_weighted_congestion_candidates_tune_cleanly(northline_source):
    from ml.northline.train import candidates, preprocess
    from ml.northline.tuning import purged_folds, tune

    data, _, _ = prepare(northline_source)
    frame, features = build_features(data, 30)
    partitions, _ = split_partitions(frame)
    # Create synthetic multi-class congestion target strictly in training split
    rng = np.random.default_rng(42)
    y = pd.Series(rng.choice([0, 1, 2, 3], size=len(frame), p=[0.6, 0.25, 0.1, 0.05]))
    folds = []
    for fit_idx, val_idx in purged_folds(frame, partitions["train"]):
        tf = preprocess(features)
        folds.append(
            (
                tf.fit_transform(frame.loc[fit_idx, features]),
                tf.transform(frame.loc[val_idx, features]),
                fit_idx,
                val_idx,
            )
        )
    cand = candidates(True, include_xgboost=False, congestion=True)
    expected = {"gradient_boosting_balanced", "random_forest_balanced", "logistic_balanced"}
    assert expected <= set(cand)
    tuned, report = tune(
        cand["gradient_boosting_balanced"], "gradient_boosting_balanced", folds, y, True, False
    )
    assert len(report) >= 2
    assert tuned.get_params()["class_weight"] == "balanced"


def test_validation_threshold_multiplier_optimization_and_serving():
    from sklearn.metrics import f1_score

    from ml.northline import service
    from ml.northline.train import apply_class_multipliers, fit_class_multipliers

    # Class 2 is slightly penalized below 0.50 in raw argmax despite true label 2.
    y_val = np.array([0, 0, 1, 1, 2, 2, 3, 3])
    proba = np.array(
        [
            [0.8, 0.1, 0.05, 0.05],
            [0.7, 0.2, 0.05, 0.05],
            [0.1, 0.7, 0.1, 0.1],
            [0.1, 0.6, 0.2, 0.1],
            [0.1, 0.45, 0.35, 0.1],
            [0.1, 0.42, 0.38, 0.1],
            [0.05, 0.05, 0.1, 0.8],
            [0.05, 0.05, 0.2, 0.7],
        ]
    )
    raw_f1 = f1_score(y_val, proba.argmax(axis=1), average="macro")
    multipliers, baseline, tuned = fit_class_multipliers(y_val, proba)
    assert baseline == pytest.approx(raw_f1)
    assert tuned > baseline
    assert apply_class_multipliers(proba, multipliers)[4] == 2

    class _DummyModel:
        classes_ = np.array([0, 1, 2, 3])

        def predict(self, x):
            return np.argmax(self.predict_proba(x), axis=1)

        def predict_proba(self, x):
            return np.array([[0.1, 0.45, 0.35, 0.1]] * len(x))

    class _IdentityTF:
        def transform(self, x):
            return np.zeros((len(x), 1))

    row = pd.DataFrame([{"x": 1.0}])
    bundle = {
        "model": _DummyModel(),
        "preprocessor": _IdentityTF(),
        "features": ["x"],
        "champion": "dummy",
        "target": "congestion_level",
        "class_multipliers": multipliers,
    }
    pred, _ = service.evaluate_row(row, bundle)
    assert int(pred) == 2


def test_calibrated_svm_platt_and_risk_threshold(northline_source):
    from ml.northline import service
    from ml.northline.train import (
        CalibratedLinearSVC,
        PlattRiskCalibrator,
        candidates,
        select_risk_threshold,
    )

    rng = np.random.default_rng(7)
    x = rng.normal(size=(120, 4))
    y = (x[:, 0] + 0.5 * x[:, 1] > 1.3).astype(int)
    svm = CalibratedLinearSVC(C=0.05, class_weight="balanced", random_state=42).fit(x, y)
    probs = svm.predict_proba(x)[:, 1]
    assert np.all((probs >= 0) & (probs <= 1))
    cal = PlattRiskCalibrator().fit(y, probs)
    calibrated = cal.predict_proba(probs)
    assert np.all((calibrated >= 0) & (calibrated <= 1))
    thresh = select_risk_threshold(y, calibrated)
    assert 0.01 <= thresh <= 0.99
    assert "linear_svm_calibrated" in candidates(True, include_xgboost=False, risk=True)

    data, _, _ = prepare(northline_source)
    frame, features = build_features(data, 30)
    assert {
        "accident_count_mean_48",
        "speed_anomaly_z",
        "corridor_accident_rate",
        "target_yesterday_vc",
        "target_lastweek_vc",
        "diurnal_vc_ramp",
        "expected_vc_from_ramp",
    } <= set(features)

    class _DummyRisk:
        classes_ = np.array([0, 1])

        def predict(self, arr):
            return np.zeros(len(arr), dtype=int)

        def predict_proba(self, arr):
            return np.array([[0.25, 0.75]] * len(arr))

    class _IdTF:
        def transform(self, arr):
            return np.zeros((len(arr), 1))

    served, _ = service.evaluate_row(
        pd.DataFrame([{"x": 1.0}]),
        {
            "model": _DummyRisk(),
            "preprocessor": _IdTF(),
            "features": ["x"],
            "champion": "dummy",
            "target": "accident_risk",
            "probability_calibrator": cal,
        },
    )
    assert 0.0 <= served <= 1.0
    assert served == pytest.approx(float(cal.predict_proba([0.75])[0]))
    assert PlattRiskCalibrator.__module__ == "ml.northline.estimators"
    assert CalibratedLinearSVC.__module__ == "ml.northline.estimators"


def test_future_values_do_not_change_issue_features(northline_source):
    data, _, _ = prepare(northline_source)
    before, features = build_features(data, 60)
    # First row's traffic window ends at 00:30; later measurements are not yet available.
    data.loc[1:20, ["traffic_volume", "avg_speed", "occupancy"]] = 999
    after, _ = build_features(data, 60)
    pd.testing.assert_series_equal(before.loc[0, features], after.loc[0, features])


def test_duplicate_weather_join_fails_closed(northline_source):
    path = northline_source / "weather_observations.csv"
    weather = pd.read_csv(path)
    pd.concat([weather, weather.iloc[[0]]]).to_csv(path, index=False)
    with pytest.raises(ValueError, match="duplicate weather"):
        prepare(northline_source)


def test_api_horizon_query_parsing_and_unavailable_state(monkeypatch):
    from fastapi.testclient import TestClient

    from api.main import app
    from ml.northline import service

    monkeypatch.setattr(
        service,
        "forecast",
        lambda road, horizon, issue: {"road_id": road, "horizon": int(horizon), "issue": issue},
    )
    client = TestClient(app)
    for horizon in (30, 60, 90, 120):
        response = client.get(
            "/api/v1/northline/forecast",
            params={"road_id": "NL-001", "horizon": horizon, "issue_time": "2025-05-31T20:00:00"},
        )
        assert response.status_code == 200
        assert response.json()["horizon"] == horizon
    assert client.get("/api/v1/northline/forecast?road_id=NL-001&horizon=1").status_code == 422

    def absent():
        raise FileNotFoundError("private path must not be returned")

    monkeypatch.setattr(service, "summary", absent)
    response = client.get("/api/v1/northline/summary")
    assert response.status_code == 503
    assert "private path" not in response.text


def test_numpy_gradient_descent_learns_linear_relationship():
    from ml.northline.train import LinearGradientDescent

    x = np.linspace(-1, 1, 100).reshape(-1, 1)
    y = x[:, 0] * 3 + 7
    model = LinearGradientDescent(epochs=500, learning_rate=0.05).fit(x, y)
    assert np.max(np.abs(model.predict(x) - y)) < 0.001
    assert model.loss_curve_[-1] < model.loss_curve_[0]


def test_cv_folds_do_not_cross_availability_boundaries(northline_source):
    from ml.northline.tuning import purged_folds

    data, _, _ = prepare(northline_source)
    frame, _ = build_features(data, 120)
    partitions, _ = split_partitions(frame)
    for train, validation in purged_folds(frame, partitions["train"]):
        assert set(train).issubset(set(partitions["train"]))
        assert set(validation).issubset(set(partitions["train"]))
        assert (
            frame.loc[train, "target_available_time"].max()
            < frame.loc[validation, "issue_time"].min()
        )


def test_recurrent_shapes_and_no_future_window_values():
    import importlib.util

    if importlib.util.find_spec("torch") is None:
        pytest.skip("torch is optional and not installed")
    from ml.northline.sequence import RecurrentForecaster, WindowDataset

    torch = pytest.importorskip("torch")
    torch.set_num_threads(1)

    x = np.arange(60, dtype=np.float32).reshape(20, 3)
    y = np.arange(20, dtype=np.float32)
    dataset = WindowDataset(x, y, np.array([[0, 1, 2], [4, 5, 6]]))
    batch, label = dataset[1]
    assert label == 6
    assert np.array_equal(batch, x[4:7])
    for kind in ("lstm", "gru", "bilstm"):
        network = RecurrentForecaster(3, kind)
        assert network(torch.zeros(2, 3, 3)).shape == (2,)
        deep = RecurrentForecaster(3, kind, hidden_size=12, num_layers=2)
        assert deep(torch.zeros(2, 5, 3)).shape == (2,)


def test_sequence_preprocess_applies_minmax_on_bounded_features(northline_source):
    import importlib.util

    if importlib.util.find_spec("torch") is None:
        pytest.skip("torch is optional and not installed")
    from ml.northline.sequence import sequence_preprocess

    data, _, _ = prepare(northline_source)
    frame, features = build_features(data, 30)
    parts, _ = split_partitions(frame)
    tf = sequence_preprocess(features)
    tf.fit(frame.loc[parts["train"], features])
    transformed = tf.transform(frame.loc[parts["train"], features])
    names = tf.get_feature_names_out()
    bounded_mask = [n.startswith("bounded__") for n in names]
    assert any(bounded_mask)
    bounded_vals = transformed[:, bounded_mask]
    assert np.all((bounded_vals >= -1e-6) & (bounded_vals <= 1.0 + 1e-6))


def test_tcn_is_strictly_causal_and_multitask_emits_dual_heads():
    import importlib.util

    if importlib.util.find_spec("torch") is None:
        pytest.skip("torch is optional and not installed")
    from ml.northline.sequence import MultiTaskRecurrentForecaster, TemporalConvNet

    torch = pytest.importorskip("torch")
    torch.set_num_threads(1)

    tcn = TemporalConvNet(input_size=4, hidden_size=8, num_layers=2).eval()
    seq_a = torch.randn(2, 10, 4)
    seq_b = seq_a.clone()
    seq_b[:, 6:, :] += 100.0  # Perturb strictly future steps after index 5.
    with torch.no_grad():
        out_a = tcn.forward_sequence(seq_a)
        out_b = tcn.forward_sequence(seq_b)
    assert out_a.shape == (2, 10)
    assert tcn(seq_a).shape == (2,)
    assert torch.allclose(out_a[:, :6], out_b[:, :6], atol=1e-5)

    mtl = MultiTaskRecurrentForecaster(input_size=4, hidden_size=8, num_layers=1)
    vol, logits = mtl(seq_a)
    assert vol.shape == (2,)
    assert logits.shape == (2, 4)


def test_convergence_summary_tracks_best_epoch_and_early_stop():
    import importlib.util

    if importlib.util.find_spec("torch") is None:
        pytest.skip("torch is optional and not installed")
    from ml.northline.sequence import convergence_summary

    curve = [
        {"epoch": 1, "training_mse_scaled": 0.9, "validation_mse_scaled": 0.85},
        {"epoch": 2, "training_mse_scaled": 0.6, "validation_mse_scaled": 0.55},
        {"epoch": 3, "training_mse_scaled": 0.4, "validation_mse_scaled": 0.61},
    ]
    summary = convergence_summary(curve, max_epochs=10)
    assert summary["epochs_run"] == 3
    assert summary["best_epoch"] == 2
    assert summary["min_val_loss"] == pytest.approx(0.55)
    assert summary["generalization_gap"] == pytest.approx(0.06)
    assert summary["early_stopped"] is True


def test_config_yaml_loading_overrides_and_validation(tmp_path):
    from ml.northline.config import load_config

    cfg = load_config()
    assert cfg["horizons_minutes"] == [30, 60, 90, 120]
    assert cfg["splits"]["train_end"] == pytest.approx(0.7)

    custom = tmp_path / "custom.yaml"
    custom.write_text("seed: 99\nsequence:\n  epochs: 5\n")
    loaded = load_config(custom)
    assert loaded["seed"] == 99
    assert loaded["sequence"]["epochs"] == 5

    bad = tmp_path / "bad.yaml"
    bad.write_text("splits:\n  train_end: 0.9\n  validation_end: 0.8\n  calibration_end: 0.85\n")
    with pytest.raises(ValueError, match="splits"):
        load_config(bad)


def test_training_control_requires_owner_configuration(monkeypatch):
    from ml.northline import jobs

    monkeypatch.delenv("FLOWCAST_LOCAL_TRAINING_SOURCE", raising=False)
    assert not jobs.status()["configured"]
    with pytest.raises(ValueError, match="disabled"):
        jobs.start()


def test_northline_api_secondary_routes_and_upload_guards(monkeypatch, northline_source):
    from fastapi.testclient import TestClient

    from api.main import app
    from ml.northline import service

    monkeypatch.setattr(service, "forecast", lambda *args, **kwargs: {
        "analysis_context": {"model_family": "classical"},
        "analysis_capabilities": {"explanation": True, "monitoring": True},
    })
    monkeypatch.setattr(service, "evaluation", lambda horizon: {"horizon_minutes": int(horizon)})
    monkeypatch.setattr(
        service,
        "explanation",
        lambda road, horizon, issue: {"road_id": road, "horizon_minutes": int(horizon)},
    )
    monkeypatch.setattr(
        service,
        "monitoring",
        lambda road, horizon, as_of: {"road_id": road, "status": "insufficient_data"},
    )
    client = TestClient(app)
    assert client.get("/api/v1/northline/evaluation?horizon=60").json()["horizon_minutes"] == 60
    assert (
        client.get(
            "/api/v1/northline/explanation?road_id=NL-001&horizon=90&issue_time=2025-05-31T20:00:00"
        ).status_code
        == 200
    )
    assert (
        client.get(
            "/api/v1/northline/monitoring?road_id=NL-001&horizon=30"
            "&as_of=2025-05-31T20:15:00&issue_time=2025-05-31T20:00:00"
        ).json()["status"]
        == "insufficient_data"
    )
    assert (
        client.get(
            "/api/v1/northline/scenario?road_id=NL-001&issue_time=2025-05-31T20:00:00"
            "&horizon=30&temperature=20&rainfall=999&visibility=1000"
        ).status_code
        == 422
    )
    data, _, _ = prepare(northline_source)
    monkeypatch.setattr(
        service,
        "summary",
        lambda: {"segments": [{"road_id": "NL001", "road_name": "NL001"}]},
    )
    with pytest.raises(ValueError, match="Only trained Northline segments"):
        service.forecast_uploaded(data, "UNKNOWN", 30)


def test_real_northline_artifacts():
    import os

    from ml.northline import service

    if os.getenv("FLOWCAST_VERIFY_NORTHLINE") != "true":
        pytest.skip("Opt-in Northline artifact verification")
    for horizon in (30, 60, 90, 120):
        result = service.forecast("NL-001", horizon)
        identity = result["identity"]
        assert pd.Timestamp(identity["target_time"]) - pd.Timestamp(identity["issue_time"]) == (
            pd.Timedelta(minutes=horizon)
        )
        assert set(result["targets"]) == {
            "traffic_volume",
            "avg_speed",
            "travel_time",
            "congestion_level",
            "accident_risk",
        }
        assert 0 <= result["targets"]["accident_risk"]["forecast"] <= 1
        for target, value in result["targets"].items():
            assert value["model_version"] == f"northline-1-h{horizon}"
            if target in ("traffic_volume", "avg_speed", "travel_time"):
                assert len(value["prediction_intervals"]) == 3
        assert service.global_importance(horizon)["available"]
        assert len(service.global_importance(horizon)["items"]) == 15
        evaluation = service.evaluation(horizon)
        for item in evaluation["targets"].values():
            assert len(item["segments"]) == 25
            assert (
                len({value["test"]["sample_count"] for value in item["candidates"].values()}) == 1
            )


def test_causal_imputation_iqr_capping_and_treatment_evaluation(northline_source):
    from ml.northline.data import (
        apply_causal_imputation,
        apply_iqr_bounds,
        evaluate_cleaning_treatments,
        fit_iqr_bounds,
    )

    data, _, _ = prepare(northline_source)
    # Inject a 2-step gap and a 4-step gap in NL001 so limit=2 fills only short gaps causally.
    nl1 = data.index[data["road_id"] == "NL001"].to_numpy()
    orig_val = float(data.loc[nl1[9], "traffic_volume"])
    data.loc[nl1[10], "traffic_volume"] = np.nan
    data.loc[nl1[11], "traffic_volume"] = np.nan
    for idx in nl1[20:24]:
        data.loc[idx, "traffic_volume"] = np.nan

    imputed, stats = apply_causal_imputation(data, columns=("traffic_volume",), max_gap_windows=2)
    assert imputed.loc[nl1[10], "traffic_volume"] == orig_val
    assert imputed.loc[nl1[11], "traffic_volume"] == orig_val
    assert imputed.loc[nl1[10], "traffic_volume_imputed_flag"] == 1
    assert pd.isna(imputed.loc[nl1[22], "traffic_volume"])
    assert pd.isna(imputed.loc[nl1[23], "traffic_volume"])
    assert stats["traffic_volume"]["imputed_cells"] == 4

    # Feature-only causal imputation & training IQR caps never modify ground-truth targets.
    train_subset = data.iloc[:150].copy()
    bounds = fit_iqr_bounds(train_subset, columns=("traffic_volume",), multiplier=1.5)
    capped, cap_counts = apply_iqr_bounds(data, bounds)
    assert cap_counts["traffic_volume"] > 0
    assert capped["traffic_volume"].max() <= bounds["traffic_volume"][1]

    raw_features, _ = build_features(data, 30, causal_ffill_windows=0)
    imp_features, _ = build_features(data, 30, causal_ffill_windows=2, iqr_bounds=bounds)
    missing_targets = raw_features["target_traffic_volume"].isna()
    assert pd.isna(imp_features.loc[missing_targets, "target_traffic_volume"]).all()
    assert not pd.isna(imp_features["traffic_volume_lag_0"].iloc[nl1[10]])

    ablation = evaluate_cleaning_treatments(data, horizon_minutes=30)
    assert ablation["targets_imputed"] is False
    assert ablation["evaluation_split"] == "validation"
    assert set(ablation["variants"]) >= {
        "raw_missing_indicators",
        "iqr_capped_features",
    }
    assert ablation["recommended_mode"] in ablation["variants"]


def test_generate_data_quality_report(northline_source, tmp_path):
    from ml.northline.report import generate_data_quality_report

    path = northline_source / "traffic_sensor_log.csv"
    data = pd.read_csv(path)
    data.loc[0, "traffic_volume"] = -5
    data.to_csv(path, index=False)
    frame, quality, rejected = prepare(northline_source)
    out_dir = tmp_path / "processed"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "quality.json").write_text(json.dumps(quality))
    rejected.to_csv(out_dir / "rejected.csv", index=False)
    report_path = generate_data_quality_report(
        data_dir=out_dir, output_path=tmp_path / "NORTHLINE_DATA_QUALITY.md"
    )
    content = report_path.read_text()
    assert "# Northline Data Quality Report" in content
    assert "Before vs After Missing Values" in content
    assert "invalid traffic_volume" in content
    assert "Alignment Rules & Unresolved Limitations" in content


def test_generate_multi_horizon_error_analysis(tmp_path):
    from ml.northline import HORIZONS_MINUTES
    from ml.northline.report import generate_error_analysis

    artifacts = tmp_path / "artifacts"
    observations = pd.DataFrame(
        {"road_id": ["NL-001"], "timestamp": ["2025-05-20 08:00:00"], "weather_condition": ["rain"]}
    )
    observations_path = tmp_path / "observations.csv"
    observations.to_csv(observations_path, index=False)
    for horizon in HORIZONS_MINUTES:
        directory = artifacts / f"h{horizon}"
        directory.mkdir(parents=True)
        pd.DataFrame(
            {
                "road_id": ["NL-001", "NL-001"],
                "issue_time": ["2025-05-20 07:00:00", "2025-05-20 07:00:00"],
                "target_time": ["2025-05-20 08:00:00", "2025-05-20 08:00:00"],
                "target": ["traffic_volume", "accident_risk"],
                "observed": [100, 1],
                "forecast": [90, 0.2],
            }
        ).to_csv(directory / "test_predictions.csv", index=False)
        report = {
            "targets": {
                "traffic_volume": {
                    "intervals": {
                        "0.8": {"coverage": 0.8, "mean_width": 20, "calibration_count": 40},
                        "0.9": {"coverage": 0.88, "mean_width": 30, "calibration_count": 40},
                        "0.95": {"coverage": 0.94, "mean_width": 40, "calibration_count": 40},
                    }
                },
                "congestion_level": {
                    "champion": "tree",
                    "candidates": {
                        "tree": {"test": {"macro_f1": 0.7, "confusion_matrix": [[1, 0], [0, 1]]}}
                    },
                },
                "accident_risk": {
                    "champion": "logistic",
                    "threshold_tuning": {"operating_threshold": 0.1},
                    "candidates": {
                        "logistic": {
                            "test": {
                                "positive_precision": 0.2,
                                "positive_recall": 0.3,
                                "positive_f1": 0.24,
                                "roc_auc": 0.6,
                                "pr_auc": 0.1,
                            }
                        }
                    },
                },
            }
        }
        (directory / "evaluation.json").write_text(json.dumps(report))
    output = generate_error_analysis(
        artifacts, observations_path, tmp_path / "NORTHLINE_ERROR_ANALYSIS.md"
    )
    content = output.read_text()
    assert all(f"## {horizon} minutes" in content for horizon in HORIZONS_MINUTES)
    assert "Prediction interval calibration" in content
    assert "positive precision/recall/F1" in content
    assert all(
        (artifacts / "figures" / f"h{horizon}-residuals.png").is_file()
        for horizon in HORIZONS_MINUTES
    )


def test_read_only_analytics_and_formula_safe_export(monkeypatch):
    from ml.northline import service

    data = pd.DataFrame(
        {
            "road_id": ["NL-001", "NL-002", "NL-001"],
            "road_name": ["=unsafe", "Second", "=unsafe"],
            "timestamp": ["2025-05-20 08:00", "2025-05-20 08:00", "2025-05-20 08:30"],
            "traffic_volume": [100, 200, 120],
            "avg_speed": [50, 40, 48],
            "occupancy": [10, 20, 12],
            "congestion_level": ["Free-flow", "Moderate", "Free-flow"],
            "travel_time": [2, 3, 2.1],
            "accident_count": [0, 1, 0],
            "weather_condition": ["rain", "rain", "clear"],
            "temperature": [20, 20, 21],
            "rainfall": [1, 1, 0],
            "visibility": [900, 900, 2000],
            "public_holiday": [0, 0, 0],
            "event_flag": [0, 0, 0],
            "roadwork_flag": [0, 1, 0],
            "observed_window": [True, True, True],
        }
    )
    monkeypatch.setattr(service, "observations", lambda: data)
    heatmap = service.heatmap("2025-05-20 08:00", "2025-05-20 08:30")
    assert len(heatmap["rows"]) == 3
    assert isinstance(heatmap["rows"][0]["timestamp"], str)
    assert heatmap["class_order"] == ["Free-flow", "Moderate", "Heavy", "Severe"]
    comparison = service.comparison("2025-05-20", "2025-05-20 23:59")
    assert len(comparison["rows"]) == 2
    assert service.weather_analysis()["interpretation"].endswith("not causal")
    exported = service.export_csv(["NL-001"], "2025-05-20", "2025-05-20 23:59")
    assert "'=unsafe" in exported
    assert "NL-002" not in exported
    with pytest.raises(ValueError, match="Unknown road"):
        service.export_csv(["NL-999"])
    with pytest.raises(ValueError, match="31 days"):
        service.export_csv([], "2025-01-01", "2025-05-01")


def test_northline_analytics_api_contracts(monkeypatch):
    from fastapi.testclient import TestClient

    from api.main import app
    from ml.northline import service

    monkeypatch.setattr(service, "heatmap", lambda start, end: {"rows": [], "start": start})
    monkeypatch.setattr(service, "comparison", lambda start, end: {"rows": []})
    monkeypatch.setattr(service, "weather_analysis", lambda start, end: {"rows": []})
    monkeypatch.setattr(service, "sequences", lambda horizon: {"horizon_minutes": int(horizon)})
    monkeypatch.setattr(service, "export_csv", lambda roads, start, end: "road_id\n'=formula\n")
    client = TestClient(app)
    assert client.get("/api/v1/northline/heatmap?start=2025-05-01").status_code == 200
    assert client.get("/api/v1/northline/comparison").json() == {"rows": []}
    assert client.get("/api/v1/northline/weather-analysis").status_code == 200
    assert client.get("/api/v1/northline/sequences?horizon=120").json()["horizon_minutes"] == 120
    response = client.get("/api/v1/northline/export.csv?road_id=NL-001")
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    assert "'=formula" in response.text


def test_reproduction_pipeline_orchestrates_isolated_training(monkeypatch, tmp_path):
    from ml.northline import pipeline

    processed = tmp_path / "processed"
    source = tmp_path / "source"
    source.mkdir()
    frame = pd.DataFrame({"road_id": ["NL-001"], "timestamp": ["2025-01-01"]})
    rejected = pd.DataFrame({"reason": ["invalid"]})
    calls = []
    generated = []
    monkeypatch.setattr(pipeline, "DATA", processed)
    monkeypatch.setattr(pipeline, "prepare", lambda path: (frame, {"rows": 1}, rejected))
    monkeypatch.setattr(
        pipeline,
        "evaluate_cleaning_treatments",
        lambda _frame: {"recommended_mode": "raw"},
    )
    monkeypatch.setattr(
        pipeline.subprocess,
        "run",
        lambda command, check: calls.append((command, check)),
    )
    monkeypatch.setattr(pipeline, "generate", lambda: generated.append(True))
    pipeline.run(source, epochs=4)
    assert (processed / "observations.csv").is_file()
    assert (processed / "rejected.csv").is_file()
    assert json.loads((processed / "quality.json").read_text()) == {
        "rows": 1,
        "causal_treatment_ablation": {"recommended_mode": "raw"},
    }
    assert [call[0][2] for call in calls] == [
        "ml.northline.train",
        "ml.northline.sequence",
    ]
    assert calls[1][0][-2:] == ["--epochs", "4"]
    assert all(check for _, check in calls)
    assert generated == [True]
    with pytest.raises(ValueError, match="at least 1"):
        pipeline.run(source, epochs=0)


def test_weather_scenario_recomputes_derived_interactions_and_csv_sanitization():
    from ml.northline import service

    row = pd.DataFrame(
        [
            {
                "rainfall": 0.0,
                "visibility": 10000.0,
                "temperature": 22.0,
                "weather_condition": "clear",
                "rain_flag": 0.0,
                "low_visibility": 0.0,
                "volume_capacity_ratio": 0.75,
                "share_hcv": 0.12,
                "peak_period": 1.0,
                "rain_x_vc": 0.0,
                "rain_x_hcv": 0.0,
                "low_vis_x_peak": 0.0,
            }
        ]
    )
    updated = service._apply_weather_overrides(
        row, {"rainfall": 15.0, "visibility": 400.0, "temperature": 16.0}
    )
    assert updated.iloc[0]["rain_flag"] == 1.0
    assert updated.iloc[0]["low_visibility"] == 1.0
    assert updated.iloc[0]["rain_x_vc"] == pytest.approx(0.75)
    assert updated.iloc[0]["rain_x_hcv"] == pytest.approx(0.12)
    assert updated.iloc[0]["low_vis_x_peak"] == 1.0
    assert updated.iloc[0]["weather_condition"] == "rain"

    cleared = service._apply_weather_overrides(updated, {"rainfall": 0.0, "visibility": 8000.0})
    assert cleared.iloc[0]["rain_x_vc"] == 0.0
    assert cleared.iloc[0]["low_vis_x_peak"] == 0.0
    assert cleared.iloc[0]["weather_condition"] == "clear"

    safe = service.sanitize_csv_frame(pd.DataFrame({"road_name": ["=SUM(A1)", "Normal"]}))
    assert safe["road_name"].tolist() == ["'=SUM(A1)", "Normal"]


def test_phase3_estimators_convergence_and_sequence_batch_loader(northline_source, tmp_path):
    import importlib.util
    import warnings

    from sklearn.exceptions import ConvergenceWarning

    from ml.northline import service
    from ml.northline.estimators import (
        OrdinalClassifier,
        UndersampledBaggingClassifier,
        VCBinnedClassifier,
    )
    from ml.northline.features import fit_causal_features
    from ml.northline.train import candidates, preprocess

    data, _, _ = prepare(northline_source)
    frame, features = fit_causal_features(data, 30)
    assert {
        "lastweek_vc_ramp",
        "expected_vc_from_week_ramp",
        "diurnal_vc_avg",
        "diurnal_expected_avg_ramp",
        "speed_vc_ratio",
        "severe_vc_lag0",
        "rainfall_mean_4",
        "visibility_min_4",
        "vc_x_rainfall",
    } <= set(features)

    row = pd.DataFrame(
        [
            {
                "rainfall": 0.0,
                "visibility": 5000.0,
                "temperature": 21.0,
                "weather_condition": "clear",
                "rain_flag": 0.0,
                "low_visibility": 0.0,
                "volume_capacity_ratio": 0.8,
                "share_hcv": 0.1,
                "peak_period": 1.0,
                "rain_x_vc": 0.0,
                "rain_x_hcv": 0.0,
                "low_vis_x_peak": 0.0,
                "vc_x_rainfall": 0.0,
            }
        ]
    )
    overridden = service._apply_weather_overrides(row, {"rainfall": 4.5})
    assert overridden.iloc[0]["vc_x_rainfall"] == pytest.approx(3.6)

    parts, _ = split_partitions(frame)
    tf = preprocess(features)
    x_tr = tf.fit_transform(frame.loc[parts["train"], features])
    rng = np.random.default_rng(7)
    y_cong = rng.choice([0, 1, 2, 3], size=len(x_tr), p=[0.5, 0.25, 0.15, 0.10])
    y_vc = rng.uniform(0.2, 1.2, size=len(x_tr))
    y_risk = (rng.random(len(x_tr)) < 0.05).astype(int)
    if y_risk.sum() < 2:
        y_risk[:2] = 1

    cand_cong = candidates(True, include_xgboost=False, congestion=True)
    cand_risk = candidates(True, include_xgboost=False, risk=True)
    with warnings.catch_warnings():
        warnings.simplefilter("error", ConvergenceWarning)
        cand_cong["logistic"].fit(x_tr, y_cong)
        cand_cong["logistic_balanced"].fit(x_tr, y_cong)
        cand_risk["logistic_balanced"].fit(x_tr, y_risk)

    ord_clf = OrdinalClassifier(max_iter=20).fit(x_tr, y_cong)
    ord_prob = ord_clf.predict_proba(x_tr[:10])
    assert ord_prob.shape == (10, 4)
    np.testing.assert_allclose(ord_prob.sum(axis=1), 1.0, atol=1e-6)

    vc_clf = VCBinnedClassifier(max_iter=20).fit(x_tr, y_cong, vc_target=y_vc)
    vc_prob = vc_clf.predict_proba(x_tr[:10])
    assert vc_prob.shape == (10, 4)
    np.testing.assert_allclose(vc_prob.sum(axis=1), 1.0, atol=1e-6)

    bag_clf = UndersampledBaggingClassifier(n_bags=3, neg_ratio=2, max_iter=15).fit(x_tr, y_risk)
    bag_prob = bag_clf.predict_proba(x_tr[:10])
    assert bag_prob.shape == (10, 2)
    np.testing.assert_allclose(bag_prob.sum(axis=1), 1.0, atol=1e-6)

    if importlib.util.find_spec("torch") is not None:
        from ml.northline.sequence import train_sequences

        long_times = pd.date_range("2025-01-01", periods=600, freq="30min")
        long_rows = [
            {
                "road_id": road,
                "road_name": road,
                "latitude": 28.6,
                "longitude": 77.2,
                "weather_station_id": "WS-NORTH",
                "road_capacity": 1000,
                "date": str(ts.date()),
                "time": ts.strftime("%H:%M"),
                "traffic_volume": 100.0 + (idx % 48) * 10.0,
                "avg_speed": 45.0,
                "occupancy": 25.0,
                "congestion_level": None,
                "travel_time": 4.0,
                "accident_count": 0,
                "vehicle_type_dist": json.dumps({"2W": 0.4, "Car": 0.4, "LCV": 0.1, "HCV": 0.1}),
            }
            for road in ("NL001", "NL002")
            for idx, ts in enumerate(long_times)
        ]
        long_dir = tmp_path / "long_src"
        long_dir.mkdir()
        pd.DataFrame(long_rows).to_csv(long_dir / "traffic_sensor_log.csv", index=False)
        w_times = pd.date_range(long_times.min(), long_times.max(), freq="h")
        pd.DataFrame(
            {
                "station_id": "WS-NORTH",
                "date": w_times.strftime("%d/%m/%Y"),
                "time": w_times.strftime("%H:%M"),
                "weather_condition": "clear",
                "temperature": 22.0,
                "rainfall": 0.0,
                "visibility": 5000.0,
            }
        ).to_csv(long_dir / "weather_observations.csv", index=False)
        pd.DataFrame(
            {
                "date": pd.date_range(long_times.min().date(), long_times.max().date()).strftime(
                    "%Y-%m-%d"
                ),
                "public_holiday": 0,
                "event_flag": 0,
                "roadwork_flag": 0,
            }
        ).to_csv(long_dir / "calendar_events.csv", index=False)
        long_data, _, _ = prepare(long_dir)
        seq_report = train_sequences(long_data, 30, tmp_path / "seq", epochs=2, lengths=(8,))
        assert set(seq_report["models"]) == {"lstm", "gru", "bilstm", "multitask_lstm", "tcn"}
        assert seq_report["models"]["tcn"]["scores"]["test"]["rmse"] >= 0
