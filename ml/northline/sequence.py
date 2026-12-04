"""Random-initialized recurrent volume benchmarks on the classical test cohorts."""

import argparse
import copy
import importlib
import importlib.util
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

if importlib.util.find_spec("xgboost") is not None:
    # Bind XGBoost OpenMP before PyTorch on macOS ARM64 to avoid dual-libomp segfaults.
    importlib.import_module("xgboost")

import torch  # noqa: E402
from torch import nn  # noqa: E402
from torch.utils.data import DataLoader, Dataset  # noqa: E402

from ml.northline import HORIZONS_MINUTES
from ml.northline.features import build_features, sequence_indices, split_partitions
from ml.northline.train import metrics, preprocess


class WindowDataset(Dataset):
    """Materialize only a minibatch of windows, not the full overlapping tensor."""

    def __init__(self, x, y, windows):
        self.x, self.y, self.windows = x, y, windows

    def __len__(self):
        return len(self.windows)

    def __getitem__(self, index):
        window = self.windows[index]
        return self.x[window], self.y[window[-1]]


class RecurrentForecaster(nn.Module):
    def __init__(self, input_size, kind="lstm", hidden_size=24):
        super().__init__()
        self.kind = kind
        recurrent = nn.GRU if kind == "gru" else nn.LSTM
        self.recurrent = recurrent(
            input_size, hidden_size, num_layers=1, batch_first=True, bidirectional=kind == "bilstm"
        )
        self.head = nn.Sequential(
            nn.Dropout(0.15), nn.Linear(hidden_size * (2 if kind == "bilstm" else 1), 1)
        )

    def forward(self, x):
        _, hidden = self.recurrent(x)
        if self.kind != "gru":
            hidden = hidden[0]
        state = torch.cat([hidden[-2], hidden[-1]], dim=1) if self.kind == "bilstm" else hidden[-1]
        return self.head(state).squeeze(-1)


