"""Regression tests for CQR intervals, sequence serving, anomaly triage, and ingestion."""

from __future__ import annotations

import importlib
import importlib.util
import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from api import main as api_main
from ml.anomaly import ANOMALY_FEATURES, fit_anomaly_detector, score_anomalies
from ml.benchmark import candidate_models
from ml.ingestion import (
    LiveEvaluationStore,
    compute_congestion_score,
    normalize_open_meteo_hourly,
    parse_mndot_stat_sample_xml,
    parse_tomtom_flow_segment,
)
from ml.intervals import (
    calibrate_cqr_intervals,
    forecast_intervals,
    predict_quantile_bounds,
    train_quantile_models,
)
from ml.northline import service as northline_service
from ml.northline.graph import build_proximity_adjacency, build_st_graph_net


def test_cqr_quantile_intervals_are_ordered_and_adaptive() -> None:
    rng = np.random.default_rng(42)
    n = 600
    is_peak = np.tile([0.0] * 12 + [1.0] * 12, n // 24)
    temp = rng.normal(282.0, 5.0, size=n)
    noise = np.where(is_peak > 0.5, rng.normal(0.0, 420.0, size=n), rng.normal(0.0, 40.0, size=n))
    volume = np.maximum(0.0, 1200.0 + 2200.0 * is_peak + noise)
    features = pd.DataFrame({"is_peak": is_peak, "temp": temp})
    target = pd.Series(volume, name="target")

    train_x, cal_x, test_x = features.iloc[:360], features.iloc[360:480], features.iloc[480:]
    train_y, cal_y, test_y = target.iloc[:360], target.iloc[360:480], target.iloc[480:]

    q_models = train_quantile_models(train_x, train_y)
    cal_q = predict_quantile_bounds(q_models, cal_x)
    test_q = predict_quantile_bounds(q_models, test_x)
    cqr = calibrate_cqr_intervals(cal_y, cal_q, test_y, test_q)

    assert set(cqr) == {"80", "90", "95"}
    assert cqr["90"]["test_coverage"] >= 75.0

    quiet_band = forecast_intervals(
        1200.0,
        {"90": {"level": 0.90, "quantile": 200.0}},
        feature_row={"is_peak": 0.0, "temp": 282.0},
        quantile_models=q_models,
        cqr_calibration=cqr,
        feature_columns=["is_peak", "temp"],
    )
    peak_band = forecast_intervals(
        3400.0,
        {"90": {"level": 0.90, "quantile": 200.0}},
        feature_row={"is_peak": 1.0, "temp": 282.0},
        quantile_models=q_models,
        cqr_calibration=cqr,
        feature_columns=["is_peak", "temp"],
    )
    q90 = quiet_band["90"]
    assert 0.0 <= q90["lower"] <= q90["median"] <= q90["upper"]
    peak_width = peak_band["90"]["upper"] - peak_band["90"]["lower"]
    quiet_width = quiet_band["90"]["upper"] - quiet_band["90"]["lower"]
    assert peak_width > quiet_width


def test_legacy_forecast_intervals_fallback_works_without_quantile_models() -> None:
    bands = forecast_intervals(500.0, {"90": {"level": 0.90, "quantile": 125.0}})
    assert bands == {"90": {"level": 0.90, "lower": 375.0, "upper": 625.0}}


def test_optional_challenger_models_handle_missing_or_present_packages(monkeypatch) -> None:
    base = candidate_models(include_optional=False)
    assert set(base) == {"linear_regression", "ridge", "random_forest", "gradient_boosting"}

    fake_lgb = SimpleNamespace(LGBMRegressor=lambda **kwargs: ("fake_lgb", kwargs))
    monkeypatch.setattr(
        importlib.util,
        "find_spec",
        lambda name: object() if name == "lightgbm" else None,
    )
    real_import_module = importlib.import_module

    def fake_import_module(name, package=None):
        if name == "lightgbm":
            return fake_lgb
        return real_import_module(name, package)

    monkeypatch.setattr(importlib, "import_module", fake_import_module)
    with_opt = candidate_models(include_optional=True)
    assert with_opt["lightgbm"][0] == "fake_lgb"


def test_anomaly_scoring_flags_sudden_volume_drop() -> None:
    train = pd.DataFrame(
        {
            "volume_now": [2000.0] * 40,
            "volume_lag_24h": [2000.0] * 40,
            "volume_lag_168h": [2000.0] * 40,
            "rain_1h": [0.0] * 40,
            "snow_1h": [0.0] * 40,
        }
    )
    detector = fit_anomaly_detector(train)
    drop_row = pd.DataFrame(
        {
            "volume_now": [700.0],
            "volume_lag_24h": [2000.0],
            "volume_lag_168h": [2000.0],
            "rain_1h": [0.0],
            "snow_1h": [0.0],
            "volume_mean_24h": [2000.0],
            "volume_mean_6h": [1900.0],
        }
    )
    scored = score_anomalies(
        detector,
        drop_row[ANOMALY_FEATURES + ["volume_mean_24h", "volume_mean_6h"]],
        volume_scale=1000.0,
    )[0]
    assert scored["is_anomaly"] is True
    assert "sudden_drop" in scored["method"]
    assert scored["step_change_pct"] <= -45.0


def test_northline_sequence_serving_falls_back_gracefully_and_detects_speed_drops(
    monkeypatch,
) -> None:
    obs = pd.DataFrame(
        [
            {
                "road_id": "NL-001",
                "road_name": "Northline Ave",
                "timestamp": "2025-05-31T10:00:00",
                "avg_speed": 60.0,
            },
            {
                "road_id": "NL-001",
                "road_name": "Northline Ave",
                "timestamp": "2025-05-31T10:30:00",
                "avg_speed": 58.0,
            },
            {
                "road_id": "NL-001",
                "road_name": "Northline Ave",
                "timestamp": "2025-05-31T11:00:00",
                "avg_speed": 30.0,
            },
        ]
    )
    monkeypatch.setattr(northline_service, "observations", lambda: obs)
    triage = northline_service.detect_segment_anomalies("NL-001", limit=5)
    assert len(triage["events"]) == 1
    assert triage["events"][0]["method"] == "speed_drop_changepoint"
    assert triage["events"][0]["speed_drop_pct"] >= 45.0

    # Verify graceful classical fallback when sequence weights/torch are unavailable.
    monkeypatch.setattr(
        northline_service,
        "artifact",
        lambda horizon, target: {
            "model": None,
            "champion": "persistence",
            "target": target,
            "version": f"northline-1-h{horizon}",
            "classification": target == "congestion_level",
            "interval_radii": {"0.9": 50.0},
            "boundaries": {"test_start": "2025-05-01T00:00:00"},
        },
    )
    row = pd.DataFrame(
        [
            {
                "road_id": "NL-001",
                "issue_time": pd.Timestamp("2025-05-31T10:00:00"),
                "target_time": pd.Timestamp("2025-05-31T10:30:00"),
                "target_available_time": pd.Timestamp("2025-05-31T11:00:00"),
                "persistence_traffic_volume": 400.0,
                "target_traffic_volume": 420.0,
                "persistence_avg_speed": 55.0,
                "target_avg_speed": 54.0,
                "persistence_travel_time": 2.0,
                "target_travel_time": 2.1,
                "persistence_congestion_level": "Low",
                "target_congestion_level": "Low",
                "persistence_accident_risk": 0.0,
                "target_accident_risk": 0.0,
            }
        ]
    )
    monkeypatch.setattr(
        northline_service,
        "sequence_forecast",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("PyTorch is unavailable")),
    )
    res = northline_service.forecast_from_row(row, 30, model_family="sequence")
    assert res["targets"]["traffic_volume"]["forecast"] == 400.0
    assert "PyTorch is unavailable" in res["sequence_fallback_reason"]


