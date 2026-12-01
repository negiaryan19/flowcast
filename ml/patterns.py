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


def traffic_pattern_summary(hourly: pd.DataFrame) -> dict[str, float | int]:
    """Summarize observed weekday, weekend, holiday, and peak/quiet traffic levels."""
    observed = hourly.loc[hourly["observed"], ["traffic_volume", "holiday"]].copy()
    if observed.empty:
        return {}
    by_hour = observed.groupby(observed.index.hour)["traffic_volume"].mean()
    weekday_mask = observed.index.dayofweek < 5
    holiday_mask = observed["holiday"] != "None"
    return {
        "observed_hours": int(len(observed)),
        "mean_volume": round(float(observed["traffic_volume"].mean()), 1),
        "median_volume": round(float(observed["traffic_volume"].median()), 1),
        "p90_volume": round(float(observed["traffic_volume"].quantile(0.9)), 1),
        "peak_hour": int(by_hour.idxmax()),
        "peak_hour_mean": round(float(by_hour.max()), 1),
        "quietest_hour": int(by_hour.idxmin()),
        "quietest_hour_mean": round(float(by_hour.min()), 1),
        "weekday_mean": round(float(observed.loc[weekday_mask, "traffic_volume"].mean()), 1),
        "weekend_mean": round(float(observed.loc[~weekday_mask, "traffic_volume"].mean()), 1),
        "holiday_mean": (
            round(float(observed.loc[holiday_mask, "traffic_volume"].mean()), 1)
            if holiday_mask.any()
            else 0.0
        ),
        "non_holiday_mean": round(
            float(observed.loc[~holiday_mask, "traffic_volume"].mean()), 1
        ),
    }
