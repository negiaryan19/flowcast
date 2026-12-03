"""Explicit chronological split checks used before model selection and reporting."""

from __future__ import annotations

from ml.data import SplitData


def verify_chronological_split(split: SplitData) -> dict[str, str]:
    """Reject empty, overlapping, or out-of-order train, validation, and test periods."""
    periods = split.periods()
    if any(len(frame.index) == 0 for frame in periods.values()):
        raise ValueError(
            "Chronological evaluation requires non-empty train, validation, and test periods"
        )
    for name, frame in periods.items():
        if not frame.index.is_unique or not frame.index.is_monotonic_increasing:
            raise ValueError(f"{name} issue times must be unique and ordered")
        if "target_time" not in frame or not (frame["target_time"] > frame.index).all():
            raise ValueError(f"{name} requires future target timestamps")
    ordered = list(periods.items())
    for (name, before), (next_name, after) in zip(ordered, ordered[1:], strict=False):
        if not before.index.max() < after.index.min():
            raise ValueError(f"{name} data overlaps {next_name} data")
        if not before["target_time"].max() < after.index.min():
            raise ValueError(f"{name} targets are unavailable before {next_name} starts")
    return {
        name: f"{frame.index.min().isoformat()} to {frame.index.max().isoformat()}"
        for name, frame in periods.items()
    }
