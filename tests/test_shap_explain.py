from __future__ import annotations

import pandas as pd
import pytest
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor

from ml.shap_explain import ShapUnavailableError, explain_with_shap


def test_shap_explanation_requires_optional_dependency(monkeypatch: pytest.MonkeyPatch) -> None:
    import builtins

    original_import = builtins.__import__

    def reject_shap(name: str, *args, **kwargs):
        if name == "shap":
            raise ImportError("missing")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", reject_shap)
    with pytest.raises(ShapUnavailableError, match="not installed"):
        explain_with_shap(object(), {"traffic": 1.0}, {"traffic": 1.0})


@pytest.mark.parametrize("model_cls", [HistGradientBoostingRegressor, RandomForestRegressor])
def test_shap_tree_explainer_is_additive_and_includes_summary(model_cls) -> None:
    frame = pd.DataFrame(
        {"traffic": [float(i * 100) for i in range(40)], "rain": [float(i % 4) for i in range(40)]}
    )
    target = frame["traffic"] * 0.9 - frame["rain"] * 15.0
    model = model_cls(random_state=42).fit(frame, target)
    features = frame.iloc[-1].to_dict()
    reference = frame.median().to_dict()

    explanation = explain_with_shap(model, features, reference)
    expected = float(model.predict(frame.iloc[[-1]])[0])
    reconstructed = explanation["base_value"] + sum(
        item["shap_value"] for item in explanation["contributions"]
    )

    assert abs(reconstructed - expected) < 0.05
    assert explanation["contributions"][0]["feature"] == "traffic"
    assert "expected model output" in explanation["summary"]


def test_explanation_includes_non_negative_forecast_floor() -> None:
    frame = pd.DataFrame({"traffic": [float(i) for i in range(40)]})
    model = RandomForestRegressor(n_estimators=4, random_state=42).fit(frame, [-10.0] * 40)
    result = explain_with_shap(model, {"traffic": 2.0}, {"traffic": 20.0})
    assert result["prediction"] == 0.0
    assert result["base_value"] + sum(c["shap_value"] for c in result["contributions"]) == 0.0
    assert any(c["feature"] == "non_negative_output_floor" for c in result["contributions"])
