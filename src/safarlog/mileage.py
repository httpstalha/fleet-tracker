"""Mileage the correct way: full-tank to full-tank segments only.

A single fill tells you nothing — you don't know how much was left in the
tank. The only honest measurement is: fill the tank full, drive, fill full
again. The litres needed to get back to full are exactly the litres burned
over that distance. Partial fills in between are simply added into the
segment that ends at the next full fill.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from datetime import date

from .models import FuelLog


@dataclass
class Segment:
    vehicle_id: str
    start_date: date
    end_date: date
    start_odometer_km: float
    end_odometer_km: float
    distance_km: float
    litres: float
    cost_pkr: float
    km_per_l: float
    driver: str                 # driver of the closing (full) fill
    drivers: tuple = ()         # every driver who filled during the segment
    fill_count: int = 1         # fills counted into this segment (excl. start)

    @property
    def cost_per_km_pkr(self) -> float:
        return round(self.cost_pkr / self.distance_km, 2) if self.distance_km else 0.0

    @property
    def avg_price_pkr(self) -> float:
        return self.cost_pkr / self.litres if self.litres else 0.0

    @property
    def days(self) -> int:
        return max((self.end_date - self.start_date).days, 0)

    def to_dict(self) -> dict:
        return {
            "vehicle_id": self.vehicle_id,
            "start_date": self.start_date.isoformat(),
            "end_date": self.end_date.isoformat(),
            "start_odometer_km": self.start_odometer_km,
            "end_odometer_km": self.end_odometer_km,
            "distance_km": round(self.distance_km, 2),
            "litres": round(self.litres, 3),
            "cost_pkr": round(self.cost_pkr, 2),
            "km_per_l": round(self.km_per_l, 3),
            "cost_per_km_pkr": self.cost_per_km_pkr,
            "driver": self.driver, "drivers": list(self.drivers),
            "fill_count": self.fill_count, "days": self.days,
        }


def compute_segments(logs: list[FuelLog]) -> list[Segment]:
    """Full-to-full segments for every vehicle in ``logs``.

    Logs before the first full fill, and fills after the last full fill,
    belong to no measurable segment and are ignored here (they still count
    in spend totals). Segments with non-positive distance are skipped —
    the anomaly detector reports the underlying odometer problem.
    """
    by_vehicle: dict[str, list[FuelLog]] = {}
    for log in logs:
        by_vehicle.setdefault(log.vehicle_id, []).append(log)

    segments: list[Segment] = []
    for vehicle_id, vehicle_logs in by_vehicle.items():
        ordered = sorted(vehicle_logs, key=lambda l: (l.date, l.odometer_km))
        start: FuelLog | None = None
        pending: list[FuelLog] = []
        for log in ordered:
            if start is None:
                if log.full_tank:
                    start = log
                continue
            pending.append(log)
            if log.full_tank:
                distance = log.odometer_km - start.odometer_km
                litres = sum(p.litres for p in pending)
                if distance > 0 and litres > 0:
                    segments.append(Segment(
                        vehicle_id=vehicle_id,
                        start_date=start.date, end_date=log.date,
                        start_odometer_km=start.odometer_km,
                        end_odometer_km=log.odometer_km,
                        distance_km=distance, litres=litres,
                        cost_pkr=sum(p.cost_pkr for p in pending),
                        km_per_l=distance / litres,
                        driver=log.driver,
                        drivers=tuple(sorted({p.driver for p in pending})),
                        fill_count=len(pending),
                    ))
                start, pending = log, []
    return sorted(segments, key=lambda s: (s.vehicle_id, s.end_date))


def segments_for(segments: list[Segment], vehicle_id: str) -> list[Segment]:
    return [s for s in segments if s.vehicle_id == vehicle_id]


def overall_mileage(segments: list[Segment]) -> float | None:
    """Distance-weighted km/l over all segments (None if no segments)."""
    distance = sum(s.distance_km for s in segments)
    litres = sum(s.litres for s in segments)
    if distance <= 0 or litres <= 0:
        return None
    return distance / litres


def robust_stats(values: list[float]) -> tuple[float, float]:
    """(median, MAD) — median absolute deviation, robust to outliers."""
    if not values:
        raise ValueError("robust_stats needs at least one value")
    median = statistics.median(values)
    mad = statistics.median([abs(v - median) for v in values])
    return median, mad


def robust_z(value: float, median: float, mad: float) -> float:
    """Modified z-score (Iglewicz–Hoaglin); |z| > 3.5 is a classic outlier."""
    if mad == 0:
        if value == median:
            return 0.0
        return 999.0 if value > median else -999.0
    return 0.6745 * (value - median) / mad


def baseline_mileage(segments: list[Segment]) -> float | None:
    """Median segment km/l — the vehicle's own normal, theft segments and
    all, because the median ignores a minority of bad segments."""
    if not segments:
        return None
    return statistics.median([s.km_per_l for s in segments])
