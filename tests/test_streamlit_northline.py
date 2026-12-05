from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest


def test_all_northline_streamlit_views_render_with_local_contracts(monkeypatch, tmp_path):
    from ml.northline import jobs, service

    times = pd.date_range("2025-05-20", periods=96, freq="30min")
    data = pd.DataFrame(
        [
            {
                "road_id": road,
                "road_name": road,
                "timestamp": timestamp,
                "traffic_volume": 100 + index,
                "avg_speed": 45.0,
                "congestion_level": "Moderate",
                "travel_time": 3.2,
                "accident_count": 0,
                "observed_window": True,
                "weather_condition": "clear",
            }
            for road in ("NL-001", "NL-002")
            for index, timestamp in enumerate(times)
        ]
    )
    artifacts = tmp_path / "artifacts"
    prediction_dir = artifacts / "h30"
    prediction_dir.mkdir(parents=True)
    pd.DataFrame(
        {
            "road_id": ["NL-001"],
            "target": ["traffic_volume"],
            "target_time": [times[-1]],
            "observed": [194.0],
            "forecast": [190.0],
        }
    ).to_csv(prediction_dir / "test_predictions.csv", index=False)
    summary = {
        "segments": [
            {"road_id": "NL-001", "road_name": "First road"},
            {"road_id": "NL-002", "road_name": "Second road"},
        ],
        "horizons_minutes": [30],
        "quality": {"missing_windows": 0, "duplicates_removed": 0},
    }
    forecast = {
        "identity": {
            "road_id": "NL-001",
            "issue_time": times[-2].isoformat(),
            "target_time": times[-1].isoformat(),
            "horizon_minutes": 30,
        },
        "targets": {
            "traffic_volume": {
                "forecast": 190.0,
                "observed": 194.0,
                "units": "vehicles/30 minutes",
                "model": "random_forest",
                "model_version": "northline-1-h30",
                "prediction_intervals": {"0.9": [150.0, 230.0]},
                "class_probabilities": None,
            }
        },
    }
    evaluation = {
        "targets": {
            "traffic_volume": {
                "champion": "random_forest",
                "candidates": {
                    "random_forest": {
                        "test": {
                            "sample_count": 100,
                            "mae": 12.0,
                            "rmse": 18.0,
                            "wape": 9.0,
                            "confusion_matrix": [],
                        }
                    }
                },
                "intervals": {
                    "0.9": {
                        "coverage": 0.91,
                        "mean_width": 80.0,
                        "calibration_count": 90,
                    }
                },
            }
        }
    }
    features = pd.DataFrame(
        {
            "road_id": ["NL-001"] * 8,
            "issue_time": times[-8:],
            "target_traffic_volume": range(8),
        }
    )
    monkeypatch.setattr(service, "ARTIFACTS", artifacts)
    monkeypatch.setattr(service, "summary", lambda: summary)
    monkeypatch.setattr(service, "observations", lambda: data)
    monkeypatch.setattr(service, "feature_table", lambda horizon: features)
    monkeypatch.setattr(
        service,
        "artifact",
        lambda horizon, target: {
            "boundaries": {"test_start": times[-8].isoformat()},
            "champion": "random_forest",
        },
    )
    monkeypatch.setattr(service, "forecast", lambda *args, **kwargs: forecast)
    monkeypatch.setattr(service, "evaluation", lambda horizon: evaluation)
    monkeypatch.setattr(
        service,
        "global_importance",
        lambda horizon: {
            "available": True,
            "method": "tree impurity",
            "items": [{"feature": "traffic_volume_lag_1", "importance": 0.8}],
        },
    )
    monkeypatch.setattr(
        jobs,
        "status",
        lambda: {"running": False, "configured": False, "exit_code": None},
    )

    dashboard = Path(__file__).resolve().parents[1] / "dashboard/northline.py"
    app = AppTest.from_file(dashboard, default_timeout=30).run()
    assert not app.exception
    expected_views = [
        "Prediction",
        "Historical trends",
        "Congestion heatmap",
        "Road comparison",
        "Model performance",
        "Feature importance",
        "Forecast visualisation",
        "Prediction confidence",
        "Weather vs traffic",
        "Data quality",
        "Upload and predict",
        "Local training",
    ]
    assert app.sidebar.radio[0].options == expected_views
    for view in expected_views:
        app.sidebar.radio[0].set_value(view).run()
        assert not app.exception, f"{view}: {[str(item.value) for item in app.exception]}"
