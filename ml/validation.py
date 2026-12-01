"""Explicit chronological split checks used before model selection and reporting."""

from __future__ import annotations

from ml.data import SplitData


def verify_chronological_split(split: SplitData) -> dict[str, str]:
    """Reject empty, overlapping, or out-of-order train, validation, and test periods."""
    periods = {"train": split.train, "validation": split.validation, "test": split.test}
    if any(len(frame.index) == 0 for frame in periods.values()):
        raise ValueError(
            "Chronological evaluation requires non-empty train, validation, and test periods"
        )
    if not split.train.index.max() < split.validation.index.min():
        raise ValueError("Training data overlaps validation data")
    if not split.validation.index.max() < split.test.index.min():
        raise ValueError("Validation data overlaps test data")
    return {
        name: f"{frame.index.min().isoformat()} to {frame.index.max().isoformat()}"
        for name, frame in periods.items()
    }
