from __future__ import annotations

import pytest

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
