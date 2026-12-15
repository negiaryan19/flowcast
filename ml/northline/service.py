"""Shared local Northline inference for FastAPI and the Streamlit companion."""

import json
from functools import lru_cache
from io import StringIO
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from ml.northline.config import load_config
from ml.northline.data import CLASSES
from ml.northline.features import TARGETS, build_features, fit_causal_features

_CFG = load_config()
ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / _CFG["paths"]["processed_data"]
ARTIFACTS = ROOT / _CFG["paths"]["artifacts"]
UNITS = {
    "traffic_volume": "vehicles/30 minutes",
    "avg_speed": "km/h",
    "travel_time": "minutes",
    "congestion_level": "class",
    "accident_risk": "probability",
}


@lru_cache(maxsize=1)
def observations():
    return pd.read_csv(DATA / "observations.csv")


@lru_cache(maxsize=4)
def feature_table(horizon):
    return build_features(observations(), horizon)[0]


@lru_cache(maxsize=4)
def causal_feature_table(horizon):
    return fit_causal_features(observations(), horizon)[0]


def _best_sequence_kind(horizon):
    report = json.loads((ARTIFACTS / f"h{horizon}/sequences/evaluation.json").read_text())
    return min(
        report["models"],
        key=lambda name: float(report["models"][name]["scores"]["validation"]["rmse"]),
    )


@lru_cache(maxsize=8)
def sequence_bundle(horizon, architecture=None):
    import importlib
    import importlib.util

    if importlib.util.find_spec("torch") is None:
        raise RuntimeError("PyTorch is unavailable in this environment.")
    if importlib.util.find_spec("xgboost") is not None:
        # Load XGBoost OpenMP before PyTorch on macOS ARM64.
        importlib.import_module("xgboost")
    torch = importlib.import_module("torch")
    from ml.northline.sequence import _build_network

    seq_dir = ARTIFACTS / f"h{horizon}" / "sequences"
    kind = architecture or _best_sequence_kind(horizon)
    checkpoint_path = seq_dir / f"{kind}.pt"
    if not checkpoint_path.exists():
        raise FileNotFoundError(f"Sequence checkpoint missing for {kind}")
    checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=True)
    preprocessor = joblib.load(seq_dir / "preprocessor.joblib")
    network = _build_network(
        int(checkpoint["input_size"]),
        str(checkpoint["kind"]),
        int(checkpoint["hidden_size"]),
        int(checkpoint["num_layers"]),
    )
    network.load_state_dict(checkpoint["state_dict"])
    network.eval()
    return {
        "kind": str(checkpoint["kind"]),
        "length": int(checkpoint["length"]),
        "mean": float(checkpoint["mean"]),
        "scale": float(checkpoint["scale"]),
        "radius_90": float(checkpoint["radius_90"]),
        "preprocessor": preprocessor,
        "network": network,
    }


def sequence_forecast(road_id, horizon, issue_time=None, architecture=None):
    """Run deterministic PyTorch sequence inference for one Northline segment."""
    row = selected_row(road_id, horizon, issue_time)
    issue_ts = row.iloc[0].issue_time
    bundle = sequence_bundle(horizon, architecture)
    import torch
    seq_len = bundle["length"]
    causal = causal_feature_table(horizon)
    segment = causal.loc[causal.road_id.eq(road_id) & causal.issue_time.le(issue_ts)].sort_values(
        "issue_time"
    )
    window = segment.tail(seq_len)
    if len(window) < seq_len:
        raise ValueError(f"Sequence inference requires {seq_len} historical windows")
    if not window["issue_time"].diff().dropna().eq(pd.Timedelta(minutes=30)).all():
        raise ValueError("Sequence window contains missing or irregular timestamps")
    columns = list(bundle["preprocessor"].feature_names_in_)
    matrix = bundle["preprocessor"].transform(window[columns]).astype(np.float32)
    tensor = torch.from_numpy(matrix).unsqueeze(0)
    with torch.no_grad():
        raw_out = bundle["network"](tensor)
        vol_out = raw_out[0] if isinstance(raw_out, tuple) else raw_out
    value = max(0.0, float(vol_out.item()) * max(bundle["scale"], 1.0) + bundle["mean"])
    observed = row.iloc[0]["target_traffic_volume"]
    observed_val = None if pd.isna(observed) else float(observed)
    radius = bundle["radius_90"]
    return {
        "road_id": road_id,
        "horizon_minutes": int(horizon),
        "issue_time": issue_ts.isoformat(),
        "target_time": row.iloc[0].target_time.isoformat(),
        "forecast": value,
        "observed": observed_val,
        "units": UNITS["traffic_volume"],
        "model": bundle["kind"],
        "model_version": f"northline-1-h{horizon}-seq",
        "sequence_length": seq_len,
        "prediction_intervals": {"0.9": [max(0.0, value - radius), value + radius]},
    }


