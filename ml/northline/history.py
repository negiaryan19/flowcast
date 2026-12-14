"""Experimental past-only history profiles; serving feature schema is unchanged."""

import numpy as np
import pandas as pd


def add_history_profiles(frame, observations, horizon):
    """Align profiles to target clock slots using only completed observations.

    Missing incident windows remain unknown, never zero. Trailing rates include
    the latest completed window; seasonal profiles use previous days/weeks only.
    """
    data = observations.sort_values(["road_id", "timestamp"]).reset_index(drop=True)
    expected = pd.to_datetime(data.timestamp) + pd.Timedelta(minutes=30)
    if not (frame.road_id.equals(data.road_id) and frame.issue_time.equals(expected)):
        raise ValueError("History profiles require aligned road/time rows")
    steps = horizon // 30 + 1
    if horizon not in (30, 60, 90, 120):
        raise ValueError("Unsupported horizon")
    values = {
        "vc": data.traffic_volume / (data.road_capacity / 2),
        "speed": data.avg_speed,
        "occupancy": data.occupancy,
    }
    extra = {}
    for name, series in values.items():
        group = series.groupby(data.road_id, sort=False)
        for period, offsets in (("daily", range(1, 8)), ("weekly", range(1, 5))):
            stride = 48 if period == "daily" else 336
            history = pd.concat([group.shift(stride * n - steps) for n in offsets], axis=1)
            extra[f"profile_{name}_{period}_mean"] = history.mean(axis=1)
            extra[f"profile_{name}_{period}_std"] = history.std(axis=1)
            extra[f"profile_{name}_{period}_count"] = history.count(axis=1)
    incident = data.accident_count.gt(0).astype(float).where(data.accident_count.notna())
    group = incident.groupby(data.road_id, sort=False)
    for windows in (48, 336, 1344):
        extra[f"profile_incident_rate_{windows}"] = group.transform(
            lambda s, w=windows: s.rolling(w, min_periods=24).mean()
        )
        extra[f"profile_incident_count_{windows}"] = group.transform(
            lambda s, w=windows: s.rolling(w, min_periods=1).count()
        )
    extra["profile_target_weekday"] = frame.target_time.dt.dayofweek.astype(float)
    extra["profile_target_slot"] = frame.target_time.dt.hour * 2 + frame.target_time.dt.minute / 30
    # Expanding road-specific rate at the target clock slot, with a one-day lag.
    slots = (
        pd.to_datetime(data.timestamp).dt.hour * 2 + pd.to_datetime(data.timestamp).dt.minute / 30
    )
    slot_rate = incident.groupby([data.road_id, slots], sort=False).transform(
        lambda s: s.expanding(min_periods=7).mean()
    )
    extra["profile_incident_slot_rate"] = slot_rate.groupby(data.road_id).shift(48 - steps)
    additions = pd.DataFrame(extra, index=frame.index).replace([np.inf, -np.inf], np.nan)
    return pd.concat([frame, additions], axis=1), list(additions)
