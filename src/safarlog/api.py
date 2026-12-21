"""FastAPI application for SafarLog."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException, Query

from . import DISCLAIMER, __version__
from .config import Settings
from .models import parse_date
from .sample import generate_sample_fleet
from .schemas import (FleetRequest, ForecastRequest, MaintenanceRequest,
                      VehicleSummaryRequest)
from .service import (analyze_fleet, defaults_payload, forecast_payload,
                      maintenance_payload, sample_report, vehicle_summary)

settings = Settings.from_env()
app = FastAPI(
    title=settings.project_name,
    version=__version__,
    description=(
        "Fleet fuel, mileage and maintenance tracking for small Pakistani "
        "fleets: full-to-full mileage, fuel-theft/wastage anomaly flags, "
        "cost per km, fair driver ranking, maintenance planning and "
        "next-month fuel budget forecasting. " + DISCLAIMER),
)


def _guard(callable_):
    try:
        return callable_()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/")
def root() -> dict:
    return {"service": settings.project_name, "version": __version__,
            "currency": settings.currency, "disclaimer": DISCLAIMER,
            "docs": "/docs"}


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "version": __version__}


@app.get("/defaults")
def defaults() -> dict:
    """Illustrative, editable maintenance intervals and cost ranges."""
    return defaults_payload()


@app.get("/sample")
def sample(price_change_pct: float = Query(default=0.0)) -> dict:
    """Full analysis of the seeded synthetic demo fleet."""
    return sample_report(price_change_pct=price_change_pct)


@app.get("/sample/vehicles/{vehicle_id}")
def sample_vehicle(vehicle_id: str) -> dict:
    fleet = generate_sample_fleet()
    return _guard(lambda: vehicle_summary(
        fleet["vehicles"], fleet["logs"], fleet["records"], vehicle_id,
        as_of=fleet["as_of"]))


@app.get("/sample/maintenance")
def sample_maintenance(horizon_days: int = Query(default=30, ge=1, le=365)) -> dict:
    fleet = generate_sample_fleet()
    return maintenance_payload(fleet["vehicles"], fleet["logs"],
                               fleet["records"], as_of=fleet["as_of"],
                               horizon_days=horizon_days)


@app.get("/sample/forecast")
def sample_forecast(price_change_pct: float = Query(default=0.0)) -> dict:
    fleet = generate_sample_fleet()
    return forecast_payload(fleet["vehicles"], fleet["logs"],
                            price_change_pct=price_change_pct)


@app.post("/analyze")
def analyze(request: FleetRequest) -> dict:
    vehicles, logs, records = _guard(request.models)
    as_of = _guard(lambda: parse_date(request.as_of)) if request.as_of else None
    return _guard(lambda: analyze_fleet(
        vehicles, logs, records, as_of=as_of,
        price_change_pct=request.price_change_pct))


@app.post("/vehicle-summary")
def post_vehicle_summary(request: VehicleSummaryRequest) -> dict:
    vehicles, logs, records = _guard(request.models)
    as_of = _guard(lambda: parse_date(request.as_of)) if request.as_of else None
    return _guard(lambda: vehicle_summary(
        vehicles, logs, records, request.vehicle_id, as_of=as_of))


@app.post("/maintenance/due")
def maintenance_due(request: MaintenanceRequest) -> dict:
    vehicles, logs, records = _guard(request.models)
    return _guard(lambda: maintenance_payload(
        vehicles, logs, records, as_of=request.as_of,
        horizon_days=request.horizon_days))


@app.post("/forecast")
def forecast(request: ForecastRequest) -> dict:
    vehicles, logs, _records = _guard(request.models)
    return _guard(lambda: forecast_payload(
        vehicles, logs, price_change_pct=request.price_change_pct))
