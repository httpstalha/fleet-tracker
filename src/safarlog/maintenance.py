"""Maintenance planner: oil, tyres, brakes, battery, coolant and more.

Intervals and PKR cost ranges below are ILLUSTRATIVE, EDITABLE defaults for
typical Pakistani small-fleet vehicles — always check the owner's manual
and your mechanic's actual rates before budgeting.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from .models import FuelLog, MaintenanceRecord, Vehicle

DISCLAIMER = (
    "Service intervals and PKR cost ranges are illustrative, editable "
    "defaults, not manufacturer or market quotes. Confirm with the "
    "vehicle manual and your mechanic."
)

DAYS_PER_MONTH = 30.44


@dataclass(frozen=True)
class ServiceInterval:
    service: str
    km_interval: float | None
    months_interval: float | None
    cost_low_pkr: float
    cost_high_pkr: float
    note: str = ""


DEFAULT_INTERVALS: dict[str, ServiceInterval] = {
    "engine_oil": ServiceInterval(
        "engine_oil", 5000, 6, 6000, 12000,
        "Oil + filter; dusty routes and old engines may need it sooner."),
    "oil_filter": ServiceInterval("oil_filter", 5000, 6, 800, 2000),
    "air_filter": ServiceInterval("air_filter", 10000, 12, 1200, 3500),
    "tyres": ServiceInterval(
        "tyres", 40000, 36, 45000, 120000,
        "Full set; rotate every 10,000 km to even out wear."),
    "brake_pads": ServiceInterval(
        "brake_pads", 25000, 24, 6000, 18000,
        "City stop-go driving wears pads faster — inspect, don't just wait."),
    "battery": ServiceInterval(
        "battery", None, 24, 18000, 38000,
        "Heat kills batteries; test before summer."),
    "coolant": ServiceInterval("coolant", 40000, 24, 4000, 9000),
    "general_service": ServiceInterval(
        "general_service", 10000, 12, 8000, 20000,
        "Tuning, plugs, belts, suspension and leak inspection."),
}


def _latest_records(records: list[MaintenanceRecord],
                    vehicle_id: str) -> dict[str, MaintenanceRecord]:
    latest: dict[str, MaintenanceRecord] = {}
    for record in records:
        if record.vehicle_id != vehicle_id:
            continue
        current = latest.get(record.service)
        if current is None or (record.date, record.odometer_km) >= (
                current.date, current.odometer_km):
            latest[record.service] = record
    return latest


def maintenance_status(vehicle: Vehicle, records: list[MaintenanceRecord],
                       as_of: date, current_odometer_km: float | None = None,
                       avg_daily_km: float | None = None,
                       intervals: dict[str, ServiceInterval] | None = None,
                       due_soon_km: float = 500.0,
                       due_soon_months: float = 1.0) -> list[dict]:
    """Status of every tracked service for one vehicle.

    A service is overdue when *either* its km or its months interval is
    exceeded, whichever comes first. No record at all = ``unknown`` (the
    planner says so instead of guessing).
    """
    intervals = intervals or DEFAULT_INTERVALS
    current_odo = (current_odometer_km if current_odometer_km is not None
                   else vehicle.odometer_km)
    latest = _latest_records(records, vehicle.id)
    rows = []
    for service, interval in intervals.items():
        record = latest.get(service)
        if record is None:
            rows.append({
                "vehicle_id": vehicle.id, "service": service,
                "status": "unknown", "last_done_date": None,
                "last_done_odometer_km": None, "km_since": None,
                "months_since": None, "km_remaining": None,
                "months_remaining": None, "estimated_due_date": None,
                "cost_low_pkr": interval.cost_low_pkr,
                "cost_high_pkr": interval.cost_high_pkr,
                "note": "No record — add the last service date/odometer.",
            })
            continue
        km_since = current_odo - record.odometer_km
        months_since = (as_of - record.date).days / DAYS_PER_MONTH
        km_remaining = (interval.km_interval - km_since
                        if interval.km_interval is not None else None)
        months_remaining = (interval.months_interval - months_since
                            if interval.months_interval is not None else None)
        overdue = ((km_remaining is not None and km_remaining < 0)
                   or (months_remaining is not None and months_remaining < 0))
        due_soon = ((km_remaining is not None and km_remaining <= due_soon_km)
                    or (months_remaining is not None
                        and months_remaining <= due_soon_months))
        status = "overdue" if overdue else "due_soon" if due_soon else "ok"

        due_candidates: list[date] = []
        if months_remaining is not None:
            due_candidates.append(
                as_of + timedelta(days=round(months_remaining * DAYS_PER_MONTH)))
        if km_remaining is not None and avg_daily_km and avg_daily_km > 0:
            due_candidates.append(
                as_of + timedelta(days=round(km_remaining / avg_daily_km)))
        rows.append({
            "vehicle_id": vehicle.id, "service": service, "status": status,
            "last_done_date": record.date.isoformat(),
            "last_done_odometer_km": record.odometer_km,
            "km_since": round(km_since, 2),
            "months_since": round(months_since, 2),
            "km_remaining": (round(km_remaining, 2)
                             if km_remaining is not None else None),
            "months_remaining": (round(months_remaining, 2)
                                 if months_remaining is not None else None),
            "estimated_due_date": (min(due_candidates).isoformat()
                                   if due_candidates else None),
            "cost_low_pkr": interval.cost_low_pkr,
            "cost_high_pkr": interval.cost_high_pkr,
            "note": interval.note,
        })
    urgency = {"overdue": 0, "due_soon": 1, "unknown": 2, "ok": 3}
    return sorted(rows, key=lambda r: (
        urgency[r["status"]],
        r["km_remaining"] if r["km_remaining"] is not None else 1e9,
        r["service"]))


def avg_daily_km(logs: list[FuelLog], vehicle_id: str) -> float | None:
    vehicle_logs = sorted([l for l in logs if l.vehicle_id == vehicle_id],
                          key=lambda l: l.date)
    if len(vehicle_logs) < 2:
        return None
    days = (vehicle_logs[-1].date - vehicle_logs[0].date).days
    distance = (max(l.odometer_km for l in vehicle_logs)
                - min(l.odometer_km for l in vehicle_logs))
    if days <= 0 or distance <= 0:
        return None
    return distance / days


def maintenance_plan(vehicles: list[Vehicle], logs: list[FuelLog],
                     records: list[MaintenanceRecord], as_of: date,
                     horizon_days: int = 30) -> dict:
    """Next-``horizon_days`` plan: overdue + due within the horizon,
    most urgent first, with an illustrative PKR cost range."""
    items: list[dict] = []
    all_status: list[dict] = []
    horizon_end = as_of + timedelta(days=horizon_days)
    for vehicle in vehicles:
        vehicle_logs = [l for l in logs if l.vehicle_id == vehicle.id]
        current_odo = (max(l.odometer_km for l in vehicle_logs)
                       if vehicle_logs else vehicle.odometer_km)
        rows = maintenance_status(
            vehicle, records, as_of, current_odometer_km=current_odo,
            avg_daily_km=avg_daily_km(logs, vehicle.id))
        all_status += rows
        for row in rows:
            due = row["estimated_due_date"]
            if row["status"] == "overdue" or (
                    due is not None and date.fromisoformat(due) <= horizon_end
                    and row["status"] in ("due_soon", "ok")):
                items.append(row)
    urgency = {"overdue": 0, "due_soon": 1, "ok": 2, "unknown": 3}
    items.sort(key=lambda r: (
        urgency[r["status"]],
        r["estimated_due_date"] or "9999-12-31",
        r["km_remaining"] if r["km_remaining"] is not None else 1e9))
    return {
        "as_of": as_of.isoformat(), "horizon_days": horizon_days,
        "due_items": items,
        "overdue_count": sum(1 for r in all_status if r["status"] == "overdue"),
        "due_soon_count": sum(1 for r in all_status if r["status"] == "due_soon"),
        "unknown_count": sum(1 for r in all_status if r["status"] == "unknown"),
        "estimated_cost_low_pkr": sum(r["cost_low_pkr"] for r in items),
        "estimated_cost_high_pkr": sum(r["cost_high_pkr"] for r in items),
        "all_status": all_status,
        "disclaimer": DISCLAIMER,
    }
