"""Fixed history-feature challengers; validation only, no serving artifact changes."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, f1_score, roc_auc_score
from threadpoolctl import threadpool_limits
from xgboost import XGBClassifier

from ml.northline.data import CLASSES
from ml.northline.estimators import OrdinalClassifier
from ml.northline.features import fit_causal_features, split_partitions
from ml.northline.history import add_history_profiles
from ml.northline.train import fit_class_multipliers, preprocess


def candidates(target):
    if target == "congestion_level":
        return {
            "history_ordinal": OrdinalClassifier(max_iter=250, max_leaf_nodes=31),
            "history_xgboost": XGBClassifier(
                n_estimators=350,
                max_depth=4,
                learning_rate=0.04,
                min_child_weight=25,
                subsample=0.85,
                colsample_bytree=0.85,
                reg_lambda=10,
                n_jobs=2,
                random_state=42,
            ),
        }
    return {
        "history_logistic": LogisticRegression(
            C=0.01,
            class_weight="balanced",
            max_iter=2000,
            random_state=42,
        ),
        "history_additive_boosting": HistGradientBoostingClassifier(
            max_iter=150,
            max_leaf_nodes=3,
            min_samples_leaf=200,
            l2_regularization=50,
            learning_rate=0.04,
            class_weight="balanced",
            early_stopping=False,
            random_state=42,
        ),
    }


def risk_columns(columns):
    """Lower-dimensional risk inputs, fixed before inspecting validation scores."""
    names = {
        "road_id",
        "weather_condition",
        "temperature",
        "rainfall",
        "visibility",
        "road_capacity",
        "public_holiday",
        "event_flag",
        "roadwork_flag",
        "share_hcv",
        "weekend",
        "peak_period",
        "calendar_24_sin",
        "calendar_24_cos",
        "calendar_7_sin",
        "calendar_7_cos",
        "rainfall_mean_4",
        "visibility_min_4",
    }
    return [c for c in columns if c in names or c.startswith("profile_")]


def measures(y, probabilities, target, multipliers=None):
    if target == "accident_risk":
        return {
            "roc_auc": float(roc_auc_score(y, probabilities[:, 1])),
            "pr_auc": float(average_precision_score(y, probabilities[:, 1])),
            "positive_rate": float(np.mean(y)),
        }
    weights = np.ones(4) if multipliers is None else np.asarray(multipliers)
    return {
        "macro_f1": float(
            f1_score(
                y, np.argmax(probabilities * weights, axis=1), labels=range(4), average="macro"
            )
        )
    }


def run(data_path, artifact_dir, output):
    observations = pd.read_csv(data_path)
    report = {
        "scope": "validation-only; historical test and calibration labels not scored",
        "selection_warning": (
            "Validation has been reused; independent new temporal data is required."
        ),
        "promotion": "not_performed",
        "seed": 42,
        "source_sha256": hashlib.sha256(data_path.read_bytes()).hexdigest(),
        "code_sha256": {
            p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
            for p in ("ml/northline/history.py", "scripts/evaluate_northline_history.py")
        },
        "candidate_parameters": {
            t: {
                n: {k: repr(v) for k, v in m.get_params().items()} for n, m in candidates(t).items()
            }
            for t in ("congestion_level", "accident_risk")
        },
        "horizons": {},
    }
    output.parent.mkdir(parents=True, exist_ok=True)

    def save():
        output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")

    save()
    with threadpool_limits(limits=2):
        for horizon in (30, 60, 90, 120):
            frame, original_columns = fit_causal_features(observations, horizon)
            frame, added_columns = add_history_profiles(frame, observations, horizon)
            parts, boundaries = split_partitions(frame)
            hresult = {"boundaries": boundaries, "targets": {}}
            report["horizons"][str(horizon)] = hresult
            for target in ("congestion_level", "accident_risk"):
                columns = original_columns + added_columns
                if target == "accident_risk":
                    columns = risk_columns(columns)
                eligible = (
                    frame[[f"target_{target}", f"persistence_{target}", f"seasonal_{target}"]]
                    .notna()
                    .all(axis=1)
                )
                ids = {
                    p: parts[p][eligible.loc[parts[p]].to_numpy()] for p in ("train", "validation")
                }
                labels = frame[f"target_{target}"]
                if target == "congestion_level":
                    labels = labels.map({name: i for i, name in enumerate(CLASSES)})
                y = {p: labels.loc[index].to_numpy(dtype=int) for p, index in ids.items()}
                required_classes = np.arange(4 if target == "congestion_level" else 2)
                if not np.array_equal(np.unique(y["train"]), required_classes):
                    raise ValueError(f"{target}: training cohort must contain every target class")
                transformer = preprocess(columns)
                xtrain = transformer.fit_transform(frame.loc[ids["train"], columns])
                xval = transformer.transform(frame.loc[ids["validation"], columns])
                old_path = artifact_dir / f"h{horizon}" / f"{target}.joblib"
                incumbent = joblib.load(old_path)
                if not np.array_equal(incumbent["model"].classes_, required_classes):
                    raise ValueError(f"{target}: incumbent probability class order is unsupported")
                old_x = incumbent["preprocessor"].transform(
                    frame.loc[ids["validation"], original_columns]
                )
                old_prob = incumbent["model"].predict_proba(old_x)
                results = {
                    "incumbent": measures(
                        y["validation"], old_prob, target, incumbent.get("class_multipliers")
                    )
                }
                result = {
                    "columns": columns,
                    "validation": results,
                    "incumbent_artifact_sha256": hashlib.sha256(old_path.read_bytes()).hexdigest(),
                    "counts": {
                        p: {
                            "rows": len(v),
                            "classes": {
                                str(k): int(n)
                                for k, n in zip(*np.unique(v, return_counts=True), strict=True)
                            },
                        }
                        for p, v in y.items()
                    },
                }
                hresult["targets"][target] = result
                for name, candidate in candidates(target).items():
                    started = time.monotonic()
                    candidate.fit(xtrain, y["train"])
                    proba = candidate.predict_proba(xval)
                    weights = None
                    if target == "congestion_level":
                        weights, _, _ = fit_class_multipliers(y["validation"], proba)
                    results[name] = {
                        **measures(y["validation"], proba, target, weights),
                        "class_multipliers": weights,
                        "fit_seconds": round(time.monotonic() - started, 2),
                    }
                    save()
                    print(
                        json.dumps(
                            {
                                "horizon": horizon,
                                "target": target,
                                "candidate": name,
                                "metrics": results[name],
                            }
                        ),
                        flush=True,
                    )
                metric, threshold = (
                    ("macro_f1", 0.8) if target == "congestion_level" else ("roc_auc", 0.75)
                )
                winner = max(results, key=lambda n: results[n][metric])
                result.update(
                    winner=winner,
                    required=threshold,
                    threshold_met=results[winner][metric] >= threshold,
                )
                save()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data", type=Path, default=Path("data/processed/northline/observations.csv")
    )
    parser.add_argument("--artifacts", type=Path, default=Path("artifacts/northline"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.data, args.artifacts, args.output)
