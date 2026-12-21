"""Seeded synthetic fleet generator with planted anomalies.

Used for the demo, the sample CSVs and the offline evaluation. Planted
"theft" segments claim 22–50% more litres than the distance explains, so
their segment mileage drops well below the vehicle's own baseline — the
ground truth the evaluation scores detection against. All data is
synthetic; prices are illustrative.
"""

from __future__ import annotations

import random
from datetime import date, timedelta

from .maintenance import DEFAULT_INTERVALS
from .models import FuelLog, MaintenanceRecord, Vehicle

# id, type, fuel, tank L, true km/l, driver, daily km, start odometer
_SAMPLE_SPECS = [
    ("VAN-01", "delivery_van", "petrol", 45, 9.2, "Ahmed Raza", 95, 184_200),
    ("VAN-02", "school_van", "diesel", 50, 8.4, "Bilal Hussain", 70, 231_500),
    ("RIK-01", "rickshaw", "petrol", 12, 25.0, "Usman Tariq", 85, 96_300),
    ("CAR-01", "car", "petrol", 40, 14.5, "Hassan Ali", 110, 142_800),
    ("PIK-01", "pickup", "diesel", 55, 11.0, "Imran Shahid", 120, 205_400),
    ("VAN-03", "delivery_van", "petrol", 45, 9.8, "Ahmed Raza", 80, 167_900),
]

_BASE_PRICE = {"petrol": 272.0, "diesel": 285.0, "cng": 210.0, "lpg": 230.0}

_TYPE_PROFILES = [
    # type, fuel, tank, true km/l range, daily km range
    ("delivery_van", "petrol", 45, (8.5, 10.5), (70, 130)),
    ("school_van", "diesel", 50, (7.5, 9.5), (50, 90)),
    ("rickshaw", "petrol", 12, (22.0, 28.0), (60, 110)),
    ("car", "petrol", 40, (13.0, 16.5), (60, 140)),
    ("pickup", "diesel", 55, (10.0, 12.5), (80, 160)),
    ("motorcycle", "petrol", 12, (38.0, 48.0), (40, 90)),
]


