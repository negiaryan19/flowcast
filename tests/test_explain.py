from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression

from ml.explain import local_feature_contributions


def test_local_contributions_are_sorted_by_prediction_difference() -> None:
    features = pd.DataFrame({"traffic": [1.0, 2.0, 3.0], "rain": [0.0, 1.0, 0.0]})
    model = LinearRegression().fit(features, np.array([10.0, 20.0, 30.0]))

    result = local_feature_contributions(
        model,
        {"traffic": 3.0, "rain": 0.0},
        {"traffic": 2.0, "rain": 0.0},
    )

    assert result[0]["feature"] == "traffic"
    assert result[0]["prediction_difference"] > 0
