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
    assert {"is_anomaly", "normality_score", "severity", "signals"} <= set(results[0])
    assert len(results[0]["signals"]) == 3
    assert "difference" in results[0]["signals"][0]
