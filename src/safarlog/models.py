"""Domain models: vehicles, fuel logs, trips and maintenance records."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

FUEL_TYPES = ("petrol", "diesel", "cng", "lpg")
VEHICLE_TYPES = (
    "delivery_van", "school_van", "rickshaw", "car", "pickup", "truck",
    "motorcycle", "bus", "other",
)


def parse_date(value) -> date:
    """Accept a date, datetime or ISO ``YYYY-MM-DD`` string."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value.strip())
    raise ValueError(f"cannot parse date from {value!r}")


def _positive(name: str, value: float) -> float:
    value = float(value)
    if value <= 0:
        raise ValueError(f"{name} must be positive, got {value}")
    return value


def _non_negative(name: str, value: float) -> float:
    value = float(value)
    if value < 0:
        raise ValueError(f"{name} must not be negative, got {value}")
    return value


@dataclass
class Vehicle:
    id: str
    vehicle_type: str = "delivery_van"
    fuel_type: str = "petrol"
    tank_capacity_l: float = 40.0
    expected_km_per_l_min: float | None = None
    expected_km_per_l_max: float | None = None
    odometer_km: float = 0.0
    primary_driver: str = ""

    def __post_init__(self) -> None:
        self.id = str(self.id).strip()
        if not self.id:
            raise ValueError("vehicle id must not be empty")
        self.vehicle_type = str(self.vehicle_type).strip().lower().replace(" ", "_")
        if self.vehicle_type not in VEHICLE_TYPES:
            raise ValueError(
                f"vehicle_type must be one of {VEHICLE_TYPES}, got {self.vehicle_type!r}")
        self.fuel_type = str(self.fuel_type).strip().lower()
        if self.fuel_type not in FUEL_TYPES:
            raise ValueError(f"fuel_type must be one of {FUEL_TYPES}, got {self.fuel_type!r}")
        self.tank_capacity_l = _positive("tank_capacity_l", self.tank_capacity_l)
        self.odometer_km = _non_negative("odometer_km", self.odometer_km)
        for name in ("expected_km_per_l_min", "expected_km_per_l_max"):
            value = getattr(self, name)
            if value is not None:
                setattr(self, name, _positive(name, value))
        if (self.expected_km_per_l_min is not None
                and self.expected_km_per_l_max is not None
                and self.expected_km_per_l_min > self.expected_km_per_l_max):
            raise ValueError("expected_km_per_l_min must be <= expected_km_per_l_max")

    @property
    def expected_km_per_l_mid(self) -> float | None:
        lo, hi = self.expected_km_per_l_min, self.expected_km_per_l_max
        if lo is not None and hi is not None:
            return (lo + hi) / 2
        return lo if lo is not None else hi

    def to_dict(self) -> dict:
        return {
            "id": self.id, "vehicle_type": self.vehicle_type,
            "fuel_type": self.fuel_type, "tank_capacity_l": self.tank_capacity_l,
            "expected_km_per_l_min": self.expected_km_per_l_min,
            "expected_km_per_l_max": self.expected_km_per_l_max,
            "odometer_km": self.odometer_km, "primary_driver": self.primary_driver,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Vehicle":
        return cls(
            id=data["id"],
            vehicle_type=data.get("vehicle_type") or "delivery_van",
            fuel_type=data.get("fuel_type") or "petrol",
            tank_capacity_l=float(data.get("tank_capacity_l") or 40.0),
            expected_km_per_l_min=_opt_float(data.get("expected_km_per_l_min")),
            expected_km_per_l_max=_opt_float(data.get("expected_km_per_l_max")),
            odometer_km=float(data.get("odometer_km") or 0.0),
            primary_driver=data.get("primary_driver") or "",
        )


def _opt_float(value) -> float | None:
    if value is None or value == "":
        return None
    return float(value)


@dataclass
class FuelLog:
    date: date
    vehicle_id: str
    driver: str
    odometer_km: float
    litres: float
    price_per_litre_pkr: float
    full_tank: bool = True
    station: str = ""

    def __post_init__(self) -> None:
        self.date = parse_date(self.date)
        self.vehicle_id = str(self.vehicle_id).strip()
        if not self.vehicle_id:
            raise ValueError("vehicle_id must not be empty")
        self.driver = str(self.driver).strip()
        if not self.driver:
            raise ValueError("driver must not be empty")
        self.odometer_km = _non_negative("odometer_km", self.odometer_km)
        self.litres = _positive("litres", self.litres)
        self.price_per_litre_pkr = _positive(
            "price_per_litre_pkr", self.price_per_litre_pkr)
        self.full_tank = _parse_bool(self.full_tank)

    @property
    def cost_pkr(self) -> float:
        return round(self.litres * self.price_per_litre_pkr, 2)

    def to_dict(self) -> dict:
        return {
            "date": self.date.isoformat(), "vehicle_id": self.vehicle_id,
            "driver": self.driver, "odometer_km": self.odometer_km,
            "litres": self.litres,
            "price_per_litre_pkr": self.price_per_litre_pkr,
            "full_tank": self.full_tank, "station": self.station,
            "cost_pkr": self.cost_pkr,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "FuelLog":
        return cls(
            date=parse_date(data["date"]), vehicle_id=data["vehicle_id"],
            driver=data["driver"], odometer_km=float(data["odometer_km"]),
            litres=float(data["litres"]),
            price_per_litre_pkr=float(data["price_per_litre_pkr"]),
            full_tank=_parse_bool(data.get("full_tank", True)),
            station=data.get("station") or "",
        )


def _parse_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in ("true", "yes", "y", "1", "full"):
        return True
    if text in ("false", "no", "n", "0", "partial", ""):
        return False
    raise ValueError(f"cannot parse boolean from {value!r}")


@dataclass
class TripLog:
    date: date
    vehicle_id: str
    driver: str
    start_odometer_km: float
    end_odometer_km: float
    purpose: str = ""

    def __post_init__(self) -> None:
        self.date = parse_date(self.date)
        self.start_odometer_km = _non_negative(
            "start_odometer_km", self.start_odometer_km)
        self.end_odometer_km = _non_negative("end_odometer_km", self.end_odometer_km)
        if self.end_odometer_km < self.start_odometer_km:
            raise ValueError("end_odometer_km must be >= start_odometer_km")

    @property
    def distance_km(self) -> float:
        return round(self.end_odometer_km - self.start_odometer_km, 2)

    def to_dict(self) -> dict:
        return {
            "date": self.date.isoformat(), "vehicle_id": self.vehicle_id,
            "driver": self.driver,
            "start_odometer_km": self.start_odometer_km,
            "end_odometer_km": self.end_odometer_km,
            "distance_km": self.distance_km, "purpose": self.purpose,
        }


@dataclass
class MaintenanceRecord:
    vehicle_id: str
    service: str
    date: date
    odometer_km: float
    cost_pkr: float = 0.0
    notes: str = field(default="")

    def __post_init__(self) -> None:
        self.vehicle_id = str(self.vehicle_id).strip()
        if not self.vehicle_id:
            raise ValueError("vehicle_id must not be empty")
        self.service = str(self.service).strip().lower().replace(" ", "_")
        if not self.service:
            raise ValueError("service must not be empty")
        self.date = parse_date(self.date)
        self.odometer_km = _non_negative("odometer_km", self.odometer_km)
        self.cost_pkr = _non_negative("cost_pkr", self.cost_pkr)

    def to_dict(self) -> dict:
        return {
            "vehicle_id": self.vehicle_id, "service": self.service,
            "date": self.date.isoformat(), "odometer_km": self.odometer_km,
            "cost_pkr": self.cost_pkr, "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "MaintenanceRecord":
        return cls(
            vehicle_id=data["vehicle_id"], service=data["service"],
            date=parse_date(data["date"]),
            odometer_km=float(data["odometer_km"]),
            cost_pkr=float(data.get("cost_pkr") or 0.0),
            notes=data.get("notes") or "",
        )
