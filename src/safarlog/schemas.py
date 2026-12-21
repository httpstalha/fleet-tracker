"""Pydantic request schemas for the FastAPI app."""

from __future__ import annotations

from pydantic import BaseModel, Field

from .models import FuelLog, MaintenanceRecord, Vehicle


class VehicleIn(BaseModel):
    id: str
    vehicle_type: str = "delivery_van"
    fuel_type: str = "petrol"
    tank_capacity_l: float = Field(default=40.0, gt=0)
    expected_km_per_l_min: float | None = Field(default=None, gt=0)
    expected_km_per_l_max: float | None = Field(default=None, gt=0)
    odometer_km: float = Field(default=0.0, ge=0)
    primary_driver: str = ""

    def to_model(self) -> Vehicle:
        return Vehicle(**self.model_dump())


class FuelLogIn(BaseModel):
    date: str
    vehicle_id: str
    driver: str
    odometer_km: float = Field(ge=0)
    litres: float = Field(gt=0)
    price_per_litre_pkr: float = Field(gt=0)
    full_tank: bool = True
    station: str = ""

    def to_model(self) -> FuelLog:
        return FuelLog(**self.model_dump())


class MaintenanceIn(BaseModel):
    vehicle_id: str
    service: str
    date: str
    odometer_km: float = Field(ge=0)
    cost_pkr: float = Field(default=0.0, ge=0)
    notes: str = ""

    def to_model(self) -> MaintenanceRecord:
        return MaintenanceRecord(**self.model_dump())


class FleetRequest(BaseModel):
    vehicles: list[VehicleIn]
    fuel_logs: list[FuelLogIn] = []
    maintenance_records: list[MaintenanceIn] = []
    as_of: str | None = None
    price_change_pct: float = 0.0

    def models(self):
        return ([v.to_model() for v in self.vehicles],
                [l.to_model() for l in self.fuel_logs],
                [r.to_model() for r in self.maintenance_records])


class VehicleSummaryRequest(FleetRequest):
    vehicle_id: str


class MaintenanceRequest(FleetRequest):
    horizon_days: int = Field(default=30, ge=1, le=365)


class ForecastRequest(FleetRequest):
    pass
