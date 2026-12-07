"""Deterministic pooled-segment classical benchmark, selected on validation only."""

import argparse
import json
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import (
    HistGradientBoostingClassifier,
    HistGradientBoostingRegressor,
    RandomForestClassifier,
    RandomForestRegressor,
)
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    mean_absolute_error,
    precision_recall_curve,
    precision_score,
    r2_score,
    recall_score,
    roc_auc_score,
    root_mean_squared_error,
)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.svm import LinearSVC
from sklearn.tree import DecisionTreeClassifier, DecisionTreeRegressor
from threadpoolctl import threadpool_limits

from ml.northline import HORIZONS_MINUTES
from ml.northline.data import CLASSES
from ml.northline.estimators import (
    CalibratedLinearSVC,
    LinearGradientDescent,
    OrdinalClassifier,
    PlattRiskCalibrator,
    UndersampledBaggingClassifier,
    VCBinnedClassifier,
)
from ml.northline.features import TARGETS, fit_causal_features, split_partitions
from ml.northline.tuning import purged_folds, tune


def preprocess(columns):
    categorical = ["road_id", "weather_condition"]
    numeric = [column for column in columns if column not in categorical]
    return ColumnTransformer(
        [
            (
                "numeric",
                make_pipeline(
                    SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True),
                    StandardScaler(),
                ),
                numeric,
            ),
            (
                "categorical",
                make_pipeline(
                    SimpleImputer(strategy="constant", fill_value="unknown"),
                    OneHotEncoder(handle_unknown="ignore", sparse_output=False),
                ),
                categorical,
            ),
        ]
    )


def metrics(y, prediction, classification=False, probabilities=None, risk=False):
    result = {"sample_count": len(y)}
    if not classification:
        result.update(
            mae=float(mean_absolute_error(y, prediction)),
            rmse=float(root_mean_squared_error(y, prediction)),
            r2=float(r2_score(y, prediction)),
            wape=float(np.sum(np.abs(y - prediction)) / max(np.abs(y).sum(), 1) * 100),
            mape_nonzero=float(np.mean(np.abs((y[y != 0] - prediction[y != 0]) / y[y != 0])) * 100),
        )
    else:
        labels = [0, 1] if risk else list(range(4))
        result.update(
            precision=float(
                precision_score(y, prediction, average="macro", labels=labels, zero_division=0)
            ),
            recall=float(
                recall_score(y, prediction, average="macro", labels=labels, zero_division=0)
            ),
            macro_f1=float(
                f1_score(y, prediction, average="macro", labels=labels, zero_division=0)
            ),
            confusion_matrix=confusion_matrix(y, prediction, labels=labels).tolist(),
        )
        if risk and probabilities is not None:
            result["brier"] = float(brier_score_loss(y, probabilities))
            result["positive_rate"] = float(np.mean(y))
            result["positive_precision"] = float(precision_score(y, prediction, zero_division=0))
            result["positive_recall"] = float(recall_score(y, prediction, zero_division=0))
            result["positive_f1"] = float(f1_score(y, prediction, zero_division=0))
            if len(np.unique(y)) == 2:
                result["roc_auc"] = float(roc_auc_score(y, probabilities))
                result["pr_auc"] = float(average_precision_score(y, probabilities))
    return result


def select_risk_threshold(y, probabilities):
    """Select binary risk threshold maximizing positive-class F1 on validation only."""
    y_arr = np.asarray(y, dtype=int)
    probs = np.asarray(probabilities, dtype=float)
    if len(np.unique(y_arr)) < 2:
        return 0.5
    precision, recall, thresholds = precision_recall_curve(y_arr, probs)
    if len(thresholds) == 0:
        return 0.5
    f1 = 2 * precision[:-1] * recall[:-1] / np.maximum(precision[:-1] + recall[:-1], 1e-12)
    best = int(np.argmax(f1))
    return float(np.clip(thresholds[best], 0.01, 0.99))


def apply_class_multipliers(probabilities, multipliers):
    scores = np.asarray(probabilities, dtype=float) * np.asarray(multipliers, dtype=float)
    return np.argmax(scores, axis=1)


def fit_class_multipliers(y, probabilities):
    """Coordinate-search class multipliers maximizing validation macro-F1 only."""
    proba = np.asarray(probabilities, dtype=float)
    labels = list(range(proba.shape[1]))
    weights = np.ones(proba.shape[1], dtype=float)
    baseline = float(f1_score(y, np.argmax(proba, axis=1), average="macro", zero_division=0))
    best = baseline
    grid = np.linspace(0.75, 1.35, 13)
    for _ in range(2):
        improved = False
        for idx in labels:
            current = weights[idx]
            for factor in grid:
                trial = weights.copy()
                trial[idx] = factor
                score = float(
                    f1_score(
                        y,
                        apply_class_multipliers(proba, trial),
                        average="macro",
                        labels=labels,
                        zero_division=0,
                    )
                )
                if score > best + 1e-6:
                    best = score
                    weights[idx] = float(factor)
                    improved = True
            if weights[idx] == current and abs(current - 1.0) < 1e-9:
                weights[idx] = 1.0
        if not improved:
            break
    if best <= baseline + 0.004:
        weights = np.ones(proba.shape[1], dtype=float)
        best = baseline
    return [round(float(w), 4) for w in weights], baseline, best


