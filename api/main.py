"""FlowCast HTTP API for model metadata and historical forecast demonstration."""

from __future__ import annotations

import json
import logging
import math
import os
import pickle
import threading
import time
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import pandas as pd
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sklearn.ensemble import RandomForestRegressor

from api.config import production_issues
from api.copilot import (
    TOOL_DECLARATIONS,
    CopilotUnavailableError,
    answer_question,
    copilot_configured,
)
from api.db import (
    AlertPreferenceStore,
    CopilotChatStore,
    ScenarioLogStore,
    StorageUnavailableError,
    load_local_env,
)
from api.northline import router as northline_router
from api.observability import request_metrics
from api.runtime import SERVICE_VERSION, build_metadata, commit_sha
from ml.ingestion.weather import fetch_open_meteo_forecast
from ml.intervals import active_interval_calibration

load_local_env()

from api.auth import (  # noqa: E402
    COOKIE_NAME,
    OriginProtectedRoute,
    auth_store,
    check_origin,
)
from api.auth import router as auth_router  # noqa: E402
from api.rate_limit import AttemptLimiter, client_identifier  # noqa: E402
from ml.diagnostics import replay_monitoring  # noqa: E402
from ml.explain import local_feature_contributions  # noqa: E402
from ml.forecast import (  # noqa: E402
    ForecastSelectionError,
    identity,
    select_forecast,
    validate_identity,
)
from ml.scenarios import scenario_distribution_warnings, weather_scenario_features  # noqa: E402
from ml.shap_explain import ShapUnavailableError, explain_with_shap  # noqa: E402
from ml.train import SUPPORTED_HORIZONS  # noqa: E402

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL_PATH = ROOT / "artifacts" / "traffic_volume_1h.joblib"


class HealthResponse(BaseModel):
    status: str
    model_ready: bool
    service_version: str = SERVICE_VERSION
    commit_sha: str | None = None
    model_version: str | None = None
    model_loaded_at: str | None = None
    database_backend: str = "sqlite"
    detail: str | None = None


class Location(BaseModel):
    id: str
    name: str
    region: str
    latitude: float
    longitude: float
    coordinate_note: str | None = None


class ForecastResponse(BaseModel):
    location: Location
    issue_time: str
    target_time: str
    horizon_hours: int
    predicted_volume: float = Field(ge=0)
    units: str
    model_version: str
    model_name: str
    data_mode: str
    source: str
    actual: float | None = None
    absolute_error: float | None = None
    prediction_intervals: dict[str, dict[str, float]] = Field(default_factory=dict)


class FeatureContribution(BaseModel):
    feature: str
    value: float
    reference: float
    prediction_difference: float


class ForecastExplanation(BaseModel):
    issue_time: str
    target_time: str
    model_version: str
    horizon_hours: int
    predicted_volume: float = Field(ge=0)
    contributions: list[FeatureContribution]
    global_feature_importance: list[dict[str, float | str]]
    disclaimer: str


class ShapContribution(BaseModel):
    feature: str
    value: float
    shap_value: float


class ShapForecastExplanation(BaseModel):
    issue_time: str
    target_time: str
    model_version: str
    horizon_hours: int
    base_value: float
    predicted_volume: float = Field(ge=0)
    contributions: list[ShapContribution]
    summary: str = ""
    disclaimer: str


