"""Cost analytics: cost per km, monthly spend, fair driver ranking."""

from __future__ import annotations

import statistics

from .anomalies import Anomaly
from .mileage import Segment, baseline_mileage, compute_segments, overall_mileage
from .models import FuelLog, Vehicle


def vehicle_summaries(vehicles: list[Vehicle], logs: list[FuelLog],
                      segments: list[Segment] | None = None) -> list[dict]:
    segments = segments if segments is not None else compute_segments(logs)
    summaries = []
    for vehicle in vehicles:
        v_logs = sorted([l for l in logs if l.vehicle_id == vehicle.id],
                        key=lambda l: l.date)
        v_segments = [s for s in segments if s.vehicle_id == vehicle.id]
        segment_distance = sum(s.distance_km for s in v_segments)
        segment_cost = sum(s.cost_pkr for s in v_segments)
        odometer_distance = (
            max(l.odometer_km for l in v_logs) - min(l.odometer_km for l in v_logs)
            if len(v_logs) >= 2 else 0.0)
        summaries.append({
            "vehicle_id": vehicle.id,
            "vehicle_type": vehicle.vehicle_type,
            "fuel_type": vehicle.fuel_type,
            "tank_capacity_l": vehicle.tank_capacity_l,
            "primary_driver": vehicle.primary_driver,
            "fills": len(v_logs),
            "total_litres": round(sum(l.litres for l in v_logs), 2),
            "total_spend_pkr": round(sum(l.cost_pkr for l in v_logs), 2),
            "odometer_distance_km": round(odometer_distance, 2),
            "segment_distance_km": round(segment_distance, 2),
            "segments": len(v_segments),
            "overall_km_per_l": _round_or_none(overall_mileage(v_segments)),
            "baseline_km_per_l": _round_or_none(baseline_mileage(v_segments)),
            "expected_km_per_l_min": vehicle.expected_km_per_l_min,
            "expected_km_per_l_max": vehicle.expected_km_per_l_max,
            # Segment cost/distance is the honest cost per km: both sides
            # cover exactly the same full-to-full distance.
            "cost_per_km_pkr": (round(segment_cost / segment_distance, 2)
                                if segment_distance else None),
            "avg_price_pkr": (round(
                sum(l.cost_pkr for l in v_logs) / sum(l.litres for l in v_logs), 2)
                if v_logs and sum(l.litres for l in v_logs) else None),
            "first_log_date": v_logs[0].date.isoformat() if v_logs else None,
            "last_log_date": v_logs[-1].date.isoformat() if v_logs else None,
            "current_odometer_km": (max(l.odometer_km for l in v_logs)
                                    if v_logs else vehicle.odometer_km),
            "drivers": sorted({l.driver for l in v_logs}),
        })
    return summaries


def _round_or_none(value: float | None, digits: int = 3) -> float | None:
    return round(value, digits) if value is not None else None


def monthly_spend(logs: list[FuelLog], by: str = "vehicle") -> list[dict]:
    """Fuel spend grouped by month and vehicle (or driver)."""
    if by not in ("vehicle", "driver"):
        raise ValueError("by must be 'vehicle' or 'driver'")
    grouped: dict[tuple, dict] = {}
    for log in logs:
        month = log.date.strftime("%Y-%m")
        key = (month, log.vehicle_id if by == "vehicle" else log.driver)
        row = grouped.setdefault(key, {
            "month": month, by: key[1], "fills": 0, "litres": 0.0,
            "spend_pkr": 0.0})
        row["fills"] += 1
        row["litres"] += log.litres
        row["spend_pkr"] += log.cost_pkr
    rows = sorted(grouped.values(), key=lambda r: (r["month"], r[by]))
    for row in rows:
        row["litres"] = round(row["litres"], 2)
        row["spend_pkr"] = round(row["spend_pkr"], 2)
    return rows