@lru_cache(maxsize=20)
def artifact(horizon, target):
    bundle = joblib.load(ARTIFACTS / f"h{horizon}" / f"{target}.joblib")
    if bundle["model"] is not None and "n_jobs" in bundle["model"].get_params():
        bundle["model"].set_params(n_jobs=1)
    return bundle


def summary():
    data = observations()
    segments = data[["road_id", "road_name", "latitude", "longitude"]].drop_duplicates()
    return {
        "segments": segments.to_dict("records"),
        "horizons_minutes": [30, 60, 90, 120],
        "quality": json.loads((DATA / "quality.json").read_text()),
        "mode": "historical assignment data; no live feed",
        "time_basis": "source local time; timezone not specified in source",
    }


def _apply_weather_overrides(features: pd.DataFrame, weather: dict | None) -> pd.DataFrame:
    """Update weather inputs cleanly and recompute derived weather interaction features."""
    updated = features.copy()
    if not weather:
        return updated
    allowed = ("temperature", "rainfall", "visibility", "weather_condition")
    for key, value in weather.items():
        if key in updated.columns or key in allowed:
            updated[key] = value
    rain = pd.to_numeric(updated["rainfall"], errors="coerce") if "rainfall" in updated else None
    vis = pd.to_numeric(updated["visibility"], errors="coerce") if "visibility" in updated else None
    if "rainfall" in weather and "rain_flag" in updated:
        updated["rain_flag"] = rain.gt(0).astype(float).where(rain.notna())
    if "visibility" in weather and "low_visibility" in updated:
        updated["low_visibility"] = vis.lt(1000).astype(float).where(vis.notna())
    if "rain_x_vc" in updated and "rain_flag" in updated and "volume_capacity_ratio" in updated:
        updated["rain_x_vc"] = (
            pd.to_numeric(updated["rain_flag"], errors="coerce")
            * pd.to_numeric(updated["volume_capacity_ratio"], errors="coerce")
        )
    if (
        "vc_x_rainfall" in updated
        and "rainfall" in updated
        and "volume_capacity_ratio" in updated
    ):
        updated["vc_x_rainfall"] = (
            pd.to_numeric(updated["rainfall"], errors="coerce").fillna(0.0)
            * pd.to_numeric(updated["volume_capacity_ratio"], errors="coerce")
        )
    if "rain_x_hcv" in updated and "rain_flag" in updated and "share_hcv" in updated:
        updated["rain_x_hcv"] = (
            pd.to_numeric(updated["rain_flag"], errors="coerce")
            * pd.to_numeric(updated["share_hcv"], errors="coerce")
        )
    if "low_vis_x_peak" in updated and "low_visibility" in updated and "peak_period" in updated:
        updated["low_vis_x_peak"] = (
            pd.to_numeric(updated["low_visibility"], errors="coerce")
            * pd.to_numeric(updated["peak_period"], errors="coerce")
        )
    if "weather_condition" in updated and "weather_condition" not in weather:
        rain_val = float(rain.iloc[0]) if rain is not None and pd.notna(rain.iloc[0]) else 0.0
        vis_val = float(vis.iloc[0]) if vis is not None and pd.notna(vis.iloc[0]) else 10000.0
        if rain_val > 0:
            updated["weather_condition"] = "rain"
        elif vis_val < 1000:
            updated["weather_condition"] = "fog"
        elif str(updated["weather_condition"].iloc[0]) in ("rain", "fog"):
            updated["weather_condition"] = "clear"
    return updated