def candidates(classification, include_xgboost=True, congestion=False, risk=False):
    if classification:
        models = {
            "logistic": LogisticRegression(max_iter=2000, tol=1e-3),
            "decision_tree": DecisionTreeClassifier(
                max_depth=10, min_samples_leaf=20, random_state=42
            ),
            "random_forest": RandomForestClassifier(
                n_estimators=40, max_depth=12, min_samples_leaf=15, n_jobs=4, random_state=42
            ),
            "gradient_boosting": HistGradientBoostingClassifier(
                max_iter=180 if congestion else 60, random_state=42
            ),
            "linear_svm": LinearSVC(dual=False, max_iter=1500, tol=1e-3, random_state=42),
        }
        if congestion or risk:
            models.update(
                {
                    "logistic_balanced": LogisticRegression(
                        max_iter=2000, tol=1e-3, class_weight="balanced"
                    ),
                    "random_forest_balanced": RandomForestClassifier(
                        n_estimators=50,
                        max_depth=5 if risk else 14,
                        min_samples_leaf=50 if risk else 10,
                        class_weight="balanced_subsample",
                        n_jobs=4,
                        random_state=42,
                    ),
                    "gradient_boosting_balanced": HistGradientBoostingClassifier(
                        max_iter=80 if risk else 180,
                        max_depth=3 if risk else None,
                        min_samples_leaf=80 if risk else 20,
                        l2_regularization=20.0 if risk else 0.0,
                        class_weight="balanced",
                        random_state=42,
                    ),
                }
            )
        if congestion:
            models["ordinal_gradient_boosting"] = OrdinalClassifier()
            models["vc_gradient_boosting"] = VCBinnedClassifier(use_xgboost=False)
        if risk:
            models["linear_svm_calibrated"] = CalibratedLinearSVC(
                C=0.01, class_weight="balanced", max_iter=2000, random_state=42
            )
            models["balanced_bagging"] = UndersampledBaggingClassifier()
    else:
        models = {
            "linear": LinearRegression(),
            "numpy_gradient_descent": LinearGradientDescent(),
            "decision_tree": DecisionTreeRegressor(
                max_depth=10, min_samples_leaf=20, random_state=42
            ),
            "random_forest": RandomForestRegressor(
                n_estimators=40,
                max_depth=12,
                min_samples_leaf=15,
                max_features=0.35,
                n_jobs=4,
                random_state=42,
            ),
            "gradient_boosting": HistGradientBoostingRegressor(max_iter=120, random_state=42),
        }
    if include_xgboost:
        from xgboost import XGBClassifier, XGBRegressor

        constructor = XGBClassifier if classification else XGBRegressor
        models["xgboost"] = constructor(n_estimators=60, max_depth=5, n_jobs=4, random_state=42)
        if congestion and classification:
            models["vc_xgboost"] = VCBinnedClassifier(use_xgboost=True)
    return models


