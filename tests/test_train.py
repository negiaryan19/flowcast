from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from ml.benchmark import JOBLIB_COMPRESSION
from ml.train import SUPPORTED_HORIZONS, artifact_path, metrics, predict_champion, report_path


def test_metrics_are_reported_in_traffic_units() -> None:
    result = metrics(pd.Series([100.0, 200.0]), np.array([110.0, 180.0]))
    assert result["mae"] == 15.0
    assert result["rmse"] == 15.81
    assert result["mse"] == 250.0
    assert result["wape"] == 10.0


def test_baseline_champion_uses_named_baseline_column() -> None:
    frame = pd.DataFrame({"seasonal_baseline": [120.0, 140.0]})
    predicted = predict_champion({"champion": "seasonal"}, frame)
    assert predicted.tolist() == [120.0, 140.0]


def test_supported_horizons_have_separate_reproducible_paths() -> None:
    assert SUPPORTED_HORIZONS == (1, 3, 6, 12, 24)
    assert artifact_path(24).name == "traffic_volume_24h.joblib"
    assert report_path(1).name == "model_metrics.json"
    assert report_path(6).name == "model_metrics_6h.json"
    assert JOBLIB_COMPRESSION == 3


def test_training_paths_reject_unsupported_horizons() -> None:
    with pytest.raises(ValueError, match="Unsupported horizon"):
        artifact_path(2)