def evaluate_row(row, bundle, weather=None):
    if bundle["model"] is None:
        if weather:
            raise ValueError("Selected baseline does not use weather inputs")
        kind = "persistence" if bundle["champion"] == "persistence" else "seasonal"
        value = row.iloc[0][f"{kind}_{bundle['target']}"]
        if bundle["target"] == "congestion_level":
            value = CLASSES.index(value) if value in CLASSES else np.nan
        return float(value), None
    features = _apply_weather_overrides(row[bundle["features"]], weather)
    x = bundle["preprocessor"].transform(features)
    model = bundle["model"]
    with threadpool_limits(limits=1):
        value = float(model.predict(x)[0])
        probability = (
            model.predict_proba(x)[0].tolist() if hasattr(model, "predict_proba") else None
        )
    if bundle["target"] == "accident_risk":
        raw_prob = probability[list(model.classes_).index(1)] if probability else value
        calibrator = bundle.get("probability_calibrator")
        value = (
            float(calibrator.predict_proba([raw_prob])[0]) if calibrator is not None else raw_prob
        )
    elif (
        bundle["target"] == "congestion_level"
        and probability is not None
        and bundle.get("class_multipliers") is not None
    ):
        scaled = np.asarray(probability, dtype=float) * np.asarray(
            bundle["class_multipliers"], dtype=float
        )
        value = float(np.argmax(scaled))
    return value, probability


def selected_row(road_id, horizon, issue_time=None):
    table = feature_table(horizon)
    selected = table.loc[table.road_id.eq(road_id)]
    if selected.empty:
        raise ValueError("Unknown road segment")
    if issue_time:
        timestamp = pd.Timestamp(issue_time)
        if timestamp.tzinfo is not None:
            raise ValueError("Use source-local timestamp without an invented timezone")
        selected = selected.loc[selected.issue_time.eq(timestamp)]
    else:
        selected = selected.loc[selected.target_traffic_volume.notna()].tail(1)
    if selected.empty:
        raise ValueError("No observation context for the selected issue time")
    test_start = pd.Timestamp(artifact(horizon, "traffic_volume")["boundaries"]["test_start"])
    if selected.iloc[-1].issue_time < test_start:
        raise ValueError(
            f"Forecast replay starts at held-out test boundary {test_start.isoformat()}"
        )
    return selected.tail(1)


def forecast(road_id, horizon, issue_time=None, weather=None, model_family="classical"):
    row = selected_row(road_id, horizon, issue_time)
    return forecast_from_row(row, horizon, weather, model_family=model_family)


def forecast_from_row(row, horizon, weather=None, *, model_family="classical"):
    if model_family not in ("classical", "sequence"):
        raise ValueError("Unsupported model family")
    if weather and model_family == "sequence":
        raise ValueError("Weather scenarios require selecting the classical volume model.")
    road_id = str(row.iloc[0].road_id)
    identity = {
        "road_id": road_id,
        "horizon_minutes": horizon,
        "issue_time": row.iloc[0].issue_time.isoformat(),
        "target_time": row.iloc[0].target_time.isoformat(),
        "target_available_time": row.iloc[0].target_available_time.isoformat(),
    }
    result = {"identity": identity, "mode": "historical replay", "targets": {}}
    for target in TARGETS:
        bundle = artifact(horizon, target)
        value, probabilities = evaluate_row(row, bundle)
        observed = row.iloc[0][f"target_{target}"]
        observed = None if pd.isna(observed) else observed
        prediction = (
            CLASSES[int(value)]
            if target == "congestion_level" and np.isfinite(value)
            else value
            if np.isfinite(value)
            else None
        )
        result["targets"][target] = {
            "forecast": prediction,
            "observed": observed,
            "units": UNITS[target],
            "model": bundle["champion"],
            "model_version": bundle["version"],
            "model_family": "classical",
            "class_probabilities": probabilities,
            "prediction_intervals": {
                level: [value - radius, value + radius]
                for level, radius in bundle["interval_radii"].items()
                if np.isfinite(value)
            },
        }
        if weather and not bundle["classification"] and bundle["model"] is not None:
            simulated, _ = evaluate_row(row, bundle, weather)
            result["targets"][target]["scenario"] = {
                "simulated": simulated,
                "difference": simulated - value,
                "interpretation": "model estimate under changed available-weather inputs",
            }
    if model_family == "sequence":
        try:
            seq = sequence_forecast(
                road_id, horizon, issue_time=row.iloc[0].issue_time.isoformat()
            )
            result["targets"]["traffic_volume"].update(
                {
                    "forecast": seq["forecast"],
                    "model": seq["model"],
                    "model_version": seq["model_version"],
                    "model_family": "sequence",
                    "prediction_intervals": seq["prediction_intervals"],
                    "sequence_length": seq["sequence_length"],
                }
            )
        except (FileNotFoundError, RuntimeError, ValueError) as exc:
            result["sequence_fallback_reason"] = str(exc)
    result["fallback_used"] = bool(result.get("sequence_fallback_reason"))
    volume = result["targets"]["traffic_volume"]
    classical = volume["model_family"] == "classical"
    volume_bundle = artifact(horizon, "traffic_volume")
    result["analysis_context"] = {
        **identity,
        "target": "traffic_volume",
        "model_family": volume["model_family"],
        "model": volume["model"],
        "model_version": volume["model_version"],
    }
    result["analysis_capabilities"] = {
        "explanation": classical and volume_bundle["model"] is not None
        and volume["model"] not in ("linear", "numpy_gradient_descent"),
        "scenario": classical and volume_bundle["model"] is not None,
        "monitoring": classical,
    }
    return result


