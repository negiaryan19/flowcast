"""Bounded validation-only study for the two mandatory Northline classification targets.

Never replaces serving artifacts or reads test labels for model selection. Results contain
aggregate evidence only. Candidate definitions are fixed before the first run.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score, f1_score, roc_auc_score
from threadpoolctl import threadpool_limits

from ml.northline.data import CLASSES
from ml.northline.features import fit_causal_features, split_partitions
from ml.northline.train import preprocess

TARGETS = {"congestion_level": ("macro_f1", .80), "accident_risk": ("roc_auc", .75)}


def candidate_specs():
    return {
        "balanced_extra_trees": ExtraTreesClassifier(
            n_estimators=160, max_depth=18, min_samples_leaf=12,
            max_features=.75, class_weight="balanced", n_jobs=2, random_state=42,
        ),
        "regularized_balanced_boosting": HistGradientBoostingClassifier(
            max_iter=180, max_leaf_nodes=15, min_samples_leaf=60,
            l2_regularization=15, learning_rate=.05, class_weight="balanced",
            early_stopping=False, random_state=42,
        ),
    }


def score(model, matrix, labels, target, multipliers=None):
    proba = model.predict_proba(matrix)
    if target == "accident_risk":
        positive = proba[:, list(model.classes_).index(1)]
        return {"roc_auc": float(roc_auc_score(labels, positive)),
                "pr_auc": float(average_precision_score(labels, positive)),
                "positive_rate": float(np.mean(labels))}
    if multipliers is not None:
        proba = proba * np.asarray(multipliers)
    predicted = np.asarray(model.classes_)[np.argmax(proba, axis=1)]
    return {"macro_f1": float(f1_score(labels, predicted, labels=range(4), average="macro"))}


def run(data_path, artifacts, output, horizons=(30, 60, 90, 120)):
    report = {
        "scope": "validation-only candidate screening; no test evaluation or model promotion",
        "seed": 42,
        "source_sha256": hashlib.sha256(data_path.read_bytes()).hexdigest(),
        "candidate_parameters": {
            name: model.get_params() for name, model in candidate_specs().items()
        },
        "horizons": {},
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n")
    observations = pd.read_csv(data_path)
    with threadpool_limits(limits=2):
        for horizon in horizons:
            frame, columns = fit_causal_features(observations, horizon)
            parts, boundaries = split_partitions(frame)
            horizon_result = {"boundaries": boundaries, "targets": {}}
            report["horizons"][str(horizon)] = horizon_result
            for target, (metric, required) in TARGETS.items():
                y = frame[f"target_{target}"]
                eligible = frame[[f"target_{target}", f"persistence_{target}",
                                  f"seasonal_{target}"]].notna().all(axis=1)
                if target == "congestion_level":
                    y = y.map({name: i for i, name in enumerate(CLASSES)})
                # Only train/validation indices enter any model or scorer.
                selected = {p: ids[eligible.loc[ids].to_numpy()] for p, ids in parts.items()
                            if p in ("train", "validation")}
                labels = {p: y.loc[ids].to_numpy(dtype=int) for p, ids in selected.items()}
                transformer = preprocess(columns)
                train_x = transformer.fit_transform(frame.loc[selected["train"], columns])
                val_frame = frame.loc[selected["validation"], columns]
                val_x = transformer.transform(val_frame)
                artifact_path = artifacts / f"h{horizon}" / f"{target}.joblib"
                incumbent = joblib.load(artifact_path)
                old_x = incumbent["preprocessor"].transform(val_frame)
                scores = {"incumbent": score(
                    incumbent["model"], old_x, labels["validation"], target,
                    incumbent.get("class_multipliers") if target == "congestion_level" else None,
                )}
                sha256_art = hashlib.sha256(artifact_path.read_bytes()).hexdigest()
                result = {
                    "metric": metric, "required": required,
                    "partition_counts": {p: len(ids) for p, ids in selected.items()},
                    "label_counts": {
                        p: dict(
                            zip(
                                *[a.tolist() for a in np.unique(v, return_counts=True)],
                                strict=True,
                            )
                        )
                        for p, v in labels.items()
                    },
                    "incumbent_artifact_sha256": sha256_art,
                    "validation": scores,
                }
                horizon_result["targets"][target] = result
                for name, candidate in candidate_specs().items():
                    started = time.monotonic()
                    candidate.fit(train_x, labels["train"])
                    scores[name] = {**score(candidate, val_x, labels["validation"], target),
                                    "fit_seconds": round(time.monotonic() - started, 2)}
                    output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
                    print(json.dumps({"horizon": horizon, "target": target,
                                      "candidate": name, "validation": scores[name]}), flush=True)
                winner = max(scores, key=lambda name: scores[name][metric])
                result.update(validation_winner=winner,
                              validation_threshold_met=scores[winner][metric] >= required,
                              promotion="not_performed")
                output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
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