def fit_network(loaders, input_size, kind, hidden_size, learning_rate, epochs):
    torch.manual_seed(42)
    network = RecurrentForecaster(input_size, kind, hidden_size)
    optimizer = torch.optim.Adam(network.parameters(), lr=learning_rate, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(optimizer, patience=1, factor=0.5)
    best_loss, patience, best = float("inf"), 0, None
    curve = []
    for epoch in range(epochs):
        network.train()
        total, count = 0.0, 0
        for batch, target in loaders["train"]:
            optimizer.zero_grad()
            loss = nn.functional.mse_loss(network(batch), target)
            loss.backward()
            nn.utils.clip_grad_norm_(network.parameters(), 1)
            optimizer.step()
            total += loss.item() * len(target)
            count += len(target)
        network.eval()
        validation, validation_count = 0.0, 0
        with torch.no_grad():
            for batch, target in loaders["validation"]:
                validation += nn.functional.mse_loss(network(batch), target, reduction="sum").item()
                validation_count += len(target)
        validation /= validation_count
        curve.append(
            {
                "epoch": epoch + 1,
                "training_mse_scaled": total / count,
                "validation_mse_scaled": validation,
            }
        )
        scheduler.step(validation)
        print(
            f"{kind} hidden={hidden_size} epoch={epoch + 1} validation={validation:.5f}", flush=True
        )
        if validation < best_loss:
            best_loss, patience, best = validation, 0, copy.deepcopy(network.state_dict())
        else:
            patience += 1
            if patience >= 3:
                break
    network.load_state_dict(best)
    return network, curve, best_loss


def train_sequences(observations, horizon, output, epochs=8, length=12):
    torch.set_num_threads(2)
    torch.use_deterministic_algorithms(True)
    frame, columns = build_features(observations, horizon)
    partitions, boundaries = split_partitions(frame)
    eligible = (
        frame[["target_traffic_volume", "persistence_traffic_volume", "seasonal_traffic_volume"]]
        .notna()
        .all(axis=1)
    )
    selected = {name: index[eligible.loc[index].to_numpy()] for name, index in partitions.items()}
    transformer = preprocess(columns)
    transformer.fit(frame.loc[selected["train"], columns])
    x = transformer.transform(frame[columns]).astype(np.float32)
    raw_y = frame.target_traffic_volume.to_numpy(dtype=np.float32)
    mean, scale = float(np.mean(raw_y[selected["train"]])), float(np.std(raw_y[selected["train"]]))
    y = (raw_y - mean) / max(scale, 1)
    windows = sequence_indices(frame, length)
    loaders = {}
    for name, index in selected.items():
        subset = windows[np.isin(windows[:, -1], index)]
        if not np.array_equal(np.sort(subset[:, -1]), np.sort(index)):
            raise ValueError("Sequence cohort differs from classical cohort")
        loaders[name] = DataLoader(WindowDataset(x, y, subset), batch_size=512, shuffle=False)
    output.mkdir(parents=True, exist_ok=True)
    results = {
        "horizon_minutes": horizon,
        "boundaries": boundaries,
        "length": length,
        "target_mean": mean,
        "target_scale": scale,
        "models": {},
    }
    for kind in ("lstm", "gru", "bilstm"):
        trials = []
        for hidden_size, learning_rate in ((24, 0.003), (16, 0.001)):
            candidate, curve, validation = fit_network(
                loaders, x.shape[1], kind, hidden_size, learning_rate, epochs
            )
            trials.append(
                {
                    "network": candidate,
                    "training_curve": curve,
                    "best_validation_scaled_mse": validation,
                    "hidden_size": hidden_size,
                    "learning_rate": learning_rate,
                }
            )
        winner = min(trials, key=lambda item: item["best_validation_scaled_mse"])
        network, curve, best_loss = (
            winner["network"],
            winner["training_curve"],
            winner["best_validation_scaled_mse"],
        )
        best = network.state_dict()
        network.eval()
        scores, outputs = {}, {}
        with torch.no_grad():
            for name in ("validation", "calibration", "test"):
                predicted, observed = [], []
                for batch, target in loaders[name]:
                    predicted.extend((network(batch).numpy() * scale + mean).tolist())
                    observed.extend((target.numpy() * scale + mean).tolist())
                outputs[name] = (np.asarray(observed), np.asarray(predicted))
                scores[name] = metrics(*outputs[name])
        errors = np.abs(outputs["calibration"][0] - outputs["calibration"][1])
        radius = float(
            np.quantile(
                errors, min(1, np.ceil((len(errors) + 1) * 0.9) / len(errors)), method="higher"
            )
        )
        scores["test"]["coverage_90"] = float(
            np.mean(np.abs(outputs["test"][0] - outputs["test"][1]) <= radius)
        )
        scores["test"]["interval_width_90"] = radius * 2
        results["models"][kind] = {
            "scores": scores,
            "training_curve": curve,
            "best_validation_scaled_mse": best_loss,
            "hyperparameter_trials": [
                {key: value for key, value in trial.items() if key != "network"} for trial in trials
            ],
            "hidden_size": winner["hidden_size"],
        }
        torch.save(
            {
                "state_dict": best,
                "input_size": x.shape[1],
                "kind": kind,
                "hidden_size": winner["hidden_size"],
                "length": length,
                "mean": mean,
                "scale": scale,
                "horizon_minutes": horizon,
                "radius_90": radius,
            },
            output / f"{kind}.pt",
        )
    joblib.dump(transformer, output / "preprocessor.joblib", compress=3)
    (output / "evaluation.json").write_text(json.dumps(results, indent=2, allow_nan=False) + "\n")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data", type=Path, default=Path("data/processed/northline/observations.csv")
    )
    parser.add_argument("--output", type=Path, default=Path("artifacts/northline"))
    parser.add_argument("--epochs", type=int, default=8)
    parser.add_argument("--horizons", type=int, nargs="+", default=list(HORIZONS_MINUTES))
    args = parser.parse_args()
    observations = pd.read_csv(args.data)
    for horizon in args.horizons:
        train_sequences(
            observations, horizon, args.output / f"h{horizon}" / "sequences", args.epochs
        )


if __name__ == "__main__":
    main()
