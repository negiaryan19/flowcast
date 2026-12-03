from __future__ import annotations

import numpy as np
import pandas as pd

from ml.intervals import calibrate_intervals, forecast_intervals, interval_subgroup_coverage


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


def test_test_observations_cannot_change_interval_calibration() -> None:
    calibration = pd.Series(np.arange(1, 101, dtype=float))
    original = calibrate_intervals(calibration, np.zeros(100), pd.Series([1.0, 2.0]), np.zeros(2))
    changed = calibrate_intervals(
        calibration, np.zeros(100), pd.Series([999.0, 999.0]), np.zeros(2)
    )
    assert original["90"]["quantile"] == 91
    for level in ("80", "90", "95"):
        assert original[level]["quantile"] == changed[level]["quantile"]
        assert original[level]["calibration_count"] == 100
        assert original[level]["test_count"] == 2
        assert original[level]["test_coverage"] != changed[level]["test_coverage"]


def test_interval_subgroup_coverage_uses_target_hours_and_regimes() -> None:
    issue = pd.date_range("2026-01-05 01:00", periods=4, freq="h")
    frame = pd.DataFrame(
        {
            "target": [1200.0, 5000.0, 3000.0, 1500.0],  # low/peak miss vs night hit
            "target_time": pd.to_datetime(
                [
                    "2026-01-05 02:00",  # Mon 02:00 night, low_volume
                    "2026-01-05 08:00",  # Mon 08:00 peak_weekday, high_volume
                    "2026-01-05 11:00",  # Mon 11:00 daytime_other, moderate_volume
                    "2026-01-05 16:00",  # Mon 16:00 peak_weekday, low_volume
                ]
            ),
        },
        index=issue,
    )
    calibration = {"80": {"level": 0.80, "quantile": 100.0}}
    coverage = interval_subgroup_coverage(
        frame, np.array([1150.0, 4700.0, 2950.0, 1450.0]), calibration
    )

    assert coverage["80"]["night"] == {"observations": 1, "coverage": 100.0}
    assert coverage["80"]["peak_weekday"] == {"observations": 2, "coverage": 50.0}
    assert coverage["80"]["high_volume"] == {"observations": 1, "coverage": 0.0}
    assert coverage["80"]["low_volume"] == {"observations": 2, "coverage": 100.0}
