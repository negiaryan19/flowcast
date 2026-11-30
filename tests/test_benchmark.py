from __future__ import annotations

from ml.benchmark import candidate_models


def test_benchmark_contains_deterministic_required_model_families() -> None:
    assert tuple(candidate_models()) == (
        "linear_regression",
        "ridge",
        "random_forest",
        "gradient_boosting",
    )
