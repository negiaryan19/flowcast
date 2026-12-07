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

torch.set_num_threads(1)
from sklearn.compose import ColumnTransformer  # noqa: E402
from sklearn.impute import SimpleImputer  # noqa: E402
from sklearn.pipeline import make_pipeline  # noqa: E402
from sklearn.preprocessing import MinMaxScaler, OneHotEncoder, StandardScaler  # noqa: E402
from torch import nn  # noqa: E402
from torch.utils.data import (  # noqa: E402
    BatchSampler,
    DataLoader,
    Dataset,
    RandomSampler,
    SequentialSampler,
)

from ml.northline import HORIZONS_MINUTES  # noqa: E402
from ml.northline.data import CLASSES  # noqa: E402
from ml.northline.features import (  # noqa: E402
    fit_causal_features,
    sequence_indices,
    split_partitions,
)
from ml.northline.train import metrics  # noqa: E402


def sequence_preprocess(columns):
    """Min-max normalize bounded share/occupancy/flag columns and z-score unbounded features."""
    categorical = ["road_id", "weather_condition"]
    bounded = [
        c
        for c in columns
        if c not in categorical
        and (
            c.startswith(
                (
                    "occupancy",
                    "share_",
                    "vc_ratio",
                    "volume_capacity_ratio",
                    "target_yesterday_vc",
                    "target_lastweek_vc",
                    "expected_vc_from_ramp",
                    "expected_vc_from_week_ramp",
                    "diurnal_vc_avg",
                    "diurnal_expected_avg_ramp",
                )
            )
            or c
            in (
                "rain_flag",
                "low_visibility",
                "weekend",
                "peak_period",
                "holiday_peak",
                "severe_vc_lag0",
            )
        )
    ]
    unbounded = [c for c in columns if c not in categorical and c not in bounded]
    return ColumnTransformer(
        [
            (
                "unbounded",
                make_pipeline(
                    SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True),
                    StandardScaler(),
                ),
                unbounded,
            ),
            (
                "bounded",
                make_pipeline(
                    SimpleImputer(strategy="median", keep_empty_features=True),
                    MinMaxScaler(feature_range=(0, 1)),
                ),
                bounded,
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


class WindowDataset(Dataset):
    """Materialize only a minibatch of windows, not the full overlapping tensor."""

    def __init__(self, x, y, windows, congestion=None):
        self.x, self.y, self.windows, self.congestion = x, y, windows, congestion

    def __len__(self):
        return len(self.windows)

    def __getitem__(self, index):
        if isinstance(index, (list, tuple, np.ndarray)):
            batch_win = self.windows[np.asarray(index)]
            bx = torch.from_numpy(self.x[batch_win])
            by = torch.from_numpy(self.y[batch_win[:, -1]])
            if self.congestion is None:
                return bx, by
            return bx, by, torch.from_numpy(self.congestion[batch_win[:, -1]])
        window = self.windows[index]
        if self.congestion is None:
            return self.x[window], self.y[window[-1]]
        return self.x[window], self.y[window[-1]], self.congestion[window[-1]]


class CausalConvBlock(nn.Module):
    """1D dilated convolution padded strictly on the past side (causal)."""

    def __init__(self, channels, kernel_size=3, dilation=1, dropout=0.15):
        super().__init__()
        self.pad = (kernel_size - 1) * dilation
        self.conv1 = nn.Conv1d(channels, channels, kernel_size, dilation=dilation)
        self.conv2 = nn.Conv1d(channels, channels, kernel_size, dilation=dilation)
        self.act = nn.SiLU()
        self.drop = nn.Dropout(dropout)

    def forward(self, x):
        residual = x
        h = nn.functional.pad(x, (self.pad, 0))
        h = self.drop(self.act(self.conv1(h)))
        h = nn.functional.pad(h, (self.pad, 0))
        h = self.drop(self.act(self.conv2(h)))
        return h + residual


class TemporalConvNet(nn.Module):
    """Causal dilated TCN sequence benchmark matching PRD Section 12.1 stretch option."""

    def __init__(
        self, input_size, hidden_size=48, num_layers=2, kernel_size=3, dropout=0.15, residual=True
    ):
        super().__init__()
        self.input_proj = nn.Sequential(
            nn.Linear(input_size, hidden_size), nn.LayerNorm(hidden_size), nn.SiLU()
        )
        self.blocks = nn.Sequential(
            *[
                CausalConvBlock(
                    hidden_size, kernel_size=kernel_size, dilation=2**idx, dropout=dropout
                )
                for idx in range(num_layers)
            ]
        )
        self.head = nn.Linear(hidden_size, 1)
        self.skip = nn.Linear(input_size, 1) if residual else None

    def forward_sequence(self, x):
        h = self.input_proj(x).transpose(1, 2)
        h = self.blocks(h).transpose(1, 2)
        out = self.head(h).squeeze(-1)
        if self.skip is not None:
            out = out + self.skip(x).squeeze(-1)
        return out

    def forward(self, x):
        return self.forward_sequence(x)[:, -1]


class MultiTaskRecurrentForecaster(nn.Module):
    """Dual-head LSTM jointly predicting next-window volume and 4-class congestion logits."""

    def __init__(
        self, input_size, hidden_size=48, num_layers=1, num_classes=4, dropout=0.15, residual=True
    ):
        super().__init__()
        self.input_proj = nn.Sequential(
            nn.Linear(input_size, hidden_size), nn.LayerNorm(hidden_size), nn.SiLU()
        )
        self.recurrent = nn.LSTM(
            hidden_size,
            hidden_size,
            num_layers=num_layers,
            batch_first=True,
            dropout=dropout if num_layers > 1 else 0.0,
        )
        self.drop = nn.Dropout(dropout)
        self.volume_head = nn.Linear(hidden_size, 1)
        self.congestion_head = nn.Linear(hidden_size, num_classes)
        self.skip = nn.Linear(input_size, 1) if residual else None

    def forward(self, x):
        projected = self.input_proj(x)
        _, (hidden, _) = self.recurrent(projected)
        state = self.drop(hidden[-1])
        volume = self.volume_head(state).squeeze(-1)
        if self.skip is not None:
            volume = volume + self.skip(x[:, -1, :]).squeeze(-1)
        congestion_logits = self.congestion_head(state)
        return volume, congestion_logits


class RecurrentForecaster(nn.Module):
    def __init__(
        self, input_size, kind="lstm", hidden_size=48, num_layers=1, dropout=0.15, residual=True
    ):
        super().__init__()
        self.kind = kind
        self.residual = residual
        self.input_proj = nn.Sequential(
            nn.Linear(input_size, hidden_size), nn.LayerNorm(hidden_size), nn.SiLU()
        )
        recurrent = nn.GRU if kind == "gru" else nn.LSTM
        self.recurrent = recurrent(
            hidden_size,
            hidden_size,
            num_layers=num_layers,
            batch_first=True,
            dropout=dropout if num_layers > 1 else 0.0,
            bidirectional=kind == "bilstm",
        )
        width = hidden_size * (2 if kind == "bilstm" else 1)
        self.head = nn.Sequential(nn.Dropout(dropout), nn.Linear(width, 1))
        self.skip = nn.Linear(input_size, 1) if residual else None

    def forward(self, x):
        projected = self.input_proj(x)
        _, hidden = self.recurrent(projected)
        if self.kind != "gru":
            hidden = hidden[0]
        state = torch.cat([hidden[-2], hidden[-1]], dim=1) if self.kind == "bilstm" else hidden[-1]
        out = self.head(state).squeeze(-1)
        if self.skip is not None:
            out = out + self.skip(x[:, -1, :]).squeeze(-1)
        return out


def _build_network(input_size, kind, hidden_size, num_layers):
    if kind == "tcn":
        return TemporalConvNet(input_size, hidden_size=hidden_size, num_layers=max(num_layers, 2))
    if kind == "multitask_lstm":
        return MultiTaskRecurrentForecaster(
            input_size, hidden_size=hidden_size, num_layers=num_layers
        )
    return RecurrentForecaster(input_size, kind, hidden_size, num_layers=num_layers)


def _step_batch(network, kind, item):
    if kind == "multitask_lstm":
        batch, vol_target, cong_target = item
        vol_pred, logits = network(batch)
        loss = nn.functional.mse_loss(vol_pred, vol_target)
        valid = cong_target.ge(0)
        if valid.any():
            loss = loss + 0.35 * nn.functional.cross_entropy(logits[valid], cong_target[valid])
        return vol_pred, vol_target, loss
    batch, vol_target = item[:2]
    vol_pred = network(batch)
    return vol_pred, vol_target, nn.functional.mse_loss(vol_pred, vol_target)


def convergence_summary(curve, max_epochs):
    """Summarize convergence speed and validation generalization gap from epoch history."""
    if not curve:
        return {}
    best = min(curve, key=lambda row: row["validation_mse_scaled"])
    return {
        "epochs_run": len(curve),
        "max_epochs": int(max_epochs),
        "best_epoch": int(best["epoch"]),
        "initial_train_loss": float(curve[0]["training_mse_scaled"]),
        "final_train_loss": float(curve[-1]["training_mse_scaled"]),
        "min_val_loss": float(best["validation_mse_scaled"]),
        "final_val_loss": float(curve[-1]["validation_mse_scaled"]),
        "generalization_gap": float(
            curve[-1]["validation_mse_scaled"] - best["validation_mse_scaled"]
        ),
        "early_stopped": len(curve) < max_epochs,
    }


def fit_network(loaders, input_size, kind, hidden_size, learning_rate, epochs, num_layers=1):
    torch.manual_seed(42)
    network = _build_network(input_size, kind, hidden_size, num_layers)
    optimizer = torch.optim.AdamW(network.parameters(), lr=learning_rate, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(optimizer, patience=1, factor=0.5)
    best_loss, patience, best = float("inf"), 0, None
    curve = []
    for epoch in range(epochs):
        network.train()
        total, count = 0.0, 0
        for item in loaders["train"]:
            optimizer.zero_grad()
            _, target, loss = _step_batch(network, kind, item)
            loss.backward()
            nn.utils.clip_grad_norm_(network.parameters(), 1)
            optimizer.step()
            total += loss.item() * len(target)
            count += len(target)
        network.eval()
        validation, validation_count = 0.0, 0
        with torch.no_grad():
            for item in loaders["validation"]:
                pred, target, _ = _step_batch(network, kind, item)
                validation += nn.functional.mse_loss(pred, target, reduction="sum").item()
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
            f"{kind} h={hidden_size} L={num_layers} ep={epoch + 1} val={validation:.5f}",
            flush=True,
        )
        if validation < best_loss - 1e-6:
            best_loss, patience, best = validation, 0, copy.deepcopy(network.state_dict())
        else:
            patience += 1
            if patience >= 4:
                break
    network.load_state_dict(best)
    return network, curve, best_loss


def train_sequences(observations, horizon, output, epochs=10, lengths=(12, 24)):
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    frame, columns = fit_causal_features(observations, horizon)
    partitions, boundaries = split_partitions(frame)
    eligible = (
        frame[["target_traffic_volume", "persistence_traffic_volume", "seasonal_traffic_volume"]]
        .notna()
        .all(axis=1)
    )
    selected = {name: index[eligible.loc[index].to_numpy()] for name, index in partitions.items()}
    transformer = sequence_preprocess(columns)
    transformer.fit(frame.loc[selected["train"], columns])
    x = transformer.transform(frame[columns]).astype(np.float32)
    raw_y = frame.target_traffic_volume.to_numpy(dtype=np.float32)
    cong_map = {name: idx for idx, name in enumerate(CLASSES)}
    cong_y = frame.target_congestion_level.map(cong_map).fillna(-1).to_numpy(dtype=np.int64)
    mean, scale = float(np.mean(raw_y[selected["train"]])), float(np.std(raw_y[selected["train"]]))
    y = (raw_y - mean) / max(scale, 1)
    loaders_by_len = {}
    for seq_len in lengths:
        windows = sequence_indices(frame, seq_len)
        len_loaders = {}
        for name, index in selected.items():
            subset = windows[np.isin(windows[:, -1], index)]
            if not np.array_equal(np.sort(subset[:, -1]), np.sort(index)):
                raise ValueError("Sequence cohort differs from classical cohort")
            dataset = WindowDataset(x, y, subset, congestion=cong_y)
            if name == "train":
                generator = torch.Generator().manual_seed(42)
                base_sampler = RandomSampler(dataset, generator=generator)
            else:
                base_sampler = SequentialSampler(dataset)
            batch_sampler = BatchSampler(base_sampler, batch_size=512, drop_last=False)
            len_loaders[name] = DataLoader(dataset, sampler=batch_sampler, batch_size=None)
        loaders_by_len[seq_len] = len_loaders
    output.mkdir(parents=True, exist_ok=True)
    results = {
        "horizon_minutes": horizon,
        "boundaries": boundaries,
        "candidate_lengths": list(lengths),
        "target_mean": mean,
        "target_scale": scale,
        "models": {},
    }
    trial_grid = [
        (lengths[0], 48, 1, 0.0025),
        (lengths[-1], 64, 2, 0.0015),
    ]
    for kind in ("lstm", "gru", "bilstm", "multitask_lstm", "tcn"):
        trials = []
        for seq_len, hidden_size, num_layers, learning_rate in trial_grid:
            candidate, curve, validation = fit_network(
                loaders_by_len[seq_len],
                x.shape[1],
                kind,
                hidden_size,
                learning_rate,
                epochs,
                num_layers=num_layers,
            )
            trials.append(
                {
                    "network": candidate,
                    "training_curve": curve,
                    "best_validation_scaled_mse": validation,
                    "length": seq_len,
                    "hidden_size": hidden_size,
                    "num_layers": num_layers,
                    "learning_rate": learning_rate,
                }
            )
        winner = min(trials, key=lambda item: item["best_validation_scaled_mse"])
        network, curve, best_loss = (
            winner["network"],
            winner["training_curve"],
            winner["best_validation_scaled_mse"],
        )
        win_len = winner["length"]
        loaders = loaders_by_len[win_len]
        best = network.state_dict()
        network.eval()
        scores, outputs = {}, {}
        with torch.no_grad():
            for name in ("validation", "calibration", "test"):
                predicted, observed, cong_pred, cong_true = [], [], [], []
                for batch, target, c_target in loaders[name]:
                    out = network(batch)
                    vol_out = out[0] if kind == "multitask_lstm" else out
                    predicted.extend((vol_out.numpy() * scale + mean).tolist())
                    observed.extend((target.numpy() * scale + mean).tolist())
                    if kind == "multitask_lstm":
                        cong_pred.extend(out[1].argmax(dim=1).numpy().tolist())
                        cong_true.extend(c_target.numpy().tolist())
                outputs[name] = (np.asarray(observed), np.asarray(predicted))
                scores[name] = metrics(*outputs[name])
                if kind == "multitask_lstm":
                    c_arr = np.asarray(cong_true)
                    p_arr = np.asarray(cong_pred)
                    valid = c_arr >= 0
                    if valid.any():
                        scores[name]["congestion_macro_f1"] = metrics(
                            c_arr[valid], p_arr[valid], classification=True
                        )["macro_f1"]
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
        conv = convergence_summary(curve, epochs)
        results["models"][kind] = {
            "scores": scores,
            "training_curve": curve,
            "convergence": conv,
            "best_validation_scaled_mse": best_loss,
            "hyperparameter_trials": [
                {key: value for key, value in trial.items() if key != "network"} for trial in trials
            ],
            "length": win_len,
            "hidden_size": winner["hidden_size"],
            "num_layers": winner["num_layers"],
            "model_card": {
                "architecture": kind,
                "horizon_minutes": horizon,
                "sequence_length": win_len,
                "hidden_size": winner["hidden_size"],
                "num_layers": winner["num_layers"],
                "learning_rate": winner["learning_rate"],
                "scaling": "MinMax [0,1] bounded + StandardScaler unbounded (fit train)",
                "optimizer": "Adam(weight_decay=1e-4) + ReduceLROnPlateau(patience=1)",
                "best_epoch": conv.get("best_epoch"),
                "validation_rmse": scores["validation"]["rmse"],
                "test_rmse": scores["test"]["rmse"],
                "test_mae": scores["test"]["mae"],
                "coverage_90": scores["test"]["coverage_90"],
            },
        }
        torch.save(
            {
                "state_dict": best,
                "input_size": x.shape[1],
                "kind": kind,
                "hidden_size": winner["hidden_size"],
                "num_layers": winner["num_layers"],
                "length": win_len,
                "mean": mean,
                "scale": scale,
                "horizon_minutes": horizon,
                "radius_90": radius,
            },
            output / f"{kind}.pt",
        )
    joblib.dump(transformer, output / "preprocessor.joblib", compress=3)
    (output / "evaluation.json").write_text(json.dumps(results, indent=2, allow_nan=False) + "\n")
    (output / "model_card.json").write_text(
        json.dumps(
            {name: item["model_card"] for name, item in results["models"].items()},
            indent=2,
            allow_nan=False,
        )
        + "\n"
    )
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data", type=Path, default=Path("data/processed/northline/observations.csv")
    )
    parser.add_argument("--output", type=Path, default=Path("artifacts/northline"))
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--lengths", type=int, nargs="+", default=[12, 24])
    parser.add_argument("--horizons", type=int, nargs="+", default=list(HORIZONS_MINUTES))
    args = parser.parse_args()
    observations = pd.read_csv(args.data)
    for horizon in args.horizons:
        train_sequences(
            observations,
            horizon,
            args.output / f"h{horizon}" / "sequences",
            args.epochs,
            lengths=tuple(args.lengths),
        )


if __name__ == "__main__":
    main()
