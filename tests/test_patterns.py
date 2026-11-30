from __future__ import annotations

import pandas as pd

from ml.patterns import hourly_weekday_pattern


def test_hourly_weekday_pattern_uses_only_observed_traffic() -> None:
    frame = pd.DataFrame(
        {"traffic_volume": [100.0, 300.0, 999.0], "observed": [True, True, False]},
        index=pd.to_datetime(["2026-01-05 08:00", "2026-01-05 08:00", "2026-01-05 09:00"]),
    )

    result = hourly_weekday_pattern(frame)

    assert result == [{"weekday": 0, "hour": 8, "mean_volume": 200.0, "observations": 2}]