def test_open_meteo_normalization_and_anti_leakage_filter() -> None:
    payload = {
        "hourly": {
            "time": [
                "2026-12-08T09:00",
                "2026-12-08T10:00",
                "2026-12-08T11:00",
                "2026-12-09T18:00",
            ],
            "temperature_2m": [-5.0, 0.0, 2.5, 5.0],
            "rain": [0.0, 1.2, 0.0, 0.0],
            "snowfall": [0.0, 0.5, 0.0, 0.0],
            "cloud_cover": [40.0, 95.0, 120.0, 10.0],
            "wind_speed_10m": [12.0, 18.0, 8.0, 5.0],
        }
    }
    rows = normalize_open_meteo_hourly(
        payload, issued_at="2026-12-08T10:00", max_horizon_hours=24
    )
    assert len(rows) == 2
    assert rows[0]["horizon_hours"] == 0.0
    assert rows[0]["temp"] == pytest.approx(273.15)
    assert rows[0]["snow_1h"] == pytest.approx(5.0)
    assert rows[1]["clouds_all"] == 100.0


def test_mndot_tomtom_parsing_and_live_evaluation_store() -> None:
    xml_doc = (
        '<traffic_sample time_stamp="2026-12-08T11:55:00Z">'
        '<sample sensor="S101" flow="3120" speed="58.5" occ="14.2"/>'
        "</traffic_sample>"
    )
    mndot = parse_mndot_stat_sample_xml(
        xml_doc, received_at="2026-12-08T12:02:00Z", stale_after_seconds=300
    )
    assert mndot["is_stale"] is True
    assert mndot["feed_latency_seconds"] == 420.0
    assert mndot["samples"][0]["volume_veh_per_hour"] == 3120.0

    with pytest.raises(ValueError, match="Unsafe XML"):
        parse_mndot_stat_sample_xml("<!DOCTYPE foo><traffic_sample/>")

    score, tier = compute_congestion_score(28.0, 80.0)
    assert score == 0.65 and tier == "Heavy"
    tomtom = parse_tomtom_flow_segment(
        {
            "flowSegmentData": {
                "currentSpeed": 28,
                "freeFlowSpeed": 80,
                "currentTravelTime": 120,
                "freeFlowTravelTime": 42,
                "confidence": 0.96,
                "roadClosure": False,
            }
        }
    )
    assert tomtom["congestion_score"] == 0.65
    assert tomtom["volume_veh_per_hour"] is None

    store = LiveEvaluationStore()
    try:
        with pytest.raises(ValueError, match="strictly precede"):
            store.record_prediction(
                "2026-12-08T12:00:00Z", "2026-12-08T12:00:00Z", 1, "0.5.0-h1", 1000.0
            )
        store.record_prediction(
            "2026-12-08T10:00:00Z",
            "2026-12-08T11:00:00Z",
            1,
            "0.5.0-h1",
            1100.0,
            lower_bound=950.0,
            upper_bound=1250.0,
        )
        store.record_prediction(
            "2026-12-08T11:00:00Z",
            "2026-12-08T12:00:00Z",
            1,
            "0.5.0-h1",
            1400.0,
            lower_bound=1200.0,
            upper_bound=1600.0,
        )
        store.record_observation("2026-12-08T11:00:00Z", 1180.0, feed_latency_seconds=45.0)
        summary = store.evaluate_recent()
        assert json.loads(json.dumps(summary)) == {
            "matched_count": 1,
            "pending_count": 1,
            "mae": 80.0,
            "rmse": 80.0,
            "bias": -80.0,
            "interval_coverage_pct": 100.0,
            "latest_feed_latency_seconds": 45.0,
        }
    finally:
        store.close()