def train_horizon(observations, horizon, output, targets=TARGETS):
    frame, columns = fit_causal_features(observations, horizon)
    partitions, boundaries = split_partitions(frame)
    eval_path = output / "evaluation.json"
    pred_path = output / "test_predictions.csv"
    report = (
        json.loads(eval_path.read_text())
        if tuple(targets) != TARGETS and eval_path.exists()
        else {
            "horizon_minutes": horizon,
            "boundaries": boundaries,
            "targets": {},
            "version": f"northline-1-h{horizon}",
            "target_semantics": "window start at issue + horizon; available 30 minutes later",
        }
    )
    output.mkdir(parents=True, exist_ok=True)
    predictions = []
    for target in targets:
        classification = target in ("congestion_level", "accident_risk")
        risk = target == "accident_risk"
        y = frame[f"target_{target}"].copy()
        persistence = frame[f"persistence_{target}"].copy()
        seasonal = frame[f"seasonal_{target}"].copy()
        if target == "congestion_level":
            mapping = {name: index for index, name in enumerate(CLASSES)}
            y, persistence, seasonal = [value.map(mapping) for value in (y, persistence, seasonal)]
            vc_targets = frame["target_traffic_volume"] / (frame["road_capacity"] / 2.0)
        else:
            vc_targets = None
        # Same eligible cohorts for every candidate and both baselines.
        eligible = y.notna() & persistence.notna() & seasonal.notna()
        selected = {
            name: index[eligible.loc[index].to_numpy()] for name, index in partitions.items()
        }
        if any(len(index) == 0 for index in selected.values()):
            raise ValueError(f"Insufficient samples for {target} horizon {horizon}")
        transformer = preprocess(columns)
        x = {"train": transformer.fit_transform(frame.loc[selected["train"], columns])}
        x.update(
            {
                name: transformer.transform(frame.loc[index, columns])
                for name, index in selected.items()
                if name != "train"
            }
        )
        labels = {
            name: y.loc[index].to_numpy(dtype=int if classification else float)
            for name, index in selected.items()
        }
        fold_data = []
        for fit_index, validation_index in purged_folds(frame, selected["train"]):
            fold_preprocessor = preprocess(columns)
            fold_data.append(
                (
                    fold_preprocessor.fit_transform(frame.loc[fit_index, columns]),
                    fold_preprocessor.transform(frame.loc[validation_index, columns]),
                    fit_index,
                    validation_index,
                )
            )
        benchmark = {}
        fitted = {}
        for name, model in {
            "persistence": None,
            "weekly_seasonal": None,
            **candidates(classification, congestion=target == "congestion_level", risk=risk),
        }.items():
            started = time.perf_counter()
            cv_report = []
            if model is not None:
                model, cv_report = tune(
                    model, name, fold_data, y, classification, risk, vc_targets=vc_targets
                )
                if vc_targets is not None and name in ("vc_gradient_boosting", "vc_xgboost"):
                    model.fit(
                        x["train"],
                        labels["train"],
                        vc_target=vc_targets.loc[selected["train"]].to_numpy(dtype=float),
                    )
                else:
                    model.fit(x["train"], labels["train"])
                fitted[name] = model
            scores = {}
            for partition in ("validation", "test"):
                index = selected[partition]
                probability = None
                if model is None:
                    predicted = (
                        (persistence if name == "persistence" else seasonal).loc[index].to_numpy()
                    )
                    if risk:
                        probability = predicted
                else:
                    predicted = model.predict(x[partition])
                    if risk and hasattr(model, "predict_proba"):
                        probability = model.predict_proba(x[partition])[:, 1]
                scores[partition] = metrics(
                    labels[partition], predicted, classification, probability, risk
                )
            scores["fit_and_evaluation_seconds"] = round(time.perf_counter() - started, 3)
            scores["training_cv"] = cv_report
            scores["parameters"] = (
                {key: repr(value) for key, value in model.get_params().items()}
                if model is not None
                else {}
            )
            benchmark[name] = scores
            print(f"h{horizon} {target} {name}: {scores['validation']}", flush=True)

        # Risk ranking follows the PRD's primary metric; Brier remains a diagnostic.
        def objective(name, benchmark=benchmark, risk=risk, classification=classification):
            score = benchmark[name]["validation"]
            if risk:
                return -score.get("roc_auc", -np.inf)
            return -score["macro_f1"] if classification else score["rmse"]

        champion = min(benchmark, key=objective)
        model = fitted.get(champion)
        class_multipliers = None
        threshold_info = {}
        probability_calibrator = None
        risk_threshold = None
        if target == "congestion_level" and model is not None and hasattr(model, "predict_proba"):
            val_proba = model.predict_proba(x["validation"])
            class_multipliers, val_raw, val_tuned = fit_class_multipliers(
                labels["validation"], val_proba
            )
            test_proba = model.predict_proba(x["test"])
            raw_test = benchmark[champion]["test"]
            tuned_pred = apply_class_multipliers(test_proba, class_multipliers)
            tuned_test = metrics(labels["test"], tuned_pred, classification=True)
            benchmark[champion]["test_uncalibrated"] = raw_test
            benchmark[champion]["test"] = tuned_test
            threshold_info = {
                "multipliers": class_multipliers,
                "validation_raw_macro_f1": val_raw,
                "validation_tuned_macro_f1": val_tuned,
                "test_raw_macro_f1": raw_test["macro_f1"],
                "test_tuned_macro_f1": tuned_test["macro_f1"],
            }
        elif risk and model is not None and hasattr(model, "predict_proba"):
            cal_raw = model.predict_proba(x["calibration"])[:, 1]
            val_raw = model.predict_proba(x["validation"])[:, 1]
            test_raw = model.predict_proba(x["test"])[:, 1]
            probability_calibrator = PlattRiskCalibrator().fit(labels["calibration"], cal_raw)
            val_cal = probability_calibrator.predict_proba(val_raw)
            test_cal = probability_calibrator.predict_proba(test_raw)
            risk_threshold = select_risk_threshold(labels["validation"], val_cal)
            raw_test = benchmark[champion]["test"]
            cal_pred = (test_cal >= risk_threshold).astype(int)
            cal_test = metrics(
                labels["test"], cal_pred, classification=True, probabilities=test_cal, risk=True
            )
            benchmark[champion]["test_uncalibrated"] = raw_test
            benchmark[champion]["test"] = cal_test
            threshold_info = {
                "operating_threshold": risk_threshold,
                "uncalibrated_brier": raw_test.get("brier"),
                "calibrated_brier": cal_test.get("brier"),
                "roc_auc": cal_test.get("roc_auc"),
                "pr_auc": cal_test.get("pr_auc"),
            }

        def predict(
            partition,
            model=model,
            x=x,
            persistence=persistence,
            champion=champion,
            seasonal=seasonal,
            selected=selected,
            class_multipliers=class_multipliers,
            probability_calibrator=probability_calibrator,
            risk=risk,
            risk_threshold=risk_threshold,
        ):
            if model is not None:
                if class_multipliers is not None and hasattr(model, "predict_proba"):
                    return apply_class_multipliers(
                        model.predict_proba(x[partition]), class_multipliers
                    )
                if risk and probability_calibrator is not None and hasattr(model, "predict_proba"):
                    cal = probability_calibrator.predict_proba(
                        model.predict_proba(x[partition])[:, 1]
                    )
                    return (cal >= (risk_threshold or 0.5)).astype(int)
                return model.predict(x[partition])
            return (
                (persistence if champion == "persistence" else seasonal)
                .loc[selected[partition]]
                .to_numpy()
            )

        interval_report, radii = {}, {}
        predicted_test = predict("test")
        if not classification:
            residuals = np.abs(labels["calibration"] - predict("calibration"))
            for coverage in (0.8, 0.9, 0.95):
                quantile = min(1, np.ceil((len(residuals) + 1) * coverage) / len(residuals))
                radius = float(np.quantile(residuals, quantile, method="higher"))
                radii[str(coverage)] = radius
                interval_report[str(coverage)] = {
                    "coverage": float(np.mean(np.abs(labels["test"] - predicted_test) <= radius)),
                    "mean_width": 2 * radius,
                    "calibration_count": len(residuals),
                }
        subgroup = {}
        test = frame.loc[selected["test"]]
        test_probabilities = None
        if risk and model is not None and hasattr(model, "predict_proba"):
            raw_p = model.predict_proba(x["test"])[:, 1]
            test_probabilities = (
                probability_calibrator.predict_proba(raw_p)
                if probability_calibrator is not None
                else raw_p
            )
        for road in test.road_id.unique():
            mask = test.road_id.eq(road).to_numpy()
            subgroup[road] = metrics(
                labels["test"][mask],
                predicted_test[mask],
                classification,
                probabilities=None if test_probabilities is None else test_probabilities[mask],
                risk=risk,
            )
        report["targets"][target] = {
            "champion": champion,
            "candidates": benchmark,
            "intervals": interval_report,
            "threshold_tuning": threshold_info,
            "segments": subgroup,
            "partition_counts": {k: len(v) for k, v in selected.items()},
        }
        artifact = {
            "model": model,
            "preprocessor": transformer,
            "features": columns,
            "champion": champion,
            "target": target,
            "horizon_minutes": horizon,
            "version": report["version"],
            "interval_radii": radii,
            "class_multipliers": class_multipliers,
            "probability_calibrator": probability_calibrator,
            "risk_threshold": risk_threshold,
            "boundaries": boundaries,
            "classification": classification,
        }
        joblib.dump(artifact, output / f"{target}.joblib", compress=3)
        example = test[["road_id", "issue_time", "target_time"]].copy()
        example["target"] = target
        example["observed"] = labels["test"]
        example["forecast"] = predicted_test
        predictions.append(example)
    new_pred = pd.concat(predictions)
    if tuple(targets) != TARGETS and pred_path.exists():
        existing = pd.read_csv(pred_path)
        existing = existing.loc[~existing.target.isin(targets)]
        new_pred = pd.concat([existing, new_pred], ignore_index=True)
    new_pred.to_csv(pred_path, index=False)
    eval_path.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data", type=Path, default=Path("data/processed/northline/observations.csv")
    )
    parser.add_argument("--output", type=Path, default=Path("artifacts/northline"))
    parser.add_argument("--horizons", type=int, nargs="+", default=list(HORIZONS_MINUTES))
    parser.add_argument("--targets", nargs="+", choices=list(TARGETS), default=list(TARGETS))
    args = parser.parse_args()
    observations = pd.read_csv(args.data)
    with threadpool_limits(limits=2):
        for horizon in args.horizons:
            train_horizon(observations, horizon, args.output / f"h{horizon}", tuple(args.targets))


if __name__ == "__main__":
    main()
