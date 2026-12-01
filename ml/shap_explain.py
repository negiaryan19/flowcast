"""Optional SHAP explanations for trained FlowCast regression artifacts."""

from __future__ import annotations

from typing import Any

import pandas as pd


class ShapUnavailableError(RuntimeError):
    """Raised when optional SHAP support is not installed or cannot explain a model."""


def explain_with_shap(
    model: object, features: dict[str, float], reference: dict[str, float]
) -> dict[str, Any]:
    """Return a real SHAP additive explanation for one latest forecast input."""
    try:
        import shap
    except ImportError as exc:
        raise ShapUnavailableError("SHAP support is not installed.") from exc

    columns = list(features)
    background = pd.DataFrame([reference], columns=columns)
    input_frame = pd.DataFrame([features], columns=columns)
    try:
        explanation = shap.Explainer(model, background)(input_frame)
    except Exception as exc:
        raise ShapUnavailableError(
            "This model cannot be explained by the configured SHAP backend."
        ) from exc

    contributions = [
        {
            "feature": feature,
            "value": round(float(features[feature]), 4),
            "shap_value": round(float(explanation.values[0][index]), 4),
        }
        for index, feature in enumerate(columns)
    ]
    return {
        "base_value": round(float(explanation.base_values[0]), 4),
        "prediction": round(float(explanation.values[0].sum() + explanation.base_values[0]), 4),
        "contributions": sorted(
            contributions, key=lambda item: abs(item["shap_value"]), reverse=True
        ),
    }
