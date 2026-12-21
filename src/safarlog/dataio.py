"""CSV import/export for vehicles, fuel logs and maintenance records."""

from __future__ import annotations

import csv
import io
from pathlib import Path

from .models import FuelLog, MaintenanceRecord, Vehicle

VEHICLE_FIELDS = ["id", "vehicle_type", "fuel_type", "tank_capacity_l",
                  "expected_km_per_l_min", "expected_km_per_l_max",
                  "odometer_km", "primary_driver"]
FUEL_LOG_FIELDS = ["date", "vehicle_id", "driver", "odometer_km", "litres",
                   "price_per_litre_pkr", "full_tank", "station"]
MAINTENANCE_FIELDS = ["vehicle_id", "service", "date", "odometer_km",
                      "cost_pkr", "notes"]


def _rows_from_text(text: str, required: list[str], label: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise ValueError(f"{label} CSV is empty")
    missing = [f for f in required if f not in reader.fieldnames]
    if missing:
        raise ValueError(f"{label} CSV is missing columns: {', '.join(missing)}")
    return [row for row in reader if any((v or "").strip() for v in row.values())]


def _parse(rows: list[dict], factory, label: str) -> list:
    parsed = []
    for index, row in enumerate(rows, start=2):  # line 1 is the header
        try:
            parsed.append(factory(row))
        except (ValueError, KeyError, TypeError) as exc:
            raise ValueError(f"{label} CSV line {index}: {exc}") from exc
    return parsed


def vehicles_from_text(text: str) -> list[Vehicle]:
    return _parse(_rows_from_text(text, ["id"], "vehicles"),
                  Vehicle.from_dict, "vehicles")


def fuel_logs_from_text(text: str) -> list[FuelLog]:
    required = ["date", "vehicle_id", "driver", "odometer_km", "litres",
                "price_per_litre_pkr"]
    return _parse(_rows_from_text(text, required, "fuel logs"),
                  FuelLog.from_dict, "fuel logs")


def maintenance_from_text(text: str) -> list[MaintenanceRecord]:
    required = ["vehicle_id", "service", "date", "odometer_km"]
    return _parse(_rows_from_text(text, required, "maintenance"),
                  MaintenanceRecord.from_dict, "maintenance")


def read_vehicles_csv(path) -> list[Vehicle]:
    return vehicles_from_text(Path(path).read_text(encoding="utf-8"))


def read_fuel_logs_csv(path) -> list[FuelLog]:
    return fuel_logs_from_text(Path(path).read_text(encoding="utf-8"))


def read_maintenance_csv(path) -> list[MaintenanceRecord]:
    return maintenance_from_text(Path(path).read_text(encoding="utf-8"))


def load_fleet(vehicles_path, fuel_logs_path, maintenance_path=None) -> dict:
    vehicles = read_vehicles_csv(vehicles_path)
    logs = read_fuel_logs_csv(fuel_logs_path)
    records = read_maintenance_csv(maintenance_path) if maintenance_path else []
    known = {v.id for v in vehicles}
    unknown = sorted({l.vehicle_id for l in logs} - known)
    if unknown:
        raise ValueError(
            f"fuel logs reference unknown vehicles: {', '.join(unknown)}")
    return {"vehicles": vehicles, "logs": logs, "records": records}


def _to_csv(rows: list[dict], fields: list[str]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({f: ("" if row.get(f) is None else row.get(f))
                         for f in fields})
    return buffer.getvalue()


def vehicles_to_csv(vehicles: list[Vehicle]) -> str:
    return _to_csv([v.to_dict() for v in vehicles], VEHICLE_FIELDS)


def fuel_logs_to_csv(logs: list[FuelLog]) -> str:
    return _to_csv([l.to_dict() for l in logs], FUEL_LOG_FIELDS)


def maintenance_to_csv(records: list[MaintenanceRecord]) -> str:
    return _to_csv([r.to_dict() for r in records], MAINTENANCE_FIELDS)
