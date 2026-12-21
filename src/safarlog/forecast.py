"""Next-month fuel budget forecast per vehicle, with price scenarios."""

from __future__ import annotations

import statistics

from .mileage import Segment, baseline_mileage, compute_segments, overall_mileage
from .maintenance import avg_daily_km
from .models import FuelLog, Vehicle

DEFAULT_SCENARIOS_PCT = (-10.0, 0.0, 10.0, 20.0)


def monthly_km_from_logs(logs: list[FuelLog], vehicle_id: str) -> dict[str, float]:
    """Kilometres driven per calendar month, from odometer differences.

    Each leg between consecutive fills is attributed to the later fill's
    month. Backwards readings are ignored (the anomaly detector flags them).
    """
    vehicle_logs = sorted([l for l in logs if l.vehicle_id == vehicle_id],
                          key=lambda l: (l.date, l.odometer_km))
    monthly: dict[str, float] = {}
    for previous, current in zip(vehicle_logs, vehicle_logs[1:]):
        delta = current.odometer_km - previous.odometer_km
        if delta <= 0:
            continue
        month = current.date.strftime("%Y-%m")
        monthly[month] = monthly.get(month, 0.0) + delta
    return {month: round(monthly[month], 2) for month in sorted(monthly)}


def _linear_trend_next(values: list[float]) -> float:
    """Least-squares trend extrapolated one step, slope capped at ±25% of
    the mean per month so one odd month cannot explode the forecast."""
    n = len(values)
    if n < 2:
        return values[0] if values else 0.0
    mean_x = (n - 1) / 2
    mean_y = statistics.fmean(values)
    denom = sum((x - mean_x) ** 2 for x in range(n))
    slope = (sum((x - mean_x) * (y - mean_y) for x, y in enumerate(values))
             / denom) if denom else 0.0
    cap = 0.25 * mean_y if mean_y else 0.0
    slope = max(-cap, min(cap, slope))
    return mean_y + slope * (n - mean_x)


def forecast_vehicle(vehicle: Vehicle, logs: list[FuelLog],
                     segments: list[Segment] | None = None,
                     price_per_litre_pkr: float | None = None,
                     price_change_pct: float = 0.0,
                     scenarios_pct=DEFAULT_SCENARIOS_PCT) -> dict:
    """Forecast next month's km, litres and PKR budget for one vehicle.

    Kilometres: blend of the recent monthly mean and a capped linear trend
    (falls back to average daily km x 30). Mileage: the vehicle's own
    median baseline (falls back to overall, then the expected range).
    Price: latest/median pump price, shifted by ``price_change_pct``.
    """
    segments = segments if segments is not None else compute_segments(logs)
    vehicle_segments = [s for s in segments if s.vehicle_id == vehicle.id]
    vehicle_logs = [l for l in logs if l.vehicle_id == vehicle.id]

    monthly = monthly_km_from_logs(logs, vehicle.id)
    recent = list(monthly.values())[-6:]
    if recent:
        trend_next = _linear_trend_next(recent)
        predicted_km = max(0.6 * statistics.fmean(recent) + 0.4 * trend_next, 0.0)
        method = "monthly_km_blend"
    else:
        daily = avg_daily_km(logs, vehicle.id)
        predicted_km = (daily or 0.0) * 30
        method = "avg_daily_km_x30" if daily else "no_history"

    km_per_l = (baseline_mileage(vehicle_segments)
                or overall_mileage(vehicle_segments)
                or vehicle.expected_km_per_l_mid)
    predicted_litres = predicted_km / km_per_l if km_per_l else None

    if price_per_litre_pkr is None:
        price_per_litre_pkr = (statistics.median(
            [l.price_per_litre_pkr for l in vehicle_logs])
            if vehicle_logs else 0.0)
    if price_per_litre_pkr < 0:
        raise ValueError("price_per_litre_pkr must not be negative")

    def budget(change_pct: float) -> float | None:
        if predicted_litres is None:
            return None
        return round(predicted_litres * price_per_litre_pkr
                     * (1 + change_pct / 100), 2)

    return {
        "vehicle_id": vehicle.id,
        "method": method,
        "monthly_km_history": monthly,
        "predicted_km": round(predicted_km, 2),
        "km_per_l_used": round(km_per_l, 3) if km_per_l else None,
        "predicted_litres": (round(predicted_litres, 2)
                             if predicted_litres is not None else None),
        "price_per_litre_pkr": round(price_per_litre_pkr, 2),
        "price_change_pct": price_change_pct,
        "budget_pkr": budget(price_change_pct),
        "scenarios": [
            {"price_change_pct": pct, "budget_pkr": budget(pct)}
            for pct in scenarios_pct
        ],
    }


def forecast_fleet(vehicles: list[Vehicle], logs: list[FuelLog],
                   segments: list[Segment] | None = None,
                   price_change_pct: float = 0.0) -> dict:
    segments = segments if segments is not None else compute_segments(logs)
    rows = [forecast_vehicle(vehicle, logs, segments,
                             price_change_pct=price_change_pct)
            for vehicle in vehicles]
    budgets = [r["budget_pkr"] for r in rows if r["budget_pkr"] is not None]
    return {
        "price_change_pct": price_change_pct,
        "vehicles": rows,
        "total_predicted_km": round(sum(r["predicted_km"] for r in rows), 2),
        "total_predicted_litres": round(
            sum(r["predicted_litres"] or 0 for r in rows), 2),
        "total_budget_pkr": round(sum(budgets), 2) if budgets else None,
    }
