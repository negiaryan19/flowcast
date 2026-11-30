"""Historical traffic pattern summaries built from observed source values."""

from __future__ import annotations

import pandas as pd


def hourly_weekday_pattern(hourly: pd.DataFrame) -> list[dict[str, float | int]]:
    """Aggregate actual observed traffic by weekday and hour for a heatmap."""
    observed = hourly.loc[hourly["observed"], ["traffic_volume"]].copy()
    observed["hour"] = observed.index.hour
    observed["weekday"] = observed.index.dayofweek
    grouped = (
        observed.groupby(["weekday", "hour"], as_index=False)["traffic_volume"]
        .agg(["mean", "count"])
        .reset_index()
    )
    return [
        {
            "weekday": int(row.weekday),
            "hour": int(row.hour),
            "mean_volume": round(float(row.mean), 1),
            "observations": int(row.count),
        }
        for row in grouped.itertuples(index=False)
    ]