def driver_ranking(vehicles: list[Vehicle], logs: list[FuelLog],
                   segments: list[Segment] | None = None) -> list[dict]:
    """Rank drivers fairly: segment mileage vs *that vehicle's* baseline.

    A rickshaw driver at 22 km/l and a school-van driver at 8.5 km/l cannot
    be compared raw. The ratio to the vehicle's own median (1.00 = normal)
    is comparable, weighted by distance so one short segment can't swing it.
    """
    segments = segments if segments is not None else compute_segments(logs)
    baselines: dict[str, float] = {}
    for vehicle in vehicles:
        base = baseline_mileage(
            [s for s in segments if s.vehicle_id == vehicle.id])
        if base:
            baselines[vehicle.id] = base

    per_driver: dict[str, dict] = {}
    for segment in segments:
        base = baselines.get(segment.vehicle_id)
        if not base:
            continue
        row = per_driver.setdefault(segment.driver, {
            "driver": segment.driver, "segments": 0, "distance_km": 0.0,
            "litres": 0.0, "cost_pkr": 0.0, "_weighted_ratio": 0.0,
            "excess_litres": 0.0, "vehicles": set()})
        row["segments"] += 1
        row["distance_km"] += segment.distance_km
        row["litres"] += segment.litres
        row["cost_pkr"] += segment.cost_pkr
        row["_weighted_ratio"] += (segment.km_per_l / base) * segment.distance_km
        row["excess_litres"] += max(
            segment.litres - segment.distance_km / base, 0.0)
        row["vehicles"].add(segment.vehicle_id)

    ranking = []
    for row in per_driver.values():
        ratio = row["_weighted_ratio"] / row["distance_km"] if row["distance_km"] else 0
        ranking.append({
            "driver": row["driver"], "segments": row["segments"],
            "distance_km": round(row["distance_km"], 2),
            "litres": round(row["litres"], 2),
            "cost_pkr": round(row["cost_pkr"], 2),
            "mileage_vs_baseline_ratio": round(ratio, 4),
            "mileage_vs_baseline_pct": round((ratio - 1) * 100, 1),
            "estimated_excess_litres": round(row["excess_litres"], 2),
            "vehicles": sorted(row["vehicles"]),
        })
    ranking.sort(key=lambda r: -r["mileage_vs_baseline_ratio"])
    for index, row in enumerate(ranking, start=1):
        row["rank"] = index
    return ranking


def fleet_totals(vehicles: list[Vehicle], logs: list[FuelLog],
                 segments: list[Segment] | None = None) -> dict:
    segments = segments if segments is not None else compute_segments(logs)
    segment_distance = sum(s.distance_km for s in segments)
    segment_cost = sum(s.cost_pkr for s in segments)
    return {
        "vehicles": len(vehicles),
        "drivers": len({l.driver for l in logs}),
        "fuel_logs": len(logs),
        "segments": len(segments),
        "total_litres": round(sum(l.litres for l in logs), 2),
        "total_spend_pkr": round(sum(l.cost_pkr for l in logs), 2),
        "segment_distance_km": round(segment_distance, 2),
        "fleet_cost_per_km_pkr": (round(segment_cost / segment_distance, 2)
                                  if segment_distance else None),
        "median_price_pkr": (round(statistics.median(
            [l.price_per_litre_pkr for l in logs]), 2) if logs else None),
    }


def wastage_estimate(anomalies: list[Anomaly]) -> dict:
    """Excess fuel in low-mileage segments: theft, leak, idling or waste —
    the logbook alone cannot say which, so it is reported as one number."""
    low = [a for a in anomalies if a.kind == "low_mileage"]
    return {
        "flagged_segments": len(low),
        "estimated_excess_litres": round(
            sum(a.estimated_excess_litres for a in low), 2),
        "estimated_loss_pkr": round(sum(a.estimated_loss_pkr for a in low), 2),
        "note": ("Excess over each vehicle's own baseline. Causes can include "
                 "fuel theft, leaks, long idling, heavy load/AC or logbook "
                 "errors — investigate before concluding."),
    }
