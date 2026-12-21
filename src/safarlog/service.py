"""One core service layer behind the API, Streamlit app and CLI."""

from __future__ import annotations

from datetime import date

from . import DISCLAIMER
from .analytics import (driver_ranking, fleet_totals, monthly_spend,
                        vehicle_summaries, wastage_estimate)
from .anomalies import AnomalyConfig, anomaly_summary, detect_anomalies
from .forecast import forecast_fleet
from .maintenance import DEFAULT_INTERVALS, maintenance_plan
from .mileage import compute_segments
from .models import FuelLog, MaintenanceRecord, Vehicle, parse_date
from .sample import generate_sample_fleet


def analyze_fleet(vehicles: list[Vehicle], logs: list[FuelLog],
                  records: list[MaintenanceRecord] | None = None,
                  as_of: date | None = None,
                  config: AnomalyConfig | None = None,
                  price_change_pct: float = 0.0) -> dict:
    records = records or []
    if not vehicles:
        raise ValueError("at least one vehicle is required")
    known = {v.id for v in vehicles}
    unknown = sorted({l.vehicle_id for l in logs} - known)
    if unknown:
        raise ValueError(f"fuel logs reference unknown vehicles: {', '.join(unknown)}")
    as_of = as_of or (max((l.date for l in logs), default=date.today()))
    segments = compute_segments(logs)
    anomalies = detect_anomalies(vehicles, logs, config=config, segments=segments)
    return {
        "as_of": as_of.isoformat(),
        "totals": fleet_totals(vehicles, logs, segments),
        "vehicles": vehicle_summaries(vehicles, logs, segments),
        "segments": [s.to_dict() for s in segments],
        "anomalies": [a.to_dict() for a in anomalies],
        "anomaly_summary": anomaly_summary(anomalies),
        "wastage_estimate": wastage_estimate(anomalies),
        "monthly_spend_by_vehicle": monthly_spend(logs, by="vehicle"),
        "monthly_spend_by_driver": monthly_spend(logs, by="driver"),
        "driver_ranking": driver_ranking(vehicles, logs, segments),
        "maintenance": maintenance_plan(vehicles, logs, records, as_of),
        "forecast": forecast_fleet(vehicles, logs, segments,
                                   price_change_pct=price_change_pct),
        "disclaimer": DISCLAIMER,
    }


def sample_report(seed: int = 42, price_change_pct: float = 0.0) -> dict:
    fleet = generate_sample_fleet(seed=seed)
    report = analyze_fleet(fleet["vehicles"], fleet["logs"], fleet["records"],
                           as_of=fleet["as_of"],
                           price_change_pct=price_change_pct)
    report["sample"] = True
    report["planted_anomalies"] = fleet["planted"]
    return report


def vehicle_summary(vehicles: list[Vehicle], logs: list[FuelLog],
                    records: list[MaintenanceRecord] | None,
                    vehicle_id: str, as_of: date | None = None) -> dict:
    report = analyze_fleet(vehicles, logs, records, as_of=as_of)
    for row in report["vehicles"]:
        if row["vehicle_id"] == vehicle_id:
            return {
                "vehicle": row,
                "segments": [s for s in report["segments"]
                             if s["vehicle_id"] == vehicle_id],
                "anomalies": [a for a in report["anomalies"]
                              if a["vehicle_id"] == vehicle_id],
                "maintenance": [m for m in report["maintenance"]["all_status"]
                                if m["vehicle_id"] == vehicle_id],
                "forecast": next(
                    (f for f in report["forecast"]["vehicles"]
                     if f["vehicle_id"] == vehicle_id), None),
                "disclaimer": DISCLAIMER,
            }
    raise ValueError(f"unknown vehicle_id: {vehicle_id}")


def maintenance_payload(vehicles, logs, records, as_of=None,
                        horizon_days: int = 30) -> dict:
    as_of = parse_date(as_of) if as_of else (
        max((l.date for l in logs), default=date.today()))
    return maintenance_plan(vehicles, logs, records or [], as_of,
                            horizon_days=horizon_days)


def forecast_payload(vehicles, logs, price_change_pct: float = 0.0) -> dict:
    return forecast_fleet(vehicles, logs, price_change_pct=price_change_pct)


def defaults_payload() -> dict:
    return {
        "maintenance_intervals": {
            name: {
                "service": interval.service,
                "km_interval": interval.km_interval,
                "months_interval": interval.months_interval,
                "cost_low_pkr": interval.cost_low_pkr,
                "cost_high_pkr": interval.cost_high_pkr,
                "note": interval.note,
            }
            for name, interval in DEFAULT_INTERVALS.items()
        },
        "disclaimer": DISCLAIMER,
    }