class AnalysisContextError(ValueError):
    """The displayed model selection no longer matches the serving artifact."""


def analyze(kind, road_id, horizon, issue_time, *, model_family="classical",
            model_version=None, model=None, target_time=None, weather=None, as_of=None):
    """Bind every analysis to the actual volume model; never substitute a model silently."""
    if kind not in ("explanation", "scenario", "monitoring"):
        raise ValueError("Unknown analysis")
    selected = forecast(road_id, horizon, issue_time, model_family=model_family)
    context = selected["analysis_context"]
    expected = {"model_family": model_family, "model_version": model_version,
                "model": model, "target_time": target_time}
    if any(value is not None and context[key] != value for key, value in expected.items()):
        raise AnalysisContextError("Selected Northline model changed. Refresh the forecast.")
    if not selected["analysis_capabilities"][kind]:
        return {
            "available": False,
            "analysis_context": context,
            "reason": (
                "This analysis is unavailable for the selected volume model. "
                "Select a supported classical model to use this analysis."
            ),
        }
    if kind == "scenario":
        result = forecast(road_id, horizon, issue_time, weather)
    elif kind == "explanation":
        result = explanation(road_id, horizon, issue_time)
    else:
        result = monitoring(road_id, horizon, as_of if as_of is not None else issue_time)
    return {**result, "analysis_context": context}


def analyze_monitoring(road_id, horizon, as_of, *, issue_time=None, **context):
    """The evidence cutoff need not be an exact forecast issue timestamp."""
    moment = pd.Timestamp(as_of)
    if moment.tzinfo is not None:
        raise ValueError("Use source-local timestamp")
    if issue_time is None:
        table = feature_table(horizon)
        eligible = table.loc[table.road_id.eq(road_id) & table.issue_time.le(moment)]
        if eligible.empty:
            raise ValueError("No observation context at or before the monitoring cutoff")
        issue_time = eligible.issue_time.max().isoformat()
    if pd.Timestamp(issue_time) > moment:
        raise ValueError("Forecast issue time cannot follow the monitoring cutoff")
    return analyze("monitoring", road_id, horizon, issue_time, as_of=as_of, **context)


def forecast_uploaded(observations_frame, road_id, horizon):
    """Validate externally supplied history and apply local models, without persisting uploads."""
    if road_id not in {item["road_id"] for item in summary()["segments"]}:
        raise ValueError("Only trained Northline segments are supported")
    table, _ = build_features(observations_frame, horizon)
    row = table.loc[table.road_id.eq(road_id)].tail(1)
    if row.empty or pd.isna(row.iloc[0].traffic_volume_lag_0):
        raise ValueError("Latest completed traffic observation is missing")
    if pd.isna(row.iloc[0].traffic_volume_lag_336):
        raise ValueError("Upload at least eight days of segment history including the weekly lag")
    boundary = pd.Timestamp(artifact(horizon, "traffic_volume")["boundaries"]["test_start"])
    if row.iloc[0].issue_time < boundary:
        raise ValueError("Uploaded issue time precedes the model's held-out period")
    result = forecast_from_row(row, horizon)
    result["mode"] = "forecast from uploaded observations; provenance supplied by uploader"
    return result


def history(road_id, limit=96):
    data = observations()
    selected = data.loc[data.road_id.eq(road_id)].tail(limit)
    columns = [
        "timestamp",
        "traffic_volume",
        "avg_speed",
        "congestion_level",
        "travel_time",
        "accident_count",
        "temperature",
        "rainfall",
        "visibility",
        "observed_window",
    ]
    return json.loads(selected[columns].to_json(orient="records"))


