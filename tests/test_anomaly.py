from __future__ import annotations

import pandas as pd

from ml.anomaly import ANOMALY_FEATURES, fit_anomaly_detector, score_anomalies


def test_anomaly_detector_scores_expected_feature_contract() -> None:
    training = pd.DataFrame(
        [
            {feature: float(index + position) for position, feature in enumerate(ANOMALY_FEATURES)}
            for index in range(40)
        ]
    )
    detector = fit_anomaly_detector(training)
    results = score_anomalies(detector, training.tail(2), training.median().to_dict())

    assert len(results) == 2
    assert {"is_anomaly", "normality_score", "z_score", "method", "severity", "signals"} <= set(
        results[0]
    )
    assert len(results[0]["signals"]) == 3
    assert "difference" in results[0]["signals"][0]


def test_anomaly_detector_flags_extreme_z_score_spike() -> None:
    training = pd.DataFrame(
        [
            {
                "volume_now": 1000.0 + (i % 5) * 10.0,
                "volume_lag_24h": 1000.0,
                "volume_lag_168h": 1000.0,
                "rain_1h": 0.0,
                "snow_1h": 0.0,
                "volume_mean_24h": 1000.0,
            }
            for i in range(40)
        ]
    )
    detector = fit_anomaly_detector(training)
    spike = pd.DataFrame(
        [
            {
                "volume_now": 3500.0,
                "volume_lag_24h": 1000.0,
                "volume_lag_168h": 1000.0,
                "rain_1h": 0.0,
                "snow_1h": 0.0,
                "volume_mean_24h": 1000.0,
            }
        ]
    )

    result = score_anomalies(detector, spike, training.median().to_dict(), volume_scale=100.0)[0]
    assert result["is_anomaly"] is True
    assert result["z_score"] == 25.0
    assert result["severity"] == "high"
    assert "z_score" in result["method"]


def test_future_scoring_rows_cannot_change_an_earlier_z_score() -> None:
    training = pd.DataFrame(
        [{feature: float(i + 1) for feature in ANOMALY_FEATURES} for i in range(40)]
    )
    detector = fit_anomaly_detector(training)
    sample = training.tail(2).copy()
    original = score_anomalies(detector, sample)[0]
    sample.iloc[-1, sample.columns.get_loc("volume_now")] = 1e9
    changed = score_anomalies(detector, sample)[0]
    assert original == changed
