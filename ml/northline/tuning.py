"""Bounded, purged expanding-window hyperparameter search inside training only."""

import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.metrics import f1_score, roc_auc_score, root_mean_squared_error


def purged_folds(frame, train_indices):
    training = frame.loc[train_indices]
    times = np.sort(training.issue_time.unique())
    folds = []
    for start, end in ((0.5, 0.75), (0.75, 1.0)):
        boundary = pd.Timestamp(times[int(len(times) * start)])
        stop = (
            pd.Timestamp(times[-1]) + pd.Timedelta(minutes=30)
            if end == 1
            else pd.Timestamp(times[int(len(times) * end)])
        )
        fit = training.index[training.target_available_time.lt(boundary)].to_numpy()
        validation = training.index[
            training.issue_time.ge(boundary)
            & training.issue_time.lt(stop)
            & training.target_available_time.lt(stop)
        ].to_numpy()
        # Deterministic evenly-spaced subsampling bounds laptop search cost. Full final fit follows.
        fit = fit[np.linspace(0, len(fit) - 1, min(len(fit), 12000), dtype=int)]
        validation = validation[
            np.linspace(0, len(validation) - 1, min(len(validation), 6000), dtype=int)
        ]
        folds.append((fit, validation))
    return folds


def tune(model, name, folds, labels, classification, risk, vc_targets=None):
    options = [{}]
    if name in ("random_forest", "random_forest_balanced", "decision_tree", "xgboost"):
        if name == "xgboost" and risk:
            options += [
                {"max_depth": 2, "learning_rate": 0.05, "scale_pos_weight": 20.0},
                {
                    "max_depth": 2,
                    "learning_rate": 0.03,
                    "subsample": 0.8,
                    "colsample_bytree": 0.8,
                    "reg_lambda": 25.0,
                },
            ]
        elif name == "xgboost":
            options += [
                {"max_depth": 3},
                {
                    "n_estimators": 140,
                    "max_depth": 5,
                    "learning_rate": 0.06,
                    "subsample": 0.85,
                    "colsample_bytree": 0.8,
                },
            ]
        else:
            options += [{"max_depth": 8}]
    elif name in ("logistic", "logistic_balanced", "linear_svm", "linear_svm_calibrated"):
        options += [{"C": 0.002 if risk else 0.2}, {"C": 0.005 if risk else 1.0}]
    elif name in ("gradient_boosting", "gradient_boosting_balanced"):
        if risk:
            options += [
                {"max_depth": 2, "min_samples_leaf": 100, "l2_regularization": 50.0},
                {"max_depth": 3, "min_samples_leaf": 150, "l2_regularization": 100.0},
            ]
        else:
            options += [
                {"max_leaf_nodes": 15},
                {"max_leaf_nodes": 63, "min_samples_leaf": 30},
                {
                    "max_leaf_nodes": 47,
                    "min_samples_leaf": 25,
                    "l2_regularization": 2.0,
                    "learning_rate": 0.08,
                },
            ]
    elif name == "ordinal_gradient_boosting":
        options += [{"max_leaf_nodes": 31, "learning_rate": 0.05}]
    elif name in ("vc_gradient_boosting", "vc_xgboost"):
        options += (
            [{"max_depth": 4, "n_estimators": 160}]
            if name == "vc_xgboost"
            else [{"max_leaf_nodes": 47, "max_iter": 160}]
        )
    elif name == "balanced_bagging":
        options += [
            {"neg_ratio": 3, "l2_regularization": 20.0},
            {"neg_ratio": 5, "l2_regularization": 40.0},
        ]
    elif name == "numpy_gradient_descent":
        options += [{"learning_rate": 0.002}]
    reports = []
    for parameters in options:
        values = []
        for x_train, x_validation, train_index, validation_index in folds:
            candidate = clone(model).set_params(**parameters)
            y_train = labels.loc[train_index].to_numpy(dtype=int if classification else float)
            y_validation = labels.loc[validation_index].to_numpy(
                dtype=int if classification else float
            )
            if vc_targets is not None and name in ("vc_gradient_boosting", "vc_xgboost"):
                candidate.fit(
                    x_train, y_train, vc_target=vc_targets.loc[train_index].to_numpy(dtype=float)
                )
            else:
                candidate.fit(x_train, y_train)
            if risk and hasattr(candidate, "predict_proba"):
                score = -roc_auc_score(y_validation, candidate.predict_proba(x_validation)[:, 1])
            elif classification:
                score = -f1_score(
                    y_validation, candidate.predict(x_validation), average="macro", zero_division=0
                )
            else:
                score = root_mean_squared_error(y_validation, candidate.predict(x_validation))
            values.append(float(score))
        reports.append(
            {
                "parameters": parameters,
                "fold_objectives": values,
                "mean_objective": float(np.mean(values)),
                "std_objective": float(np.std(values)),
            }
        )
    chosen = min(reports, key=lambda item: item["mean_objective"])
    return clone(model).set_params(**chosen["parameters"]), reports