class WeatherScenarioRequest(BaseModel):
    """Counterfactual conditions for the next-hour forecast input."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    name: str | None = Field(default=None, max_length=80)
    horizon: int = Field(default=1, strict=True)
    target_time: str | None = None
    issue_time: str | None = None
    model_version: str | None = None
    temp: float | None = Field(default=None, ge=180, le=330)
    rain_1h: float | None = Field(default=None, ge=0, le=300)
    snow_1h: float | None = Field(default=None, ge=0, le=100)
    clouds_all: float | None = Field(default=None, ge=0, le=100)


class ScenarioRenameRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class WeatherScenarioResponse(BaseModel):
    context: dict[str, Any]
    saved: bool = False
    baseline_prediction: float = Field(ge=0)
    scenario_prediction: float = Field(ge=0)
    difference: float
    overrides: dict[str, float]
    warnings: list[str] = Field(default_factory=list)
    units: str
    model_version: str
    disclaimer: str


class ScenarioLogEntry(BaseModel):
    context: dict[str, Any] = Field(default_factory=dict)
    id: int
    name: str = ""
    model_version: str
    overrides: dict[str, float]
    baseline_prediction: float = Field(ge=0)
    scenario_prediction: float = Field(ge=0)
    difference: float
    created_at: str


class HistoryPoint(BaseModel):
    timestamp: str
    actual: float = Field(ge=0)
    predicted: float = Field(ge=0)
    issue_time: str
    target_time: str
    horizon_hours: int
    model_version: str
    absolute_error: float | None = None
    prediction_intervals: dict[str, dict[str, float]] = Field(default_factory=dict)


class AnomalySignal(BaseModel):
    feature: str
    value: float
    reference: float
    difference: float


class TrafficAnomaly(BaseModel):
    timestamp: str
    actual: float = Field(ge=0)
    predicted: float | None = Field(default=None, ge=0)
    value_kind: str = "observed"
    is_anomaly: bool
    normality_score: float
    z_score: float | None = None
    step_change_pct: float | None = None
    method: str = "isolation_forest"
    severity: str
    signals: list[AnomalySignal]


class TrafficAlert(BaseModel):
    id: str = ""
    kind: str
    severity: str
    title: str
    detail: str
    timestamp: str
    read: bool = False
    value_kind: str = "forecast"
    context: dict[str, Any] = Field(default_factory=dict)


class TrafficAlertResponse(BaseModel):
    evaluated_at: str
    alerts: list[TrafficAlert]
    unread_count: int = 0
    disclaimer: str
    context: dict[str, Any] = Field(default_factory=dict)


class AlertPreferencesRequest(BaseModel):
    volume_threshold: float = Field(ge=0, le=50000)
    uncertainty_width_threshold: float = Field(gt=0, le=50000)


class AlertAcknowledgeRequest(BaseModel):
    alert_ids: list[str] = Field(min_length=1, max_length=50)


class CopilotChatRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    horizon: int = 1
    target_time: str | None = None
    issue_time: str | None = None
    model_version: str | None = None


class CopilotChatResponse(BaseModel):
    answer: str
    tools_used: list[str]
    model: str
    context: dict[str, Any]
    evidence: list[dict[str, Any]]


class TrafficPatternPoint(BaseModel):
    weekday: int = Field(ge=0, le=6)
    hour: int = Field(ge=0, le=23)
    mean_volume: float = Field(ge=0)
    observations: int = Field(ge=1)


class ModelStore:
    def __init__(self, path: Path | None = None) -> None:
        configured = os.getenv("FLOWCAST_MODEL_PATH")
        self.path = path or (Path(configured) if configured else DEFAULT_MODEL_PATH)
        self.artifact: dict[str, Any] | None = None
        self.artifacts: dict[int, dict[str, Any]] = {}
        self.error: str | None = None
        self.loaded_at: str | None = None

    def path_for_horizon(self, horizon: int) -> Path:
        if horizon == 1:
            return self.path
        return self.path.parent / f"traffic_volume_{horizon}h.joblib"

    def available_horizons(self) -> list[int]:
        """Expose only artifacts that have actually been generated locally."""
        return [
            horizon for horizon in SUPPORTED_HORIZONS if self.path_for_horizon(horizon).is_file()
        ]

    def load(self, horizon: int = 1) -> None:
        try:
            if horizon not in SUPPORTED_HORIZONS:
                raise ValueError(f"Unsupported horizon: {horizon}")
            loaded = joblib.load(self.path_for_horizon(horizon))
            required = {
                "schema_version",
                "champion",
                "location",
                "latest_features",
                "history",
            }
            missing = required - set(loaded)
            if missing:
                raise ValueError(f"Model artifact is missing fields: {sorted(missing)}")
            if loaded.get("horizon_hours") != horizon:
                raise ValueError(
                    f"Model artifact horizon does not match requested horizon {horizon}"
                )
            # HTTP calls score one row. Per-tree thread dispatch costs more than
            # prediction here; API workers already provide request concurrency.
            # This is runtime-only: preserve the trained artifact byte-for-byte.
            if isinstance(loaded.get("model"), RandomForestRegressor):
                loaded["model"].n_jobs = 1
            select_forecast(loaded)
            self.artifacts[horizon] = loaded
            if horizon == 1:
                self.artifact = loaded
            self.error = None
            self.loaded_at = datetime.now(UTC).isoformat()
        except (OSError, ValueError, KeyError, TypeError, EOFError,
                ImportError, AttributeError, pickle.UnpicklingError) as exc:
            self.artifacts.pop(horizon, None)
            if horizon == 1:
                self.artifact = None
            logger.warning("Forecast artifact unavailable for horizon %s (%s)",
                           horizon, type(exc).__name__)
            self.error = "Model artifact is missing, incompatible or invalid."
            self.loaded_at = None

    def require(self, horizon: int = 1) -> dict[str, Any]:
        if horizon not in self.artifacts:
            self.load(horizon)
        artifact = self.artifacts.get(horizon)
        if artifact is None:
            raise HTTPException(
                status_code=503,
                detail=(
                    f"Forecast model for the {horizon}-hour horizon is unavailable: "
                    f"{self.error or 'unknown error'}"
                ),
            )
        return artifact


store = ModelStore()
scenario_logs = ScenarioLogStore()
alert_prefs = AlertPreferenceStore()
copilot_chats = CopilotChatStore()
copilot_limiter = AttemptLimiter(
    limit=12, window=60, backend=auth_store.backend, scope="copilot"
)


def require_supported_horizon(horizon: int) -> None:
    if horizon not in SUPPORTED_HORIZONS:
        supported = ", ".join(str(item) for item in SUPPORTED_HORIZONS)
        raise HTTPException(status_code=422, detail=f"horizon must be one of: {supported}")


def selected_forecast(horizon: int, target_time: str | None = None) -> tuple[dict, dict]:
    require_supported_horizon(horizon)
    artifact = store.require(horizon)
    try:
        return artifact, select_forecast(artifact, target_time)
    except ForecastSelectionError as exc:
        raise HTTPException(404, str(exc)) from exc


@asynccontextmanager
async def lifespan(_: FastAPI):
    store.load()
    if auth_store.backend.auto_migrate:
        try:
            auth_store.backend.migrate()
        except StorageUnavailableError:
            logger.warning("Account storage initialization failed; readiness is degraded.")
    yield


app = FastAPI(
    title="FlowCast API",
    version=SERVICE_VERSION,
    description="Historical traffic-volume forecasts for 1, 3, 6, 12 and 24 hours.",
    lifespan=lifespan,
)
app.router.route_class = OriginProtectedRoute

app.include_router(auth_router)

app.include_router(northline_router)


@app.exception_handler(StorageUnavailableError)
async def unavailable_storage(_: Request, _error: StorageUnavailableError) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={"detail": "Account storage is temporarily unavailable."},
        headers={"Cache-Control": "no-store", "Retry-After": "5"},
    )

origins = [
    origin.strip()
    for origin in os.getenv(
        "FLOWCAST_ALLOW_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next) -> Response:
    """Apply safe defaults and emit privacy-preserving request diagnostics."""
    incoming_id = request.headers.get("x-request-id", "")
    request_id = incoming_id if 8 <= len(incoming_id) <= 64 and all(
        char.isalnum() or char in "-_" for char in incoming_id
    ) else uuid.uuid4().hex
    started = time.perf_counter()
    request_metrics.start()
    status_code = 500
    try:
        if production_issues() and not request.url.path.startswith("/health"):
            response = JSONResponse(
                status_code=503, content={"detail": "Production configuration is not ready."}
            )
        else:
            response = await call_next(request)
        status_code = response.status_code
    except Exception:
        logger.exception("Unhandled request failure", extra={"request_id": request_id})
        raise
    finally:
        duration_ms = (time.perf_counter() - started) * 1000
        request_metrics.finish(status_code, duration_ms)
        logger.info(json.dumps({
            "event": "http_request", "request_id": request_id,
            "method": request.method, "path": request.url.path,
            "status": status_code, "duration_ms": round(duration_ms, 2),
        }, separators=(",", ":")))
    response.headers["X-Request-ID"] = request_id
    response.headers["Server-Timing"] = f"app;dur={duration_ms:.2f}"
    response.headers["X-FlowCast-Version"] = SERVICE_VERSION
    if commit_sha():
        response.headers["X-FlowCast-Commit"] = commit_sha()[:12]
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/health/live")
def liveness() -> dict[str, str]:
    """Process-only liveness must not fail because an external dependency is down."""
    return {"status": "alive"}


@app.get("/health/ready")
def readiness(response: Response) -> dict[str, Any]:
    models = {}
    for horizon in SUPPORTED_HORIZONS:
        try:
            artifact = store.require(horizon)
            models[str(horizon)] = {"ready": True, "model_version": artifact["model_version"]}
        except HTTPException:
            models[str(horizon)] = {"ready": False}
    database = auth_store.backend.probe()
    configuration = production_issues()
    ready = (all(model["ready"] for model in models.values())
             and database["connected"] and database["schema_ready"] and not configuration)
    response.status_code = 200 if ready else 503
    response.headers["Cache-Control"] = "no-store"
    return {
        "status": "ready" if ready else "not_ready", "models": models,
        "database": database, "configuration_issues": configuration,
        "copilot_configured": copilot_configured(),
        "build": build_metadata(),
        "runtime": request_metrics.snapshot(),
    }


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    if store.artifact is not None:
        return HealthResponse(
            status="ok",
            model_ready=True,
            model_version=store.artifact.get("model_version"),
            model_loaded_at=store.loaded_at,
            database_backend=auth_store.backend_name,
            commit_sha=commit_sha(),
        )
    store.load()
    if store.artifact is not None:
        return HealthResponse(
            status="ok",
            model_ready=True,
            model_version=store.artifact.get("model_version"),
            model_loaded_at=store.loaded_at,
            database_backend=auth_store.backend_name,
            commit_sha=commit_sha(),
        )
    return HealthResponse(
        status="degraded",
        model_ready=False,
        database_backend=auth_store.backend_name,
        commit_sha=commit_sha(),
        detail=store.error,
    )


@app.get("/api/v1/model")
def model_metadata(horizon: int = 1) -> dict[str, Any]:
    require_supported_horizon(horizon)
    artifact = store.require(horizon)
    model_file = store.path_for_horizon(horizon)
    size_kb = (
        round(model_file.stat().st_size / 1024, 2)
        if model_file.is_file()
        else artifact.get("artifact_size_kb")
    )
    active_cal = active_interval_calibration(artifact)
    active_subgroups = artifact.get(
        "cqr_subgroup_coverage"
        if active_cal["method"] == "cqr"
        else "interval_subgroup_coverage"
    )
    return {
        "model_version": artifact["model_version"],
        "model_name": artifact["champion"],
        "horizon_hours": artifact["horizon_hours"],
        "supported_horizons": list(SUPPORTED_HORIZONS),
        "available_horizons": store.available_horizons(),
        "target": artifact["target"],
        "units": artifact["units"],
        "data_mode": artifact["data_mode"],
        "source": artifact["source"],
        "source_period": artifact["source_period"],
        "location": artifact["location"],
        "evaluation": artifact["evaluation"],
        "feature_count": len(artifact["feature_columns"]),
        "evaluation_periods": artifact.get("evaluation_periods", {}),
        "row_counts": artifact.get("row_counts", {}),
        "error_analysis": artifact.get("error_analysis", {}),
        "diagnostics": artifact.get("diagnostics", {}),
        "monitoring": artifact.get("monitoring", {}),
        "data_quality": artifact.get("data_quality", {}),
        "prediction_intervals": artifact.get("prediction_intervals", {}),
        "cqr_intervals": artifact.get("cqr_intervals", {}),
        "interval_method": active_cal["method"],
        "interval_calibration": active_cal,
        "interval_subgroup_coverage": active_subgroups,
        "interval_subgroup_coverage_method": active_cal["method"] if active_subgroups else None,
        "cqr_subgroup_coverage": artifact.get("cqr_subgroup_coverage", {}),
        "global_feature_importance": artifact.get("global_feature_importance", []),
        "traffic_pattern_summary": artifact.get("traffic_pattern_summary", {}),
        "anomaly_training_period": artifact.get("anomaly_training_period"),
        "artifact_size_kb": size_kb,
    }


@app.get("/api/v1/forecast/latest", response_model=ForecastResponse)
def latest_forecast(horizon: int = 1, target_time: str | None = None) -> ForecastResponse:
    artifact, selected = selected_forecast(horizon, target_time)
    return ForecastResponse(
        location=Location(**artifact["location"]),
        source=artifact["source"],
        **selected,
    )


@app.get("/api/v1/forecast/explain", response_model=ForecastExplanation)
def explain_latest_forecast(
    horizon: int = 1, target_time: str | None = None
) -> ForecastExplanation:
    """Return transparent model sensitivity estimates for the current forecast input."""
    artifact, selected = selected_forecast(horizon, target_time)
    if artifact.get("model") is None or not artifact.get("feature_reference"):
        raise HTTPException(
            status_code=409,
            detail=f"Sensitivity unavailable: {artifact['champion']} baseline or missing inputs.",
        )
    features = selected["features"]
    return ForecastExplanation(
        **identity(selected),
        predicted_volume=selected["predicted_volume"],
        contributions=local_feature_contributions(
            artifact["model"], features, artifact["feature_reference"]
        )[:8],
        global_feature_importance=artifact.get("global_feature_importance", [])[:8],
        disclaimer=(
            "Feature sensitivities describe this model's associations around a training-data "
            "reference value. They do not establish real-world causation."
        ),
    )


@app.get("/api/v1/forecast/explain/shap", response_model=ShapForecastExplanation)
def explain_latest_forecast_with_shap(
    horizon: int = 1, target_time: str | None = None
) -> ShapForecastExplanation:
    """Return additive SHAP values for one supported model forecast."""
    artifact, selected = selected_forecast(horizon, target_time)
    if artifact.get("model") is None or not artifact.get("feature_reference"):
        raise HTTPException(
            409, f"SHAP is unavailable for the {artifact['champion']} baseline or this artifact."
        )
    try:
        result = explain_with_shap(
            artifact["model"], selected["features"], artifact["feature_reference"]
        )
    except ShapUnavailableError as exc:
        raise HTTPException(503, str(exc)) from exc
    return ShapForecastExplanation(
        **identity(selected),
        base_value=result["base_value"],
        predicted_volume=max(0.0, result["prediction"]),
        contributions=result["contributions"],
        summary=result.get("summary", ""),
        disclaimer="SHAP values explain this trained model's output; they do not prove causation.",
    )


@app.get("/api/v1/intelligence/hourly-pattern", response_model=list[TrafficPatternPoint])
def hourly_traffic_pattern() -> list[TrafficPatternPoint]:
    """Return observed weekday-hour averages for the represented source corridor."""
    artifact = store.require()
    pattern = artifact.get("traffic_patterns")
    if not pattern:
        raise HTTPException(
            status_code=409,
            detail="This model artifact does not include traffic patterns. Retrain the model.",
        )
    return [TrafficPatternPoint(**point) for point in pattern]


@app.get("/api/v1/intelligence/summary")
def traffic_intelligence_summary() -> dict[str, Any]:
    """Return observed weekday, weekend, holiday, and peak-hour statistics."""
    artifact = store.require()
    summary = artifact.get("traffic_pattern_summary")
    if not summary:
        raise HTTPException(
            status_code=409,
            detail="This model artifact does not include traffic summaries. Retrain the model.",
        )
    return {
        "source": artifact["source"],
        "source_period": artifact["source_period"],
        "location": artifact["location"],
        "summary": summary,
    }


@app.get("/api/v1/intelligence/anomalies", response_model=list[TrafficAnomaly])
def recent_traffic_anomalies(
    limit: int = 24, horizon: int = 1, target_time: str | None = None
) -> list[TrafficAnomaly]:
    """Return unusual held-out historical observations from the loaded artifact."""
    if not 1 <= limit <= 72:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 72")
    require_supported_horizon(horizon)
    artifact, selected = selected_forecast(horizon, target_time)
    history = artifact.get("history", [])
    if not history or "timestamp" not in history[0].get("anomaly", {}):
        raise HTTPException(
            status_code=409,
            detail="This model artifact does not include anomaly scoring. Retrain the model.",
        )
    return [
        TrafficAnomaly(
            **point["anomaly"],
        )
        for point in [
            p
            for p in history
            if p.get("anomaly", {}).get("timestamp", "") <= selected["issue_time"]
        ][-limit:]
        if point["anomaly"]["is_anomaly"]
    ]


@app.get("/api/v1/intelligence/alerts", response_model=TrafficAlertResponse)
def intelligent_traffic_alerts(
    request: Request,
    volume_threshold: float | None = None,
    uncertainty_width_threshold: float | None = None,
    horizon: int = 1,
    target_time: str | None = None,
) -> TrafficAlertResponse:
    """Evaluate explainable advisory alerts from historical model outputs only."""
    require_supported_horizon(horizon)
    user = auth_store.current_user(request.cookies.get(COOKIE_NAME))
    prefs = (
        alert_prefs.get(user.id)
        if user is not None
        else {
            "volume_threshold": 5000.0,
            "uncertainty_width_threshold": 1000.0,
            "dismissed_ids": [],
        }
    )
    resolved_volume = float(
        volume_threshold if volume_threshold is not None else prefs["volume_threshold"]
    )
    resolved_width = float(
        uncertainty_width_threshold
        if uncertainty_width_threshold is not None
        else prefs["uncertainty_width_threshold"]
    )
    if (
        not math.isfinite(resolved_volume)
        or not math.isfinite(resolved_width)
        or resolved_volume < 0
        or resolved_width <= 0
    ):
        raise HTTPException(status_code=422, detail="Alert thresholds must be positive.")

    artifact, selected = selected_forecast(horizon, target_time)
    alerts: list[TrafficAlert] = []
    dismissed = set(prefs.get("dismissed_ids", []))
    issue_time = selected["issue_time"]
    prediction = selected["predicted_volume"]
    if prediction >= resolved_volume:
        alert_id = f"volume_threshold:{horizon}:{issue_time}"
        alerts.append(
            TrafficAlert(
                id=alert_id,
                kind="volume_threshold",
                severity="high" if prediction >= resolved_volume * 1.2 else "medium",
                title="High forecast traffic volume",
                detail=(
                    f"The {horizon}-hour historical forecast is {round(prediction, 1)} "
                    f"vehicles/hour, above the configured threshold of {resolved_volume}."
                ),
                timestamp=issue_time,
                read=alert_id in dismissed,
            )
        )
    intervals = selected["prediction_intervals"]
    interval_95 = intervals.get("95")
    if interval_95 and interval_95["upper"] - interval_95["lower"] >= resolved_width:
        alert_id = f"forecast_uncertainty:{horizon}:{issue_time}"
        alerts.append(
            TrafficAlert(
                id=alert_id,
                kind="forecast_uncertainty",
                severity="medium",
                title="Wide forecast uncertainty",
                detail=(
                    "The 95% calibrated interval is wider than the configured advisory threshold; "
                    "review conditions before operational action."
                ),
                timestamp=issue_time,
                read=alert_id in dismissed,
            )
        )
    anomaly = selected.get("anomaly") or {}
    if anomaly.get("is_anomaly") and anomaly.get("timestamp") == issue_time:
        alert_id = f"traffic_anomaly:{horizon}:{issue_time}"
        alerts.append(
            TrafficAlert(
                id=alert_id,
                kind="traffic_anomaly",
                severity=anomaly["severity"],
                title="Observed unusual traffic pattern",
                detail=(
                    "The selected issue-time observation differs from the training operating "
                    "envelope. This is a triage signal, not a confirmed incident."
                ),
                timestamp=issue_time,
                value_kind="observed",
                read=alert_id in dismissed,
            )
        )
    for alert in alerts:
        alert.context = identity(selected)
    return TrafficAlertResponse(
        context=identity(selected),
        evaluated_at=issue_time,
        alerts=alerts,
        unread_count=sum(1 for alert in alerts if not alert.read),
        disclaimer=(
            "Alerts are model-derived historical decision-support signals, not live incident "
            "notifications or guarantees of traffic conditions."
        ),
    )


@app.get("/api/v1/intelligence/alerts/preferences")
def get_alert_preferences(request: Request) -> dict[str, Any]:
    user = auth_store.current_user(request.cookies.get(COOKIE_NAME))
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in to manage alert preferences.")
    try:
        return alert_prefs.get(user.id)
    except StorageUnavailableError as exc:
        raise HTTPException(503, "Alert preferences storage is temporarily unavailable.") from exc


@app.put("/api/v1/intelligence/alerts/preferences")
def update_alert_preferences(request: Request, payload: AlertPreferencesRequest) -> dict[str, Any]:
    check_origin(request)
    user = auth_store.current_user(request.cookies.get(COOKIE_NAME))
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in to update alert preferences.")
    try:
        return alert_prefs.save(
            user.id,
            volume_threshold=payload.volume_threshold,
            uncertainty_width_threshold=payload.uncertainty_width_threshold,
        )
    except StorageUnavailableError as exc:
        raise HTTPException(503, "Alert preferences storage is temporarily unavailable.") from exc


@app.post("/api/v1/intelligence/alerts/acknowledge")
def acknowledge_alerts(request: Request, payload: AlertAcknowledgeRequest) -> dict[str, Any]:
    check_origin(request)
    user = auth_store.current_user(request.cookies.get(COOKIE_NAME))
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in to acknowledge alerts.")
    try:
        current = alert_prefs.get(user.id)
        updated_ids = list(dict.fromkeys([*current["dismissed_ids"], *payload.alert_ids]))
        return alert_prefs.save(
            user.id,
            volume_threshold=current["volume_threshold"],
            uncertainty_width_threshold=current["uncertainty_width_threshold"],
            dismissed_ids=updated_ids,
        )
    except StorageUnavailableError as exc:
        raise HTTPException(503, "Alert preferences storage is temporarily unavailable.") from exc


@app.post("/api/v1/scenarios/weather", response_model=WeatherScenarioResponse)
def weather_scenario(request: Request, payload: WeatherScenarioRequest) -> WeatherScenarioResponse:
    """Score a bounded weather counterfactual using the loaded model artifact."""
    check_origin(request)
    artifact, selected = selected_forecast(payload.horizon, payload.target_time)
    for field in ("issue_time", "model_version"):
        if getattr(payload, field) is not None and getattr(payload, field) != selected[field]:
            raise HTTPException(409, "Forecast context changed. Refresh before simulating.")

    overrides = payload.model_dump(
        exclude_none=True, include={"temp", "rain_1h", "snow_1h", "clouds_all"}
    )
    if not overrides:
        raise HTTPException(status_code=422, detail="Provide at least one weather override.")
    try:
        scenario_features = weather_scenario_features(selected["features"], overrides)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    scenario_input = pd.DataFrame([scenario_features], columns=artifact["feature_columns"])
    baseline = selected["predicted_volume"]
    scenario = (
        float(artifact["model"].predict(scenario_input)[0])
        if artifact.get("model") is not None
        else baseline
    )
    scenario = max(0.0, round(scenario, 1))
    difference = round(scenario - baseline, 1)
    warnings = scenario_distribution_warnings(overrides, artifact.get("weather_training_support"))
    if artifact.get("model") is None:
        warnings.append(
            f"The {artifact['champion']} baseline does not use weather; its estimate is unchanged."
        )
    saved = False
    user = auth_store.current_user(request.cookies.get(COOKIE_NAME))
    if user:
        try:
            saved = bool(
                scenario_logs.record(
                    user_id=user.id,
                    name=(payload.name or "").strip(),
                    model_version=artifact["model_version"],
                    overrides=overrides,
                    baseline_prediction=baseline,
                    scenario_prediction=scenario,
                    difference=difference,
                    context=identity(selected),
                )
            )
            if not saved:
                warnings.append("Scenario computed but storage is disabled; it has not been saved.")
        except StorageUnavailableError:
            logger.warning("Unable to persist weather scenario log; returning prediction anyway.")
            warnings.append("Scenario computed but storage is unavailable; it has not been saved.")

    return WeatherScenarioResponse(
        context=identity(selected),
        saved=saved,
        baseline_prediction=baseline,
        scenario_prediction=scenario,
        difference=difference,
        overrides=overrides,
        warnings=warnings,
        units=artifact["units"],
        model_version=artifact["model_version"],
        disclaimer=(
            "Counterfactual model output only. It changes weather inputs while holding "
            "calendar and traffic-history features fixed; it is not a weather forecast."
        ),
    )


@app.get("/api/v1/scenarios/recent", response_model=list[ScenarioLogEntry])
def recent_scenarios(request: Request, limit: int = 10) -> list[ScenarioLogEntry]:
    if not 1 <= limit <= 50:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 50")
    user = auth_store.current_user(request.cookies.get(COOKIE_NAME))
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in to view saved scenarios.")
    try:
        entries = scenario_logs.recent(user_id=user.id, limit=limit)
        return [ScenarioLogEntry(**entry) for entry in entries]
    except StorageUnavailableError as exc:
        raise HTTPException(503, "Scenario storage is temporarily unavailable.") from exc


@app.patch("/api/v1/scenarios/{scenario_id}")
def rename_scenario(
    scenario_id: int, request: Request, payload: ScenarioRenameRequest
) -> dict[str, Any]:
    check_origin(request)
    user = auth_store.current_user(request.cookies.get(COOKIE_NAME))
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in to manage saved scenarios.")
    try:
        if not scenario_logs.rename(user_id=user.id, scenario_id=scenario_id, name=payload.name):
            raise HTTPException(status_code=404, detail="Saved scenario not found.")
    except StorageUnavailableError as exc:
        raise HTTPException(503, "Scenario storage is temporarily unavailable.") from exc
    return {"id": scenario_id, "name": payload.name.strip()}


@app.delete("/api/v1/scenarios/{scenario_id}")
def delete_scenario(scenario_id: int, request: Request) -> dict[str, int]:
    check_origin(request)
    user = auth_store.current_user(request.cookies.get(COOKIE_NAME))
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in to delete saved scenarios.")
    try:
        if not scenario_logs.delete(user_id=user.id, scenario_id=scenario_id):
            raise HTTPException(status_code=404, detail="Saved scenario not found.")
    except StorageUnavailableError as exc:
        raise HTTPException(503, "Scenario storage is temporarily unavailable.") from exc
    return {"deleted": scenario_id}


_PROBE_CACHE_LOCK = threading.Lock()
_PROBE_CACHE: dict[str, Any] = {"key": None, "expires": 0.0, "value": None}


def _cached_database_probe(ttl_seconds: float = 30.0) -> dict[str, Any]:
    """Reuse recent non-critical monitoring probe results to avoid per-request remote DB latency."""
    backend = auth_store.backend
    cache_key = (id(backend), backend.backend_name, backend.database_url, str(backend.path))
    now = time.monotonic()
    with _PROBE_CACHE_LOCK:
        if _PROBE_CACHE["key"] == cache_key and now < _PROBE_CACHE["expires"]:
            return dict(_PROBE_CACHE["value"])
    result = backend.probe()
    with _PROBE_CACHE_LOCK:
        _PROBE_CACHE.update({"key": cache_key, "expires": now + ttl_seconds, "value": dict(result)})
    return result


_LIVE_FEED_CACHE_LOCK = threading.Lock()
_LIVE_FEED_CACHE: dict[str, Any] = {"expires": 0.0, "value": None}


def _cached_open_meteo_feed(ttl_seconds: float = 600.0) -> dict[str, Any]:
    now = time.monotonic()
    with _LIVE_FEED_CACHE_LOCK:
        if _LIVE_FEED_CACHE["value"] is not None and now < _LIVE_FEED_CACHE["expires"]:
            return dict(_LIVE_FEED_CACHE["value"])
    fetched_at = datetime.now(UTC).isoformat()
    cache_seconds = ttl_seconds
    try:
        rows = fetch_open_meteo_forecast(
            max_horizon_hours=6, timeout=5.0, issued_at=fetched_at
        )
        if not rows:
            raise ValueError("No upcoming weather targets returned")
        first_target = datetime.fromisoformat(rows[0]["target_time"])
        if first_target.tzinfo is None:
            raise ValueError("Weather target timestamp must include a timezone")
        # Refresh at the first target instant so "next hours" never becomes past weather.
        cache_seconds = min(
            cache_seconds, max(0.0, (first_target - datetime.now(UTC)).total_seconds())
        )
        result: dict[str, Any] = {
            "provider": "Open-Meteo",
            "status": "available",
            "fetched_at": fetched_at,
            "timezone": "UTC",
            "horizon_count": len(rows),
            "next_hours": rows[:4],
            "error": None,
        }
    except (OSError, ValueError, KeyError) as exc:
        result = {
            "provider": "Open-Meteo",
            "status": "unavailable",
            "fetched_at": fetched_at,
            "timezone": "UTC",
            "horizon_count": 0,
            "next_hours": [],
            "error": f"Live weather forecast feed unavailable ({type(exc).__name__}).",
        }
    with _LIVE_FEED_CACHE_LOCK:
        _LIVE_FEED_CACHE.update({"expires": now + cache_seconds, "value": dict(result)})
    return result


@app.get("/api/v1/system/monitoring")
def system_monitoring(horizon: int = 1, target_time: str | None = None) -> dict[str, Any]:
    require_supported_horizon(horizon)
    artifact, selected = selected_forecast(horizon, target_time)
    model_file = store.path_for_horizon(horizon)
    size_kb = (
        round(model_file.stat().st_size / 1024, 2)
        if model_file.is_file()
        else artifact.get("artifact_size_kb")
    )
    return {
        "service_version": SERVICE_VERSION,
        "build": build_metadata(),
        "runtime": request_metrics.snapshot(),
        "database_backend": auth_store.backend_name,
        "database": _cached_database_probe(),
        "copilot_configured": copilot_configured(),
        "horizon_hours": horizon,
        "available_horizons": store.available_horizons(),
        "model_version": artifact["model_version"],
        "champion": artifact["champion"],
        "artifact_size_kb": size_kb,
        "trained_at": artifact.get("trained_at"),
        "latest_issue_time": artifact.get("latest_issue_time"),
        "monitoring": artifact.get("monitoring", {}),
        "evaluation": artifact.get("evaluation", {}),
        "context": identity(selected),
        "replay_window": replay_monitoring(artifact, selected),
        "drift_scope": "Full training vs held-out test retrospective; not measured as of replay.",
        "evaluation_periods": artifact.get("evaluation_periods", {}),
        "sample_counts": artifact.get("row_counts", {}),
        "interval_method": active_interval_calibration(artifact)["method"],
        "interval_calibration": active_interval_calibration(artifact),
        "cqr_intervals": artifact.get("cqr_intervals", {}),
    }


@app.get("/api/v1/system/live-feeds")
def system_live_feeds() -> dict[str, Any]:
    """Return cached live Open-Meteo weather status and honest detector feed readiness."""
    art = store.artifacts.get(1) or {}
    return {
        "corridor": "I-94 ATR 301 Westbound (Minneapolis–St Paul)",
        "interval_method": active_interval_calibration(art)["method"],
        "weather_feed": _cached_open_meteo_feed(),
        "traffic_feed": {
            "provider": "UCI Historical Replay",
            "mode": "historical_replay",
            "live_connected": False,
            "detail": (
                "No live highway detector stream is connected; MnDOT IRIS and TomTom "
                "ingestion adapters are available in ml/ingestion/traffic.py."
            ),
        },
    }


@app.get("/api/v1/copilot/status")
def get_copilot_status() -> dict[str, Any]:
    return {
        "configured": copilot_configured(),
        "provider": "gemini",
        "tools": [tool["name"] for tool in TOOL_DECLARATIONS],
        "detail": (
            "Provider key is configured. A successful grounded request verifies availability."
            if copilot_configured()
            else "Set GEMINI_API_KEY on the server to enable AI Copilot answers."
        ),
    }


@app.get("/api/v1/copilot/history")
def get_copilot_history(request: Request) -> list[dict[str, Any]]:
    user = auth_store.current_user(request.cookies.get(COOKIE_NAME))
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in to view Copilot conversation history.")
    try:
        return copilot_chats.list_recent(user_id=user.id)
    except StorageUnavailableError as exc:
        raise HTTPException(503, "Copilot chat history is temporarily unavailable.") from exc


@app.delete("/api/v1/copilot/history")
def clear_copilot_history(request: Request) -> dict[str, str]:
    check_origin(request)
    user = auth_store.current_user(request.cookies.get(COOKIE_NAME))
    if user is None:
        raise HTTPException(
            status_code=401, detail="Sign in to clear Copilot conversation history."
        )
    try:
        copilot_chats.clear(user_id=user.id)
    except StorageUnavailableError as exc:
        raise HTTPException(503, "Copilot chat history is temporarily unavailable.") from exc
    return {"status": "cleared"}


@app.post("/api/v1/copilot/chat", response_model=CopilotChatResponse)
def copilot_chat(request: Request, payload: CopilotChatRequest) -> CopilotChatResponse:
    check_origin(request)
    require_supported_horizon(payload.horizon)
    if not copilot_configured():
        raise HTTPException(
            503, "AI Copilot is disabled because GEMINI_API_KEY is not configured on the server."
        )
    copilot_limiter.check(client_identifier(request))
    _, selected = selected_forecast(payload.horizon, payload.target_time)
    for field in ("issue_time", "model_version"):
        if getattr(payload, field) is not None and getattr(payload, field) != selected[field]:
            raise HTTPException(409, "Active forecast changed. Refresh the workspace.")
    try:
        user = auth_store.current_user(request.cookies.get(COOKIE_NAME))
        history = copilot_chats.list_recent(user_id=user.id, limit=6) if user else []
        result = answer_question(
            payload.question,
            store,
            history=history,
            horizon=payload.horizon,
            target_time=selected["target_time"],
            context=identity(selected),
            scenario_reader=(lambda limit: scenario_logs.recent(user_id=user.id, limit=limit))
            if user
            else None,
            alert_reader=lambda: intelligent_traffic_alerts(
                request, horizon=payload.horizon, target_time=selected["target_time"]
            ).model_dump(),
        )
    except CopilotUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except StorageUnavailableError as exc:
        raise HTTPException(
            503, "Copilot account storage is unavailable. The dashboard remains available."
        ) from exc
    if user:
        try:
            copilot_chats.append(user_id=user.id, role="user", content=payload.question.strip())
            copilot_chats.append(
                user_id=user.id,
                role="assistant",
                content=result["answer"],
                tools_used=result["tools_used"],
            )
        except StorageUnavailableError:
            logger.warning("Unable to persist Copilot chat exchange.")
    return CopilotChatResponse(**result)


@app.get("/api/v1/history", response_model=list[HistoryPoint])
def history(limit: int = 48, horizon: int = 1) -> list[HistoryPoint]:
    if not 1 <= limit <= 72:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 72")
    require_supported_horizon(horizon)
    artifact = store.require(horizon)
    result = []
    for point in artifact["history"][-limit:]:
        if all(
            key in point
            for key in (
                "issue_time",
                "target_time",
                "horizon_hours",
                "model_version",
                "prediction_intervals",
            )
        ):
            try:
                validate_identity(point, artifact)
            except ForecastSelectionError as exc:
                raise HTTPException(409, str(exc)) from exc
            result.append(
                HistoryPoint(
                    **point, absolute_error=round(abs(point["actual"] - point["predicted"]), 1)
                )
            )
            continue
        _, selected = selected_forecast(horizon, point["timestamp"])
        result.append(
            HistoryPoint(
                **identity(selected),
                timestamp=selected["target_time"],
                actual=selected["actual"],
                predicted=selected["predicted_volume"],
                absolute_error=selected["absolute_error"],
                prediction_intervals=selected["prediction_intervals"],
            )
        )
    return result
