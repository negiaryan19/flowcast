from __future__ import annotations

import numpy as np
import pandas as pd

from ml.intervals import calibrate_intervals, forecast_intervals


def test_conformal_intervals_are_ordered_non_negative_and_measured() -> None:
    calibrated = calibrate_intervals(
        pd.Series([100.0, 200.0, 300.0]),
        np.array([90.0, 220.0, 290.0]),
        pd.Series([100.0, 200.0]),
        np.array([105.0, 190.0]),
    )
    forecast = forecast_intervals(5.0, calibrated)

    assert set(calibrated) == {"80", "90", "95"}
    assert calibrated["90"]["test_coverage"] >= 0
    assert forecast["95"]["lower"] == 0.0
    assert forecast["95"]["upper"] >= forecast["95"]["lower"]
