"""Northline read-only historical analytics routes; no public retraining or uploads."""

from enum import IntEnum

from fastapi import APIRouter, HTTPException, Query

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
    except FileNotFoundError as error:
        raise HTTPException(503, "Northline data/models are not prepared locally yet") from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@router.get("/summary")
def summary():
    return run(service.summary)


@router.get("/forecast")
def forecast(road_id: str, horizon: Horizon = Horizon.half_hour, issue_time: str | None = None):
    return run(service.forecast, road_id, horizon, issue_time)


@router.get("/history")
def history(road_id: str, limit: int = Query(default=96, ge=1, le=1000)):
    return run(service.history, road_id, limit)


@router.get("/evaluation")
def evaluation(horizon: Horizon = Horizon.half_hour):
    return run(service.evaluation, horizon)


@router.get("/explanation")
def explanation(road_id: str, issue_time: str, horizon: Horizon = Horizon.half_hour):
    return run(service.explanation, road_id, horizon, issue_time)


@router.get("/monitoring")
def monitoring(road_id: str, as_of: str, horizon: Horizon = Horizon.half_hour):
    return run(service.monitoring, road_id, horizon, as_of)


@router.get("/scenario")
def scenario(
    road_id: str,
    issue_time: str,
    horizon: Horizon = Horizon.half_hour,
    temperature: float = Query(ge=-60, le=60),
    rainfall: float = Query(ge=0, le=300),
    visibility: float = Query(ge=0, le=100000),
):
    return run(
        service.forecast,
        road_id,
        horizon,
        issue_time,
        {"temperature": temperature, "rainfall": rainfall, "visibility": visibility},
    )
