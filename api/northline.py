"""Northline read-only historical analytics routes; no public retraining or uploads."""

from enum import IntEnum
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Response

from ml.northline import service

router = APIRouter(prefix="/api/v1/northline", tags=["Northline"])


class Horizon(IntEnum):
    half_hour = 30
    hour = 60
    ninety_minutes = 90
    two_hours = 120


def run(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except service.AnalysisContextError as error:
        raise HTTPException(409, str(error)) from error
    except FileNotFoundError as error:
        raise HTTPException(503, "Northline data/models are not prepared locally yet") from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@router.get("/summary")
def summary():
    return run(service.summary)


@router.get("/forecast")
def forecast(
    road_id: str,
    horizon: Horizon = Horizon.half_hour,
    issue_time: str | None = None,
    model_family: Literal["classical", "sequence"] = "classical",
):
    if model_family == "sequence":
        return run(service.forecast, road_id, horizon, issue_time, model_family="sequence")
    return run(service.forecast, road_id, horizon, issue_time)


@router.get("/history")
def history(road_id: str, limit: int = Query(default=96, ge=1, le=1000)):
    return run(service.history, road_id, limit)


@router.get("/evaluation")
def evaluation(horizon: Horizon = Horizon.half_hour):
    return run(service.evaluation, horizon)


@router.get("/heatmap")
def heatmap(start: str | None = None, end: str | None = None):
    return run(service.heatmap, start, end)


@router.get("/comparison")
def comparison(start: str | None = None, end: str | None = None):
    return run(service.comparison, start, end)


@router.get("/weather-analysis")
def weather_analysis(start: str | None = None, end: str | None = None):
    return run(service.weather_analysis, start, end)


@router.get("/sequences")
def sequences(horizon: Horizon = Horizon.half_hour):
    return run(service.sequences, horizon)


@router.get("/export.csv")
def export_csv(
    road_id: Annotated[list[str] | None, Query()] = None,
    start: str | None = None,
    end: str | None = None,
):
    content = run(service.export_csv, road_id or [], start, end)
    return Response(
        content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="northline-observations.csv"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/explanation")
def explanation(
    road_id: str, issue_time: str, horizon: Horizon = Horizon.half_hour,
    model_family: Literal["classical", "sequence"] = "classical",
    model_version: str | None = None, model: str | None = None, target_time: str | None = None,
):
    return run(service.analyze, "explanation", road_id, horizon, issue_time,
               model_family=model_family, model_version=model_version,
               model=model, target_time=target_time)


@router.get("/anomalies")
def anomalies(road_id: str | None = None, limit: int = Query(default=20, ge=1, le=200)):
    return run(service.detect_segment_anomalies, road_id, limit)


@router.get("/monitoring")
def monitoring(
    road_id: str, as_of: str, horizon: Horizon = Horizon.half_hour,
    issue_time: str | None = None,
    model_family: Literal["classical", "sequence"] = "classical",
    model_version: str | None = None, model: str | None = None, target_time: str | None = None,
):
    return run(service.analyze_monitoring, road_id, horizon, as_of, issue_time=issue_time,
               model_family=model_family, model_version=model_version,
               model=model, target_time=target_time)


@router.get("/scenario")
def scenario(
    road_id: str,
    issue_time: str,
    horizon: Horizon = Horizon.half_hour,
    temperature: float = Query(ge=-60, le=60),
    rainfall: float = Query(ge=0, le=300),
    visibility: float = Query(ge=0, le=100000),
    weather_condition: Literal["clear", "cloudy", "rain", "fog"] | None = None,
    model_family: Literal["classical", "sequence"] = "classical",
    model_version: str | None = None, model: str | None = None, target_time: str | None = None,
):
    payload: dict[str, float | str] = {
        "temperature": temperature,
        "rainfall": rainfall,
        "visibility": visibility,
    }
    if weather_condition is not None:
        payload["weather_condition"] = weather_condition
    return run(service.analyze, "scenario", road_id, horizon, issue_time,
               model_family=model_family, model_version=model_version,
               model=model, target_time=target_time, weather=payload)