def _generate_vehicle_logs(rng: random.Random, vehicle: Vehicle,
                           true_km_per_l: float, driver: str,
                           daily_km: float, start: date,
                           segment_count: int, theft_rate: float,
                           noise: float = 0.04):
    logs: list[FuelLog] = []
    planted: list[dict] = []
    price = _BASE_PRICE[vehicle.fuel_type]
    odometer = vehicle.odometer_km
    current = start
    logs.append(FuelLog(current, vehicle.id, driver, odometer,
                        round(vehicle.tank_capacity_l * 0.8, 2),
                        round(price, 2), full_tank=True, station="Sample Pump"))
    for _ in range(segment_count):
        distance = vehicle.tank_capacity_l * true_km_per_l * rng.uniform(0.5, 0.72)
        days = max(2, round(distance / daily_km))
        litres_needed = distance / true_km_per_l * rng.uniform(1 - noise, 1 + noise)
        is_theft = rng.random() < theft_rate
        claimed = litres_needed * rng.uniform(1.22, 1.5) if is_theft else litres_needed
        claimed = min(claimed, vehicle.tank_capacity_l * 0.98)
        price = max(price * rng.uniform(0.995, 1.005), 1.0)
        end_date = current + timedelta(days=days)
        end_odometer = odometer + distance
        if rng.random() < 0.3 and claimed > 6:
            # Split into a partial fill mid-segment + closing full fill.
            partial = claimed * rng.uniform(0.35, 0.55)
            mid_date = current + timedelta(days=max(1, days // 2))
            logs.append(FuelLog(
                mid_date, vehicle.id, driver,
                round(odometer + distance * 0.5, 1), round(partial, 2),
                round(price, 2), full_tank=False, station="Sample Pump"))
            logs.append(FuelLog(
                end_date, vehicle.id, driver, round(end_odometer, 1),
                round(claimed - partial, 2), round(price, 2),
                full_tank=True, station="Sample Pump"))
        else:
            logs.append(FuelLog(
                end_date, vehicle.id, driver, round(end_odometer, 1),
                round(claimed, 2), round(price, 2),
                full_tank=True, station="Sample Pump"))
        if is_theft:
            planted.append({
                "vehicle_id": vehicle.id, "end_date": end_date.isoformat(),
                "kind": "planted_low_mileage", "driver": driver,
                "true_km_per_l": true_km_per_l,
                "claimed_litres": round(claimed, 2),
                "honest_litres": round(litres_needed, 2),
            })
        current, odometer = end_date, end_odometer
    return logs, planted


def _maintenance_records(vehicles: list[Vehicle], logs: list[FuelLog],
                         as_of: date, rng: random.Random) -> list[MaintenanceRecord]:
    records = []
    services = ["engine_oil", "air_filter", "tyres", "brake_pads",
                "battery", "coolant", "general_service"]
    for vehicle in vehicles:
        vehicle_logs = [l for l in logs if l.vehicle_id == vehicle.id]
        current_odo = max(l.odometer_km for l in vehicle_logs)
        for service in services:
            # Spread last-done points around each service interval so the
            # demo plan has overdue, due-soon and ok items.
            interval = DEFAULT_INTERVALS[service]
            fraction = rng.uniform(0.15, 1.3)
            km_ago = (interval.km_interval or 20_000) * fraction
            days_ago = int((interval.months_interval or 12) * 30.44 * fraction)
            records.append(MaintenanceRecord(
                vehicle.id, service, as_of - timedelta(days=days_ago),
                round(max(current_odo - km_ago, 0), 1),
                cost_pkr=round(rng.uniform(3000, 30000), 0),
                notes="sample record"))
    return records


def generate_sample_fleet(seed: int = 42, segments_per_vehicle: int = 14,
                          start: date = date(2026, 9, 1)) -> dict:
    """The demo fleet: 6 vehicles, planted low-mileage segments, one
    inflated-price fill. Returns vehicles/logs/records/planted/as_of."""
    rng = random.Random(seed)
    vehicles, logs, planted = [], [], []
    for vid, vtype, fuel, tank, true_mileage, driver, daily, odo in _SAMPLE_SPECS:
        vehicle = Vehicle(
            id=vid, vehicle_type=vtype, fuel_type=fuel, tank_capacity_l=tank,
            expected_km_per_l_min=round(true_mileage * 0.85, 1),
            expected_km_per_l_max=round(true_mileage * 1.15, 1),
            odometer_km=odo, primary_driver=driver)
        vehicles.append(vehicle)
        v_logs, v_planted = _generate_vehicle_logs(
            rng, vehicle, true_mileage, driver, daily, start,
            segments_per_vehicle, theft_rate=0.16)
        logs += v_logs
        planted += v_planted
    # One inflated-price fill so the price-outlier check has something to show.
    if logs:
        target = logs[len(logs) // 3]
        target.price_per_litre_pkr = round(target.price_per_litre_pkr * 1.2, 2)
        planted.append({
            "vehicle_id": target.vehicle_id,
            "end_date": target.date.isoformat(), "kind": "planted_price_outlier",
            "driver": target.driver})
    as_of = max(l.date for l in logs)
    records = _maintenance_records(vehicles, logs, as_of, rng)
    return {"vehicles": vehicles, "logs": sorted(logs, key=lambda l: (l.date, l.vehicle_id)),
            "records": records, "planted": planted, "as_of": as_of}


def generate_synthetic_fleet(seed: int = 7, vehicle_count: int = 40,
                             segments_per_vehicle: int = 16,
                             theft_rate: float = 0.15,
                             start: date = date(2026, 6, 1)) -> dict:
    """Larger varied fleet for evaluation, with planted ground truth."""
    rng = random.Random(seed)
    vehicles, logs, planted = [], [], []
    true_mileage: dict[str, float] = {}
    drivers = [f"Driver {i:02d}" for i in range(1, 26)]
    for index in range(vehicle_count):
        vtype, fuel, tank, mileage_range, daily_range = _TYPE_PROFILES[
            index % len(_TYPE_PROFILES)]
        true_mileage_value = rng.uniform(*mileage_range)
        vehicle = Vehicle(
            id=f"V-{index + 1:03d}", vehicle_type=vtype, fuel_type=fuel,
            tank_capacity_l=tank,
            expected_km_per_l_min=round(true_mileage_value * 0.85, 1),
            expected_km_per_l_max=round(true_mileage_value * 1.15, 1),
            odometer_km=rng.uniform(40_000, 280_000),
            primary_driver=drivers[index % len(drivers)])
        vehicles.append(vehicle)
        true_mileage[vehicle.id] = true_mileage_value
        v_logs, v_planted = _generate_vehicle_logs(
            rng, vehicle, true_mileage_value, vehicle.primary_driver,
            rng.uniform(*daily_range), start, segments_per_vehicle, theft_rate)
        logs += v_logs
        planted += v_planted
    return {"vehicles": vehicles, "logs": logs, "records": [],
            "planted": planted, "true_mileage_km_per_l": true_mileage,
            "as_of": max(l.date for l in logs)}
