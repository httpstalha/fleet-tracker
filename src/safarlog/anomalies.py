"""Anomaly detection over fuel logs.

Every flag carries a plain-language explanation and, where it makes sense,
an estimate of the excess litres / PKR involved. A flag is a prompt to
investigate — a leaking tank, heavy load, AC, city traffic, a faulty
odometer or a logbook mistake can all look like theft. It is never proof.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from datetime import date

from .mileage import Segment, compute_segments, robust_stats, robust_z
from .models import FuelLog, Vehicle

SEVERITY_RANK = {"high": 0, "medium": 1, "low": 2}


@dataclass
class AnomalyConfig:
    low_mileage_ratio: float = 0.85     # segment < 85% of vehicle baseline
    low_mileage_z: float = -2.5         # and robust z below this
    high_mileage_ratio: float = 1.35    # implausibly good mileage
    high_mileage_z: float = 3.0
    price_deviation_pct: float = 12.0   # vs fleet median price
    max_daily_km: float = 700.0         # implausible daily distance
    min_segments_for_baseline: int = 4


@dataclass
class Anomaly:
    kind: str
    severity: str               # high | medium | low
    vehicle_id: str
    date: date
    driver: str
    explanation: str
    estimated_excess_litres: float = 0.0
    estimated_loss_pkr: float = 0.0
    segment_km_per_l: float | None = None
    baseline_km_per_l: float | None = None

    def to_dict(self) -> dict:
        return {
            "kind": self.kind, "severity": self.severity,
            "vehicle_id": self.vehicle_id, "date": self.date.isoformat(),
            "driver": self.driver, "explanation": self.explanation,
            "estimated_excess_litres": round(self.estimated_excess_litres, 2),
            "estimated_loss_pkr": round(self.estimated_loss_pkr, 2),
            "segment_km_per_l": (round(self.segment_km_per_l, 3)
                                 if self.segment_km_per_l is not None else None),
            "baseline_km_per_l": (round(self.baseline_km_per_l, 3)
                                  if self.baseline_km_per_l is not None else None),
        }


def _vehicle_map(vehicles) -> dict[str, Vehicle]:
    if isinstance(vehicles, dict):
        return vehicles
    return {v.id: v for v in vehicles}


def detect_anomalies(vehicles, logs: list[FuelLog],
                     config: AnomalyConfig | None = None,
                     segments: list[Segment] | None = None) -> list[Anomaly]:
    config = config or AnomalyConfig()
    vehicle_map = _vehicle_map(vehicles)
    segments = segments if segments is not None else compute_segments(logs)
    anomalies: list[Anomaly] = []

    anomalies += _mileage_anomalies(vehicle_map, segments, config)
    anomalies += _fill_anomalies(vehicle_map, logs, config)
    anomalies += _odometer_anomalies(logs, config)
    anomalies += _duplicate_anomalies(logs)
    anomalies += _price_anomalies(logs, config)

    return sorted(anomalies, key=lambda a: (
        SEVERITY_RANK.get(a.severity, 3), a.date, a.vehicle_id, a.kind))


def _mileage_anomalies(vehicle_map, segments, config) -> list[Anomaly]:
    out: list[Anomaly] = []
    by_vehicle: dict[str, list[Segment]] = {}
    for segment in segments:
        by_vehicle.setdefault(segment.vehicle_id, []).append(segment)

    for vehicle_id, vehicle_segments in by_vehicle.items():
        vehicle = vehicle_map.get(vehicle_id)
        values = [s.km_per_l for s in vehicle_segments]
        enough = len(values) >= config.min_segments_for_baseline
        median, mad = robust_stats(values) if values else (0.0, 0.0)
        for segment in vehicle_segments:
            z = robust_z(segment.km_per_l, median, mad) if enough else 0.0
            if enough and segment.km_per_l < median * config.low_mileage_ratio \
                    and z < config.low_mileage_z:
                expected_litres = segment.distance_km / median
                excess = max(segment.litres - expected_litres, 0.0)
                drop_pct = (1 - segment.km_per_l / median) * 100
                out.append(Anomaly(
                    kind="low_mileage",
                    severity="high" if drop_pct >= 25 else "medium",
                    vehicle_id=vehicle_id, date=segment.end_date,
                    driver=segment.driver,
                    explanation=(
                        f"Mileage {segment.km_per_l:.2f} km/l is {drop_pct:.0f}% "
                        f"below this vehicle's normal {median:.2f} km/l over "
                        f"{segment.distance_km:.0f} km. About {excess:.1f} L "
                        "more was claimed than the distance explains — check "
                        "for fuel theft, a leak, heavy load/AC, or a logbook "
                        "or odometer error."),
                    estimated_excess_litres=excess,
                    estimated_loss_pkr=excess * segment.avg_price_pkr,
                    segment_km_per_l=segment.km_per_l,
                    baseline_km_per_l=median,
                ))
            elif enough and segment.km_per_l > median * config.high_mileage_ratio \
                    and z > config.high_mileage_z:
                out.append(Anomaly(
                    kind="high_mileage", severity="medium",
                    vehicle_id=vehicle_id, date=segment.end_date,
                    driver=segment.driver,
                    explanation=(
                        f"Mileage {segment.km_per_l:.2f} km/l is far above this "
                        f"vehicle's normal {median:.2f} km/l — a fill was "
                        "probably not recorded, or the odometer reading is "
                        "wrong. Unrecorded fills hide the real cost per km."),
                    segment_km_per_l=segment.km_per_l,
                    baseline_km_per_l=median,
                ))
            elif not enough and vehicle is not None \
                    and vehicle.expected_km_per_l_min is not None \
                    and segment.km_per_l < vehicle.expected_km_per_l_min * 0.9:
                expected_litres = segment.distance_km / vehicle.expected_km_per_l_min
                excess = max(segment.litres - expected_litres, 0.0)
                out.append(Anomaly(
                    kind="below_expected_range", severity="medium",
                    vehicle_id=vehicle_id, date=segment.end_date,
                    driver=segment.driver,
                    explanation=(
                        f"Mileage {segment.km_per_l:.2f} km/l is below the "
                        f"expected minimum {vehicle.expected_km_per_l_min:.2f} "
                        "km/l for this vehicle (too few segments yet for its "
                        "own baseline). Investigate before trusting the claim."),
                    estimated_excess_litres=excess,
                    estimated_loss_pkr=excess * segment.avg_price_pkr,
                    segment_km_per_l=segment.km_per_l,
                    baseline_km_per_l=vehicle.expected_km_per_l_min,
                ))
    return out


def _fill_anomalies(vehicle_map, logs, config) -> list[Anomaly]:
    out: list[Anomaly] = []
    for log in logs:
        vehicle = vehicle_map.get(log.vehicle_id)
        if vehicle is not None and log.litres > vehicle.tank_capacity_l:
            excess = log.litres - vehicle.tank_capacity_l
            out.append(Anomaly(
                kind="over_tank_capacity", severity="high",
                vehicle_id=log.vehicle_id, date=log.date, driver=log.driver,
                explanation=(
                    f"Claimed {log.litres:.1f} L but the tank holds only "
                    f"{vehicle.tank_capacity_l:.1f} L — at least "
                    f"{excess:.1f} L cannot have gone into this vehicle."),
                estimated_excess_litres=excess,
                estimated_loss_pkr=excess * log.price_per_litre_pkr,
            ))
    return out


def _odometer_anomalies(logs, config) -> list[Anomaly]:
    out: list[Anomaly] = []
    by_vehicle: dict[str, list[FuelLog]] = {}
    for log in logs:
        by_vehicle.setdefault(log.vehicle_id, []).append(log)
    for vehicle_id, vehicle_logs in by_vehicle.items():
        ordered = sorted(vehicle_logs, key=lambda l: (l.date, l.odometer_km))
        # Same-date rows sorted by odometer hide a backwards reading, so also
        # walk in pure date order as recorded.
        by_date = sorted(vehicle_logs, key=lambda l: l.date)
        seen_pairs = set()
        for previous, current in zip(by_date, by_date[1:]):
            delta = current.odometer_km - previous.odometer_km
            days = (current.date - previous.date).days
            key = (previous.date, previous.odometer_km,
                   current.date, current.odometer_km)
            if key in seen_pairs:
                continue
            seen_pairs.add(key)
            if delta < 0:
                out.append(Anomaly(
                    kind="odometer_backwards", severity="high",
                    vehicle_id=vehicle_id, date=current.date,
                    driver=current.driver,
                    explanation=(
                        f"Odometer went backwards: {previous.odometer_km:.0f} km "
                        f"on {previous.date} then {current.odometer_km:.0f} km "
                        f"on {current.date}. Typo, meter change, or tampering — "
                        "mileage for this period cannot be trusted."),
                ))
            elif days == 0 and delta > config.max_daily_km:
                out.append(Anomaly(
                    kind="implausible_daily_km", severity="medium",
                    vehicle_id=vehicle_id, date=current.date,
                    driver=current.driver,
                    explanation=(
                        f"{delta:.0f} km recorded on a single day "
                        f"({current.date}) — above the plausible "
                        f"{config.max_daily_km:.0f} km/day. Check the readings."),
                ))
            elif days > 0 and delta / days > config.max_daily_km:
                out.append(Anomaly(
                    kind="implausible_daily_km", severity="medium",
                    vehicle_id=vehicle_id, date=current.date,
                    driver=current.driver,
                    explanation=(
                        f"Average {delta / days:.0f} km/day between "
                        f"{previous.date} and {current.date} — above the "
                        f"plausible {config.max_daily_km:.0f} km/day. "
                        "Check the readings."),
                ))
        _ = ordered  # ordering helper kept for clarity
    return out


def _duplicate_anomalies(logs) -> list[Anomaly]:
    out: list[Anomaly] = []
    by_day: dict[tuple, list[FuelLog]] = {}
    for log in logs:
        by_day.setdefault((log.vehicle_id, log.date), []).append(log)
    for (vehicle_id, day), day_logs in by_day.items():
        if len(day_logs) < 2:
            continue
        exact = len({(l.odometer_km, l.litres) for l in day_logs}) < len(day_logs)
        if exact:
            dup = day_logs[-1]
            out.append(Anomaly(
                kind="duplicate_fill", severity="high",
                vehicle_id=vehicle_id, date=day, driver=dup.driver,
                explanation=(
                    f"Two identical fills recorded on {day} "
                    f"({dup.litres:.1f} L at {dup.odometer_km:.0f} km) — "
                    "the same fill may have been claimed twice."),
                estimated_excess_litres=dup.litres,
                estimated_loss_pkr=dup.cost_pkr,
            ))
        else:
            out.append(Anomaly(
                kind="multiple_fills_same_day", severity="low",
                vehicle_id=vehicle_id, date=day,
                driver=day_logs[-1].driver,
                explanation=(
                    f"{len(day_logs)} separate fills on {day} totalling "
                    f"{sum(l.litres for l in day_logs):.1f} L. Sometimes "
                    "legitimate (long route), but worth a glance."),
            ))
    return out


def _price_anomalies(logs, config) -> list[Anomaly]:
    if len(logs) < 5:
        return []
    median_price = statistics.median([l.price_per_litre_pkr for l in logs])
    out: list[Anomaly] = []
    for log in logs:
        deviation = (log.price_per_litre_pkr - median_price) / median_price * 100
        if deviation > config.price_deviation_pct:
            excess_pkr = (log.price_per_litre_pkr - median_price) * log.litres
            out.append(Anomaly(
                kind="price_outlier", severity="medium",
                vehicle_id=log.vehicle_id, date=log.date, driver=log.driver,
                explanation=(
                    f"Price PKR {log.price_per_litre_pkr:.2f}/L is "
                    f"{deviation:.0f}% above the fleet median "
                    f"PKR {median_price:.2f}/L. Inflated rate on the slip, "
                    "a pricier pump, or a typo?"),
                estimated_loss_pkr=excess_pkr,
            ))
    return out


def anomaly_summary(anomalies: list[Anomaly]) -> dict:
    by_kind: dict[str, int] = {}
    by_severity: dict[str, int] = {}
    for anomaly in anomalies:
        by_kind[anomaly.kind] = by_kind.get(anomaly.kind, 0) + 1
        by_severity[anomaly.severity] = by_severity.get(anomaly.severity, 0) + 1
    return {
        "total": len(anomalies), "by_kind": by_kind, "by_severity": by_severity,
        "estimated_excess_litres": round(
            sum(a.estimated_excess_litres for a in anomalies), 2),
        "estimated_loss_pkr": round(
            sum(a.estimated_loss_pkr for a in anomalies), 2),
    }
