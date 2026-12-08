"""Optional SHAP explanations for trained FlowCast regression artifacts."""

from __future__ import annotations

from typing import Any

import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor


class ShapUnavailableError(RuntimeError):
    """Raised when optional SHAP support is not installed or cannot explain a model."""


def _human_summary(contributions: list[dict[str, float | str]]) -> str:
    top_positive = next((c for c in contributions if float(c["shap_value"]) > 0), None)
    top_negative = next((c for c in contributions if float(c["shap_value"]) < 0), None)
    parts: list[str] = []
    if top_positive is not None:
        name = str(top_positive["feature"]).replace("_", " ")
        parts.append(f"{name} (+{float(top_positive['shap_value']):.1f} veh/h)")
    if top_negative is not None:
        name = str(top_negative["feature"]).replace("_", " ")
        parts.append(f"{name} ({float(top_negative['shap_value']):.1f} veh/h)")
    if not parts:
        return "Model associations are close to this explainer's expected-output baseline."
    return (
        "Strongest contributions relative to the explainer's expected model output: "
        + " and ".join(parts)
        + "."
    )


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
        model_cls = type(model).__name__
        if isinstance(model, (HistGradientBoostingRegressor, RandomForestRegressor)) or (
            model_cls == "LGBMRegressor"
        ):
            explainer = shap.TreeExplainer(model)
        else:
            explainer = shap.Explainer(model, background)
        explanation = explainer(input_frame)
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
    raw_prediction = float(explanation.values[0].sum() + explanation.base_values[0])
    if raw_prediction < 0:
        contributions.append(
            {
                "feature": "non_negative_output_floor",
                "value": 0.0,
                "shap_value": round(-raw_prediction, 4),
            }
        )
    sorted_items = sorted(
        contributions, key=lambda item: abs(float(item["shap_value"])), reverse=True
    )
    return {
        "base_value": round(float(explanation.base_values[0]), 4),
        "prediction": round(max(0.0, raw_prediction), 4),
        "contributions": sorted_items,
        "summary": _human_summary(sorted_items),
    }
