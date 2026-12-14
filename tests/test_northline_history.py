"""Prevent lookahead and missing-incident distortion in experimental profiles."""

import numpy as np
import pandas as pd
import pytest

from ml.northline.history import add_history_profiles


def fixture_frames(horizon):
    rows = 1500
    times = pd.date_range("2025-01-01", periods=rows, freq="30min")
    observations = pd.DataFrame(
        {
            "road_id": np.repeat(["A", "B"], rows),
            "timestamp": np.tile(times, 2),
            "traffic_volume": np.concatenate([np.arange(rows), np.full(rows, 9000)]),
            "road_capacity": 2000,
            "avg_speed": 40.0,
            "occupancy": 20.0,
            "accident_count": np.nan,
        }
    )
    frame = observations[["road_id"]].copy()
    frame["issue_time"] = observations.timestamp + pd.Timedelta(minutes=30)
    frame["target_time"] = frame.issue_time + pd.Timedelta(minutes=horizon)
    return frame, observations


@pytest.mark.parametrize("horizon", [30, 60, 90, 120])
def test_profiles_use_target_aligned_past_and_never_other_roads(horizon):
    frame, observations = fixture_frames(horizon)
    augmented, columns = add_history_profiles(frame, observations, horizon)
    steps = horizon // 30 + 1
    row = 1400
    expected = np.mean([row - 48 * day + steps for day in range(1, 8)]) / 1000
    assert augmented.loc[row, "profile_vc_daily_mean"] == pytest.approx(expected)
    assert augmented.loc[1500, "profile_vc_daily_count"] == 0
    assert pd.isna(augmented.loc[1499, "profile_incident_rate_1344"])
    altered = observations.copy()
    later = altered.timestamp.ge(frame.loc[row, "issue_time"])
    altered.loc[later, ["traffic_volume", "avg_speed", "occupancy", "accident_count"]] = 12345
    result, _ = add_history_profiles(frame, altered, horizon)
    pd.testing.assert_frame_equal(
        augmented.loc[frame.issue_time.le(frame.loc[row, "issue_time"]), columns],
        result.loc[frame.issue_time.le(frame.loc[row, "issue_time"]), columns],
    )


def test_incident_rates_exclude_unknown_windows_and_alignment_is_checked():
    frame, observations = fixture_frames(30)
    observations.loc[:23, "accident_count"] = 0
    observations.loc[0, "accident_count"] = 1
    result, _ = add_history_profiles(frame, observations, 30)
    assert result.loc[30, "profile_incident_rate_48"] == pytest.approx(1 / 24)
    assert result.loc[30, "profile_incident_count_48"] == 24
    assert pd.isna(result.loc[0, "profile_incident_rate_48"])
    bad_frame = frame.copy()
    bad_frame.loc[0, "issue_time"] += pd.Timedelta(minutes=30)
    with pytest.raises(ValueError, match="aligned"):
        add_history_profiles(bad_frame, observations, 30)