def evaluation(horizon):
    return json.loads((ARTIFACTS / f"h{horizon}" / "evaluation.json").read_text())


def _range(start=None, end=None, max_days=31):
    data = observations()
    timestamps = pd.to_datetime(data.timestamp)
    minimum = timestamps.min()
    maximum = timestamps.max()
    lower = pd.Timestamp(start) if start else None
    upper = pd.Timestamp(end) if end else None
    if lower is None and upper is None:
        upper = maximum
        lower = max(minimum, upper - pd.Timedelta(days=max_days))
    elif lower is None:
        lower = max(minimum, upper - pd.Timedelta(days=max_days))
    elif upper is None:
        upper = min(maximum, lower + pd.Timedelta(days=max_days))
    if lower.tzinfo is not None or upper.tzinfo is not None:
        raise ValueError("Use source-local timestamps without an invented timezone")
    if lower > upper:
        raise ValueError("start must be on or before end")
    if upper - lower > pd.Timedelta(days=max_days):
        raise ValueError(f"Selected range must not exceed {max_days} days")
    return data.loc[timestamps.between(lower, upper)].copy(), lower, upper


def heatmap(start=None, end=None):
    data, lower, upper = _range(start, end, max_days=7)
    columns = [
        "road_id",
        "timestamp",
        "congestion_level",
        "observed_window",
        "traffic_volume",
        "avg_speed",
    ]
    return {
        "start": lower.isoformat(),
        "end": upper.isoformat(),
        "class_order": list(CLASSES),
        "rows": json.loads(data[columns].to_json(orient="records", date_format="iso")),
    }


def comparison(start=None, end=None):
    data, lower, upper = _range(start, end)
    if data.empty:
        raise ValueError("No observations in selected range")
    grouped = data.groupby(["road_id", "road_name"], as_index=False).agg(
        mean_volume=("traffic_volume", "mean"),
        mean_speed=("avg_speed", "mean"),
        mean_travel_minutes=("travel_time", "mean"),
        incident_windows=("accident_count", lambda values: int(values.gt(0).sum())),
        recorded_windows=("observed_window", "sum"),
    )
    return {
        "start": lower.isoformat(),
        "end": upper.isoformat(),
        "units": {
            "mean_volume": "vehicles/30 minutes",
            "mean_speed": "km/h",
            "mean_travel_minutes": "minutes",
        },
        "rows": grouped.to_dict("records"),
    }


def weather_analysis(start=None, end=None):
    data, lower, upper = _range(start, end)
    known = data.loc[data.weather_condition.notna()]
    grouped = known.groupby("weather_condition", as_index=False).agg(
        mean_volume=("traffic_volume", "mean"),
        mean_speed=("avg_speed", "mean"),
        mean_travel_minutes=("travel_time", "mean"),
        mean_rainfall=("rainfall", "mean"),
        recorded_windows=("traffic_volume", "count"),
    )
    return {
        "start": lower.isoformat(),
        "end": upper.isoformat(),
        "interpretation": "descriptive association from recorded historical windows; not causal",
        "rows": grouped.to_dict("records"),
    }


def sequences(horizon):
    report = json.loads((ARTIFACTS / f"h{horizon}/sequences/evaluation.json").read_text())
    classical = evaluation(horizon)["targets"]["traffic_volume"]
    classical_rmse = classical["candidates"][classical["champion"]]["test"]["rmse"]
    rows = []
    for name, item in report["models"].items():
        test = item["scores"]["test"]
        rows.append(
            {
                "model": name,
                "length": item.get("length"),
                "hidden_size": item.get("hidden_size"),
                "num_layers": item.get("num_layers"),
                "validation_rmse": item["scores"]["validation"]["rmse"],
                "test_rmse": test["rmse"],
                "test_mae": test["mae"],
                "test_samples": test["sample_count"],
                "beats_classical": test["rmse"] < classical_rmse,
            }
        )
    return {
        "horizon_minutes": int(horizon),
        "classical_champion": classical["champion"],
        "classical_test_rmse": classical_rmse,
        "rows": rows,
    }