def test_live_feeds_endpoint_caches_and_handles_offline_failures(monkeypatch) -> None:
    from fastapi.testclient import TestClient

    api_main._LIVE_FEED_CACHE.update({"expires": 0.0, "value": None})
    monkeypatch.setattr(
        api_main,
        "fetch_open_meteo_forecast",
        lambda **kwargs: [
            {
                "source": "open-meteo",
                "issued_at": kwargs["issued_at"],
                "target_time": (
                    pd.Timestamp(kwargs["issued_at"]) + pd.Timedelta(hours=1)
                ).isoformat(),
                "horizon_hours": 1.0,
                "temp": 273.15,
                "temp_celsius": 0.0,
                "rain_1h": 0.0,
                "snow_1h": 0.0,
                "clouds_all": 25.0,
                "wind_speed_kmh": 10.0,
            }
        ],
    )
    client = TestClient(api_main.app)
    ok = client.get("/api/v1/system/live-feeds")
    assert ok.status_code == 200
    body = ok.json()
    assert body["weather_feed"]["status"] == "available"
    assert body["traffic_feed"]["live_connected"] is False

    api_main._LIVE_FEED_CACHE.update({"expires": 0.0, "value": None})

    def fail(**kwargs):
        raise OSError("network offline")

    monkeypatch.setattr(api_main, "fetch_open_meteo_forecast", fail)
    offline = client.get("/api/v1/system/live-feeds")
    assert offline.status_code == 200
    assert offline.json()["weather_feed"]["status"] == "unavailable"


def test_proximity_adjacency_and_spatiotemporal_graph_net() -> None:
    torch = pytest.importorskip("torch")
    segments = pd.DataFrame(
        [
            {"road_id": "NL-001", "latitude": 44.95, "longitude": -93.09},
            {"road_id": "NL-002", "latitude": 44.96, "longitude": -93.10},
            {"road_id": "NL-003", "latitude": 44.98, "longitude": -93.12},
            {"road_id": "NL-004", "latitude": 45.01, "longitude": -93.15},
        ]
    )
    graph = build_proximity_adjacency(segments, k_neighbors=2)
    assert graph["topology_status"] == "geographic_proximity_only"
    adj = graph["adjacency"]
    assert adj.shape == (4, 4)
    np.testing.assert_allclose(adj, adj.T, atol=1e-6)

    net = build_st_graph_net(num_nodes=4, in_features=6, hidden_size=16, static_adjacency=adj)
    batch = torch.randn(3, 12, 4, 6)
    out = net(batch)
    assert out.shape == (3, 4)
    assert torch.all(out >= 0).item()
    loss = out.sum()
    loss.backward()
    assert net.node_emb1.grad is not None
