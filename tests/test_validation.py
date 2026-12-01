from __future__ import annotations

import pandas as pd
import pytest

from ml.data import SplitData
from ml.validation import verify_chronological_split


def frame(start: str) -> pd.DataFrame:
    return pd.DataFrame(index=pd.date_range(start, periods=2, freq="h"))


def test_chronological_validation_reports_ordered_periods() -> None:
    split = SplitData(frame("2026-01-01"), frame("2026-01-02"), frame("2026-01-03"))
    result = verify_chronological_split(split)

    assert set(result) == {"train", "validation", "test"}


def test_chronological_validation_rejects_overlapping_periods() -> None:
    with pytest.raises(ValueError, match="overlaps validation"):
        split = SplitData(frame("2026-01-01"), frame("2026-01-01"), frame("2026-01-03"))
        verify_chronological_split(split)
