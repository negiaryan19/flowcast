from __future__ import annotations

import pandas as pd
import pytest

from ml.data import SplitData, build_features, chronological_split, clean_hourly
from ml.validation import verify_chronological_split
from tests.test_data import sample_raw


def frame(start: str) -> pd.DataFrame:
    index = pd.date_range(start, periods=2, freq="h")
    return pd.DataFrame({"target_time": index + pd.Timedelta(hours=1)}, index=index)


def test_chronological_validation_reports_ordered_periods() -> None:
    split = SplitData(frame("2026-01-01"), frame("2026-01-02"), frame("2026-01-03"))
    result = verify_chronological_split(split)

    assert set(result) == {"train", "validation", "test"}


def test_chronological_validation_rejects_overlapping_periods() -> None:
    with pytest.raises(ValueError, match="overlaps validation"):
        split = SplitData(frame("2026-01-01"), frame("2026-01-01"), frame("2026-01-03"))
        verify_chronological_split(split)


@pytest.mark.parametrize("horizon", [1, 3, 6, 12, 24])
def test_all_labels_precede_next_partition_even_with_gaps(horizon: int) -> None:
    raw = sample_raw(1600).drop(index=[400, 600, 1200])
    features = build_features(clean_hourly(raw), horizon)
    split = chronological_split(features)
    verify_chronological_split(split)
    periods = list(split.periods().values())
    for before, after in zip(periods, periods[1:], strict=False):
        assert before.target_time.max() < after.index.min()
    assert split.calibration is not None
    assert set(split.validation.index).isdisjoint(split.calibration.index)


def test_issue_time_order_alone_does_not_allow_future_training_labels() -> None:
    train = frame("2026-01-01")
    train["target_time"] += pd.Timedelta(days=2)
    split = SplitData(train, frame("2026-01-02"), frame("2026-01-04"))
    with pytest.raises(ValueError, match="targets are unavailable"):
        verify_chronological_split(split)


@pytest.mark.parametrize("horizon", [1, 3, 6, 12, 24])
def test_target_alignment_uses_elapsed_hours_with_missing_and_duplicate_rows(horizon: int) -> None:
    raw = sample_raw(800).drop(index=[300, 420])
    raw = pd.concat([raw, raw.iloc[[400]]], ignore_index=True)
    hourly = clean_hourly(raw)
    features = build_features(hourly, horizon)
    assert (features.issue_time == features.index).all()
    assert (features.target_time == features.index + pd.Timedelta(hours=horizon)).all()
    assert features.target.tolist() == hourly.loc[features.target_time, "traffic_volume"].tolist()
    assert (
        features.seasonal_baseline.tolist()
        == hourly.loc[features.target_time - pd.Timedelta(hours=168), "traffic_volume"].tolist()
    )
    # Also guard callers that pass an irregular hourly frame directly.
    irregular = hourly.drop(index=hourly.index[300])
    pd.testing.assert_frame_equal(features, build_features(irregular, horizon))
