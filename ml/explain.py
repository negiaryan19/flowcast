"""Model association summaries for FlowCast forecast explanations."""

from __future__ import annotations

import pandas as pd
from sklearn.inspection import permutation_importance


def global_feature_importance(
    model: object, features: pd.DataFrame, target: pd.Series
) -> list[dict[str, float | str]]:
    """Measure validation MAE degradation after shuffling each feature independently."""
    result = permutation_importance(
        model,
        features,
        target,
        scoring="neg_mean_absolute_error",
        n_repeats=5,
        random_state=42,
        n_jobs=-1,
    )
    values = [
        {
            "feature": feature,
            "mae_increase": round(float(importance), 2),
        }
        for feature, importance in zip(features.columns, result.importances_mean, strict=True)
    ]
    return sorted(values, key=lambda item: float(item["mae_increase"]), reverse=True)


def local_feature_contributions(
    model: object, features: dict[str, float], reference: dict[str, float]
) -> list[dict[str, float | str]]:
    """Estimate each feature's model association by replacing it with a training reference.

    These are sensitivity estimates, not causal statements and not SHAP values.
    """
    row = pd.DataFrame([features], columns=list(features))
    prediction = float(model.predict(row)[0])
    contributions: list[dict[str, float | str]] = []
    for feature, value in features.items():
        counterfactual = dict(features)
        counterfactual[feature] = reference[feature]
        replaced = float(model.predict(pd.DataFrame([counterfactual], columns=list(features)))[0])
        contributions.append(
            {
                "feature": feature,
                "value": round(float(value), 4),
                "reference": round(float(reference[feature]), 4),
                "prediction_difference": round(prediction - replaced, 2),
            }
        )
    return sorted(
        contributions, key=lambda item: abs(float(item["prediction_difference"])), reverse=True
    )
