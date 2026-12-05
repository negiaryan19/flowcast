"""Typed loader for centralized Northline settings (config/northline.yaml)."""

from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = ROOT / "config/northline.yaml"

_DEFAULTS: dict[str, Any] = {
    "schema_version": 1,
    "seed": 42,
    "horizons_minutes": [30, 60, 90, 120],
    "paths": {
        "processed_data": "data/processed/northline",
        "artifacts": "artifacts/northline",
    },
    "splits": {"train_end": 0.7, "validation_end": 0.8, "calibration_end": 0.9},
    "cleaning": {
        "duplicate_policy": "keep_most_complete",
        "iqr_multiplier": 1.5,
        "zscore_threshold": 3.0,
        "causal_imputation": {"enabled": False, "max_gap_windows": 2},
        "outlier_capping": {"iqr_cap_features": False},
    },
    "features": {
        "sensor_lags": [0, 1, 2, 48, 336],
        "rolling_windows": [4, 8],
        "weather_delay_hours": 1,
        "weather_tolerance_hours": 2,
        "peak_hours": [7, 8, 9, 17, 18, 19],
        "congestion_vc_bins": [0.5, 0.8, 1.0],
    },
    "training": {
        "cv_fold_starts": [0.5, 0.75],
        "max_cv_fit_rows": 12000,
        "max_cv_val_rows": 6000,
        "interval_coverages": [0.8, 0.9, 0.95],
    },
    "sequence": {
        "epochs": 10,
        "lengths": [12, 24],
        "hidden_size": 48,
        "dropout": 0.15,
        "batch_size": 512,
        "patience": 4,
    },
    "monitoring": {"window_days": 7, "minimum_samples": 30, "upload_max_bytes": 45_000_000},
}


def _merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _validate(cfg: dict[str, Any]) -> dict[str, Any]:
    horizons = cfg.get("horizons_minutes")
    if not isinstance(horizons, list) or not horizons or any(int(h) <= 0 for h in horizons):
        raise ValueError("horizons_minutes must contain positive integers")
    splits = cfg["splits"]
    if not (0 < splits["train_end"] < splits["validation_end"] < splits["calibration_end"] < 1):
        raise ValueError("splits must satisfy 0 < train < validation < calibration < 1")
    if cfg["cleaning"]["causal_imputation"]["max_gap_windows"] < 0:
        raise ValueError("max_gap_windows must be non-negative")
    return cfg


@lru_cache(maxsize=4)
def load_config(path: Path | None = None) -> dict[str, Any]:
    target = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    if not target.is_file():
        if path is not None:
            raise FileNotFoundError(f"Config file not found: {target}")
        return _validate(deepcopy(_DEFAULTS))
    loaded = yaml.safe_load(target.read_text()) or {}
    if not isinstance(loaded, dict):
        raise ValueError("Northline config must be a YAML mapping")
    return _validate(_merge(_DEFAULTS, loaded))
