"""FlowCast HTTP API for model metadata and historical forecast demonstration."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import pandas as pd
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from api.db import ScenarioLogStore, StorageUnavailableError, load_local_env

load_local_env()

from api.auth import COOKIE_NAME, auth_store  # noqa: E402
from api.auth import router as auth_router  # noqa: E402
from ml.data import FEATURE_COLUMNS  # noqa: E402
from ml.explain import local_feature_contributions  # noqa: E402
from ml.intervals import forecast_intervals  # noqa: E402
from ml.scenarios import weather_scenario_features  # noqa: E402
from ml.shap_explain import ShapUnavailableError, explain_with_shap  # noqa: E402
from ml.train import SUPPORTED_HORIZONS, artifact_path  # noqa: E402

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL_PATH = ROOT / "artifacts" / "traffic_volume_1h.joblib"


class HealthResponse(BaseModel):
    status: str
    model_ready: bool
    service_version: str = "0.3.0"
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
    prediction_intervals: dict[str, dict[str, float]] = Field(default_factory=dict)


class FeatureContribution(BaseModel):
    feature: str
    value: float
    reference: float
    prediction_difference: float


class ForecastExplanation(BaseModel):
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
    horizon_hours: int
    base_value: float
    predicted_volume: float = Field(ge=0)
    contributions: list[ShapContribution]
    disclaimer: str


class WeatherScenarioRequest(BaseModel):
    """Counterfactual conditions for the next-hour forecast input."""

    temp: float | None = Field(default=None, ge=180, le=330)
    rain_1h: float | None = Field(default=None, ge=0, le=300)
    snow_1h: float | None = Field(default=None, ge=0, le=100)
    clouds_all: float | None = Field(default=None, ge=0, le=100)


class WeatherScenarioResponse(BaseModel):
    baseline_prediction: float = Field(ge=0)
    scenario_prediction: float = Field(ge=0)
    difference: float
    overrides: dict[str, float]
    units: str
    model_version: str
    disclaimer: str


class ScenarioLogEntry(BaseModel):
    id: int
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


class AnomalySignal(BaseModel):
    feature: str
    value: float
    reference: float
    difference: float


class TrafficAnomaly(BaseModel):
    timestamp: str
    actual: float = Field(ge=0)
    predicted: float = Field(ge=0)
    is_anomaly: bool
    normality_score: float
    severity: str
    signals: list[AnomalySignal]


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
        return artifact_path(horizon)

    def available_horizons(self) -> list[int]:
        """Expose only artifacts that have actually been generated locally."""
        return [
            horizon
            for horizon in SUPPORTED_HORIZONS
            if self.path_for_horizon(horizon).is_file()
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
            self.artifacts[horizon] = loaded
            if horizon == 1:
                self.artifact = loaded
            self.error = None
            self.loaded_at = datetime.now(UTC).isoformat()
        except (FileNotFoundError, OSError, ValueError, KeyError) as exc:
            self.artifacts.pop(horizon, None)
            if horizon == 1:
                self.artifact = None
            self.error = str(exc)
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


def require_supported_horizon(horizon: int) -> None:
    if horizon not in SUPPORTED_HORIZONS:
        supported = ", ".join(str(item) for item in SUPPORTED_HORIZONS)
        raise HTTPException(status_code=422, detail=f"horizon must be one of: {supported}")


@asynccontextmanager
async def lifespan(_: FastAPI):
    store.load()
    yield


app = FastAPI(
    title="FlowCast API",
    version="0.3.0",
    description="Historical one-hour traffic-volume forecast demonstration.",
    lifespan=lifespan,
)

app.include_router(auth_router)

origins = [
    origin.strip()
    for origin in os.getenv("FLOWCAST_ALLOW_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next) -> Response:
    """Apply safe defaults to API and documentation responses."""
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    return response


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    if store.artifact is not None:
        return HealthResponse(
            status="ok",
            model_ready=True,
            model_version=store.artifact.get("model_version"),
            model_loaded_at=store.loaded_at,
            database_backend=auth_store.backend_name,
        )
    store.load()
    if store.artifact is not None:
        return HealthResponse(
            status="ok",
            model_ready=True,
            model_version=store.artifact.get("model_version"),
            model_loaded_at=store.loaded_at,
            database_backend=auth_store.backend_name,
        )
    return HealthResponse(
        status="degraded",
        model_ready=False,
        database_backend=auth_store.backend_name,
        detail=store.error,
    )


@app.get("/api/v1/model")
def model_metadata(horizon: int = 1) -> dict[str, Any]:
    require_supported_horizon(horizon)
    artifact = store.require(horizon)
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
        "data_quality": artifact.get("data_quality", {}),
        "prediction_intervals": artifact.get("prediction_intervals", {}),
        "anomaly_training_period": artifact.get("anomaly_training_period"),
    }


@app.get("/api/v1/forecast/latest", response_model=ForecastResponse)
def latest_forecast(horizon: int = 1) -> ForecastResponse:
    require_supported_horizon(horizon)
    artifact = store.require(horizon)
    champion = artifact["champion"]
    if artifact.get("model") is not None:
        row = pd.DataFrame([artifact["latest_features"]], columns=FEATURE_COLUMNS)
        prediction = float(artifact["model"].predict(row)[0])
    else:
        prediction = float(artifact["latest_baselines"][champion])

    return ForecastResponse(
        location=Location(**artifact["location"]),
        issue_time=artifact["latest_issue_time"],
        target_time=artifact["latest_target_time"],
        horizon_hours=artifact["horizon_hours"],
        predicted_volume=max(0.0, round(prediction, 1)),
        units=artifact["units"],
        model_version=artifact["model_version"],
        model_name=champion,
        data_mode=artifact["data_mode"],
        source=artifact["source"],
        prediction_intervals=forecast_intervals(
            max(0.0, round(prediction, 1)), artifact.get("prediction_intervals", {})
        ),
    )


@app.get("/api/v1/forecast/explain", response_model=ForecastExplanation)
def explain_latest_forecast(horizon: int = 1) -> ForecastExplanation:
    """Return transparent model sensitivity estimates for the current forecast input."""
    require_supported_horizon(horizon)
    artifact = store.require(horizon)
    if artifact.get("model") is None or not artifact.get("feature_reference"):
        raise HTTPException(
            status_code=409,
            detail="This model artifact does not include forecast explanations. Retrain the model.",
        )
    features = artifact["latest_features"]
    model_input = pd.DataFrame([features], columns=FEATURE_COLUMNS)
    prediction = float(artifact["model"].predict(model_input)[0])
    return ForecastExplanation(
        horizon_hours=horizon,
        predicted_volume=max(0.0, round(prediction, 1)),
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
def explain_latest_forecast_with_shap(horizon: int = 1) -> ShapForecastExplanation:
    """Return additive SHAP values for one supported model forecast."""
    require_supported_horizon(horizon)
    artifact = store.require(horizon)
    if artifact.get("model") is None or not artifact.get("feature_reference"):
        raise HTTPException(409, "This model artifact does not include SHAP-ready features.")
    try:
        result = explain_with_shap(
            artifact["model"], artifact["latest_features"], artifact["feature_reference"]
        )
    except ShapUnavailableError as exc:
        raise HTTPException(503, str(exc)) from exc
    return ShapForecastExplanation(
        horizon_hours=horizon,
        base_value=result["base_value"],
        predicted_volume=max(0.0, result["prediction"]),
        contributions=result["contributions"][:10],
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


@app.get("/api/v1/intelligence/anomalies", response_model=list[TrafficAnomaly])
def recent_traffic_anomalies(limit: int = 24, horizon: int = 1) -> list[TrafficAnomaly]:
    """Return unusual held-out historical observations from the loaded artifact."""
    if not 1 <= limit <= 72:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 72")
    require_supported_horizon(horizon)
    artifact = store.require(horizon)
    history = artifact.get("history", [])
    if not history or "anomaly" not in history[0]:
        raise HTTPException(
            status_code=409,
            detail="This model artifact does not include anomaly scoring. Retrain the model.",
        )
    return [
        TrafficAnomaly(
            timestamp=point["timestamp"],
            actual=point["actual"],
            predicted=point["predicted"],
            **point["anomaly"],
        )
        for point in history[-limit:]
        if point["anomaly"]["is_anomaly"]
    ]


@app.post("/api/v1/scenarios/weather", response_model=WeatherScenarioResponse)
def weather_scenario(request: Request, payload: WeatherScenarioRequest) -> WeatherScenarioResponse:
    """Score a bounded weather counterfactual using the loaded model artifact."""
    artifact = store.require()
    if artifact.get("model") is None:
        raise HTTPException(
            status_code=409,
            detail="Weather scenarios require a trained regression model artifact.",
        )

    overrides = payload.model_dump(exclude_none=True)
    if not overrides:
        raise HTTPException(status_code=422, detail="Provide at least one weather override.")
    try:
        scenario_features = weather_scenario_features(artifact["latest_features"], overrides)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    baseline_input = pd.DataFrame([artifact["latest_features"]], columns=FEATURE_COLUMNS)
    scenario_input = pd.DataFrame([scenario_features], columns=FEATURE_COLUMNS)
    baseline = float(artifact["model"].predict(baseline_input)[0])
    scenario = float(
        artifact["model"].predict(scenario_input)[0]
    )
    baseline = max(0.0, round(baseline, 1))
    scenario = max(0.0, round(scenario, 1))
    difference = round(scenario - baseline, 1)
    user = auth_store.current_user(request.cookies.get(COOKIE_NAME))
    if user:
        try:
            scenario_logs.record(
                user_id=user.id,
                model_version=artifact["model_version"],
                overrides=overrides,
                baseline_prediction=baseline,
                scenario_prediction=scenario,
                difference=difference,
            )
        except StorageUnavailableError:
            logger.warning("Unable to persist weather scenario log; returning prediction anyway.")

    return WeatherScenarioResponse(
        baseline_prediction=baseline,
        scenario_prediction=scenario,
        difference=difference,
        overrides=overrides,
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


@app.get("/api/v1/history", response_model=list[HistoryPoint])
def history(limit: int = 48, horizon: int = 1) -> list[HistoryPoint]:
    if not 1 <= limit <= 72:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 72")
    require_supported_horizon(horizon)
    artifact = store.require(horizon)
    return [HistoryPoint(**point) for point in artifact["history"][-limit:]]
