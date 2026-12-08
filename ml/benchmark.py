"""Reproducible regression benchmark utilities for FlowCast training runs."""

from __future__ import annotations

import importlib
import importlib.util
from io import BytesIO
from time import perf_counter

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

JOBLIB_COMPRESSION = 3


def optional_challenger_models() -> dict[str, object]:
    """Return optional tree-boosting challengers when installed in the active environment."""
    challengers: dict[str, object] = {}
    if importlib.util.find_spec("lightgbm") is not None:
        lgb = importlib.import_module("lightgbm")
        challengers["lightgbm"] = lgb.LGBMRegressor(
            n_estimators=220,
            learning_rate=0.06,
            num_leaves=31,
            subsample=0.8,
            colsample_bytree=0.8,
            random_state=42,
            n_jobs=1,
            verbosity=-1,
        )
    if importlib.util.find_spec("catboost") is not None:
        catboost = importlib.import_module("catboost")
        challengers["catboost"] = catboost.CatBoostRegressor(
            iterations=250,
            learning_rate=0.08,
            depth=6,
            random_seed=42,
            thread_count=1,
            verbose=False,
        )
    return challengers


def candidate_models(*, include_optional: bool = False) -> dict[str, object]:
    """Return deterministic non-baseline models used in every benchmark run."""
    models: dict[str, object] = {
        "linear_regression": LinearRegression(),
        "ridge": Ridge(alpha=10.0),
        "random_forest": RandomForestRegressor(
            n_estimators=80,
            max_depth=14,
            min_samples_leaf=4,
            n_jobs=-1,
            random_state=42,
        ),
        "gradient_boosting": HistGradientBoostingRegressor(
            learning_rate=0.08,
            max_iter=220,
            max_leaf_nodes=31,
            l2_regularization=1.0,
            random_state=42,
        ),
    }
    if include_optional:
        models.update(optional_challenger_models())
    return models


def regression_metrics(actual: pd.Series, predicted: np.ndarray) -> dict[str, float]:
    """Report stable regression metrics in traffic-volume units where applicable."""
    absolute_total = float(np.abs(actual).sum())
    return {
        "mae": round(float(mean_absolute_error(actual, predicted)), 2),
        "rmse": round(float(mean_squared_error(actual, predicted) ** 0.5), 2),
        "mse": round(float(mean_squared_error(actual, predicted)), 2),
        "r2": round(float(r2_score(actual, predicted)), 4),
        "wape": round(float(np.abs(actual - predicted).sum() / absolute_total * 100), 2)
        if absolute_total
        else 0.0,
    }


def fit_and_measure(
    model: object,
    train_features: pd.DataFrame,
    train_target: pd.Series,
    evaluation_features: pd.DataFrame,
    evaluation_target: pd.Series,
) -> tuple[object, dict[str, float]]:
    """Fit a candidate and measure validation quality plus practical cost."""
    started = perf_counter()
    model.fit(train_features, train_target)  # type: ignore[attr-defined]
    training_seconds = perf_counter() - started
    inference_started = perf_counter()
    predicted = np.maximum(0, model.predict(evaluation_features))  # type: ignore[attr-defined]
    inference_ms = (perf_counter() - inference_started) * 1000
    buffer = BytesIO()
    joblib.dump(model, buffer, compress=JOBLIB_COMPRESSION)
    result = regression_metrics(evaluation_target, np.asarray(predicted))
    result.update(
        {
            "training_seconds": round(training_seconds, 4),
            "inference_ms": round(inference_ms, 4),
            "artifact_kb": round(buffer.tell() / 1024, 2),
        }
    )
    return model, result


def evaluate_models_on_test(
    models: dict[str, object],
    test_features: pd.DataFrame,
    test_target: pd.Series,
) -> dict[str, dict[str, float]]:
    """Measure held-out test performance across already-selected models."""
    results: dict[str, dict[str, float]] = {}
    for name, fitted in models.items():
        started = perf_counter()
        predicted = np.maximum(0, fitted.predict(test_features))  # type: ignore[attr-defined]
        inference_ms = (perf_counter() - started) * 1000
        metrics_row = regression_metrics(test_target, np.asarray(predicted))
        metrics_row["inference_ms"] = round(inference_ms, 4)
        results[name] = metrics_row
    return results
