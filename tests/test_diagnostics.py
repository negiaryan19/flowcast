from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from ml.data import FEATURE_COLUMNS, build_features, chronological_split, clean_hourly
from ml.diagnostics import historical_drift_report, model_diagnostics
from tests.test_data import sample_raw


def test_model_diagnostics_calculates_residuals_buckets_and_worst_cases() -> None:
    index = pd.date_range("2026-01-05 00:00", periods=48, freq="h")
    frame = pd.DataFrame(
        {
            "target": [1500.0 + (i % 24) * 180.0 for i in range(48)],
            "is_holiday": [1 if i < 24 else 0 for i in range(48)],
            "target_time": index + pd.Timedelta(hours=1),
        },
        index=index,
    )
    predictions = frame["target"].to_numpy() - 100.0
    predictions[5] -= 900.0

    result = model_diagnostics(frame, predictions)

    assert result["residual_summary"]["underprediction_rate_pct"] == 100.0
    assert result["worst_cases"][0]["abs_error"] == 1000.0
    assert set(result["holiday_error"]) == {"holiday", "non_holiday"}
    assert len(result["hourly_error"]) == 24
    assert len(result["weekday_error"]) == 3


def test_model_diagnostics_groups_by_target_timestamp_for_multi_horizon() -> None:
    index = pd.date_range("2026-01-09 20:00", periods=12, freq="h")  # Fri 20:00 .. Sat 07:00
    target_time = index + pd.Timedelta(hours=6)  # Sat 02:00 .. Sat 13:00
    frame = pd.DataFrame(
        {
            "target": np.full(12, 2000.0),
            "is_holiday": np.zeros(12, dtype=int),
            "target_time": target_time,
        },
        index=index,
    )
    predictions = np.full(12, 2000.0)
    predictions[0] = 1400.0  # issue Fri 20:00, target Sat 02:00, error 600

    result = model_diagnostics(frame, predictions)

    by_hour = {entry["hour"]: entry for entry in result["hourly_error"]}
    assert by_hour[2]["mae"] == 600.0
    assert 20 not in by_hour
    assert [entry["weekday"] for entry in result["weekday_error"]] == [5]


def test_historical_drift_report_marks_mode_and_tracks_features() -> None:
    raw = sample_raw(400)
    prepared = build_features(clean_hourly(raw), horizon=1)
    split = chronological_split(prepared)
    train_pred = split.train["target"].to_numpy()
    test_pred = split.test["target"].to_numpy()

    drift = historical_drift_report(split.train, split.test, train_pred, test_pred, 50.0, 55.0)

    assert drift["monitoring_mode"] == "historical_replay"
    assert drift["error_drift"]["delta_mae"] == 5.0
    assert len(drift["feature_drift"]) >= 4


@pytest.mark.parametrize("horizon", [1, 3, 6, 12, 24])
def test_multi_horizon_features_never_leak_future_observations(horizon: int) -> None:
    raw = sample_raw(300)
    issue_time = raw.loc[220, "date_time"]
    changed = raw.copy()
    changed.loc[221:, "traffic_volume"] = 9999.0
    changed.loc[221:, "temp"] = 325.0

    original = build_features(clean_hourly(raw), horizon=horizon)
    mutated = build_features(clean_hourly(changed), horizon=horizon)

    pd.testing.assert_frame_equal(
        original.loc[:issue_time, FEATURE_COLUMNS],
        mutated.loc[:issue_time, FEATURE_COLUMNS],
    )