def _spreadsheet_safe(value):
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def sanitize_csv_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Escape spreadsheet formula triggers across string/object CSV cells."""
    result = frame.copy()
    for column in result.select_dtypes(include=["object", "string"]).columns:
        result[column] = result[column].map(_spreadsheet_safe)
    return result


def export_csv(road_ids=None, start=None, end=None):
    data, _, _ = _range(start, end)
    selected_roads = list(dict.fromkeys(road_ids or []))
    known = set(data.road_id.unique())
    unknown = sorted(set(selected_roads) - known)
    if unknown:
        raise ValueError(f"Unknown road segments: {', '.join(unknown)}")
    if selected_roads:
        data = data.loc[data.road_id.isin(selected_roads)]
    if data.empty:
        raise ValueError("No observations in selected range")
    columns = [
        "road_id",
        "road_name",
        "timestamp",
        "traffic_volume",
        "avg_speed",
        "occupancy",
        "congestion_level",
        "travel_time",
        "accident_count",
        "weather_condition",
        "temperature",
        "rainfall",
        "visibility",
        "public_holiday",
        "event_flag",
        "roadwork_flag",
        "observed_window",
    ]
    result = sanitize_csv_frame(data[columns])
    buffer = StringIO()
    result.to_csv(buffer, index=False, lineterminator="\n")
    return buffer.getvalue()


def explanation(road_id, horizon, issue_time):
    """Tree SHAP on the identical preprocessed row and volume champion."""
    import shap

    row = selected_row(road_id, horizon, issue_time)
    bundle = artifact(horizon, "traffic_volume")
    model = bundle["model"]
    if model is None or bundle["champion"] in ("linear", "numpy_gradient_descent"):
        return {"available": False, "reason": "Selected model does not support Tree SHAP"}
    x = bundle["preprocessor"].transform(row[bundle["features"]])
    with threadpool_limits(limits=1):
        explainer = shap.TreeExplainer(model)
        values = np.asarray(explainer.shap_values(x)).reshape(-1)
    names = bundle["preprocessor"].get_feature_names_out()
    contributions = sorted(
        [
            {"feature": str(name), "contribution": float(value)}
            for name, value in zip(names, values, strict=True)
        ],
        key=lambda item: abs(item["contribution"]),
        reverse=True,
    )
    prediction, _ = evaluate_row(row, bundle)
    return {
        "available": True,
        "method": "Tree SHAP",
        "road_id": road_id,
        "horizon_minutes": horizon,
        "issue_time": row.iloc[0].issue_time.isoformat(),
        "target_time": row.iloc[0].target_time.isoformat(),
        "model_version": bundle["version"],
        "prediction": prediction,
        "base_value": float(np.asarray(explainer.expected_value).item()),
        "units": UNITS["traffic_volume"],
        "contributions": contributions,
    }


@lru_cache(maxsize=4)
def global_importance(horizon):
    """Return top global feature importances via impurity or mean |TreeSHAP| fallback."""
    bundle = artifact(horizon, "traffic_volume")
    model = bundle["model"]
    if model is None:
        return {"available": False, "method": "none", "items": []}
    names = [str(name) for name in bundle["preprocessor"].get_feature_names_out()]
    if hasattr(model, "feature_importances_"):
        scores = np.asarray(model.feature_importances_, dtype=float)
        method = "Impurity importance"
    elif bundle["champion"] not in ("linear", "numpy_gradient_descent"):
        import shap

        table = feature_table(horizon)
        test_start = pd.Timestamp(bundle["boundaries"]["test_start"])
        sample = table.loc[
            table.issue_time.ge(test_start) & table.target_traffic_volume.notna(),
            bundle["features"],
        ].tail(96)
        x = bundle["preprocessor"].transform(sample)
        with threadpool_limits(limits=1):
            values = np.asarray(shap.TreeExplainer(model).shap_values(x))
        scores = np.mean(np.abs(values), axis=0)
        method = "Mean |TreeSHAP| on held-out sample"
    else:
        return {"available": False, "method": bundle["champion"], "items": []}
    items = sorted(
        [
            {"feature": name, "importance": float(score)}
            for name, score in zip(names, scores, strict=True)
        ],
        key=lambda item: item["importance"],
        reverse=True,
    )
    return {"available": True, "method": method, "items": items[:15]}


def detect_segment_anomalies(road_id=None, limit=20):
    """Detect sudden segment speed-drop change points without claiming incident causation."""
    data = observations().copy()
    if road_id is not None:
        known = set(data["road_id"].astype(str).unique())
        if road_id not in known:
            raise ValueError("Unknown road segment")
        data = data.loc[data["road_id"].eq(road_id)]
    data["timestamp"] = pd.to_datetime(data["timestamp"])
    events = []
    for seg_id, seg in data.groupby("road_id", sort=False):
        ordered = seg.sort_values("timestamp").tail(96)
        baseline_speed = ordered["avg_speed"].shift(1).rolling(4, min_periods=2).median()
        speed_std = float(ordered["avg_speed"].std(ddof=0) or 1.0)
        for idx, row in ordered.iterrows():
            base = baseline_speed.loc[idx]
            speed = row["avg_speed"]
            if pd.isna(base) or pd.isna(speed) or float(base) < 25.0:
                continue
            drop_pct = (float(base) - float(speed)) / float(base) * 100.0
            z_speed = (float(speed) - float(base)) / max(1.0, speed_std)
            if drop_pct >= 25.0 or z_speed <= -2.5:
                events.append(
                    {
                        "road_id": str(seg_id),
                        "road_name": str(row.get("road_name", seg_id)),
                        "timestamp": row["timestamp"].isoformat(),
                        "avg_speed": round(float(speed), 1),
                        "baseline_speed": round(float(base), 1),
                        "speed_drop_pct": round(drop_pct, 1),
                        "z_score": round(z_speed, 2),
                        "severity": "high" if drop_pct >= 40.0 or z_speed <= -3.2 else "medium",
                        "method": "speed_drop_changepoint",
                    }
                )
    events.sort(key=lambda item: (item["timestamp"], item["speed_drop_pct"]), reverse=True)
    return {
        "mode": "sudden speed-drop change-point triage; does not assert collision causality",
        "events": events[:limit],
    }


def monitoring(road_id, horizon, as_of):
    """Retrospective test errors only after the target observation becomes available."""
    moment = pd.Timestamp(as_of)
    if moment.tzinfo is not None:
        raise ValueError("Use source-local timestamp")
    predictions = pd.read_csv(ARTIFACTS / f"h{horizon}" / "test_predictions.csv")
    predictions["available_time"] = pd.to_datetime(predictions.target_time) + pd.Timedelta(
        minutes=30
    )
    cfg_mon = load_config()["monitoring"]
    bundle = artifact(horizon, "traffic_volume")
    window_start = moment - pd.Timedelta(days=int(cfg_mon["window_days"]))
    selected = predictions.loc[
        predictions.road_id.eq(road_id)
        & predictions.target.eq("traffic_volume")
        & predictions.available_time.le(moment)
        & predictions.available_time.gt(window_start)
    ]
    # Validate CSV evidence against the loaded model, including legacy bundles
    # without a generation identifier. A replaced CSV must not inherit its identity.
    if not selected.empty:
        table = feature_table(horizon)
        rows = selected[["road_id", "target_time"]].assign(
            target_time=pd.to_datetime(selected.target_time)
        ).merge(table, on=["road_id", "target_time"], how="left", validate="one_to_one")
        if rows.issue_time.isna().any():
            raise AnalysisContextError("Monitoring evidence has no matching forecast context")
        if bundle["model"] is None:
            kind = "persistence" if bundle["champion"] == "persistence" else "seasonal"
            expected_predictions = rows[f"{kind}_traffic_volume"].to_numpy()
        else:
            matrix = bundle["preprocessor"].transform(rows[bundle["features"]])
            with threadpool_limits(limits=1):
                expected_predictions = bundle["model"].predict(matrix)
        if not (
            np.allclose(expected_predictions, selected.forecast, rtol=1e-7, atol=1e-6)
            and np.allclose(rows.target_traffic_volume, selected.observed,
                            rtol=1e-7, atol=1e-6)
        ):
            raise AnalysisContextError("Monitoring evidence does not match the loaded model/data")
    result = {
        "road_id": road_id,
        "horizon_minutes": horizon,
        "model": bundle["champion"],
        "model_version": bundle["version"],
        "as_of": moment.isoformat(),
        "window_start": window_start.isoformat(),
        "sample_count": len(selected),
        "mode": "retrospective held-out evaluation; no live drift monitor",
    }
    if len(selected) < int(cfg_mon["minimum_samples"]):
        return {**result, "status": "insufficient_data"}
    error = selected.forecast - selected.observed
    return {
        **result,
        "status": "available",
        "mae": float(error.abs().mean()),
        "rmse": float(np.sqrt((error**2).mean())),
        "bias": float(error.mean()),
        "units": UNITS["traffic_volume"],
    }
