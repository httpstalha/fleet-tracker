from datetime import date, timedelta

import pytest

from safarlog.models import FuelLog, Vehicle
from safarlog.sample import generate_sample_fleet


@pytest.fixture
def van():
    return Vehicle(id="VAN-01", vehicle_type="delivery_van", fuel_type="petrol",
                   tank_capacity_l=45, expected_km_per_l_min=8.0,
                   expected_km_per_l_max=11.0, odometer_km=100_000,
                   primary_driver="Ahmed")


def make_logs(vehicle_id="VAN-01", driver="Ahmed", start_odo=100_000,
              segment_km=300.0, litres=30.0, count=6, price=270.0,
              start=date(2026, 1, 1), gap_days=4, litres_list=None):
    """Initial full fill + ``count`` full-to-full segments."""
    logs = [FuelLog(start, vehicle_id, driver, start_odo, 36.0, price, True)]
    odo, current = start_odo, start
    for i in range(count):
        odo += segment_km
        current += timedelta(days=gap_days)
        fill = litres_list[i] if litres_list else litres
        logs.append(FuelLog(current, vehicle_id, driver, odo, fill, price, True))
    return logs


@pytest.fixture
def sample_fleet():
    return generate_sample_fleet()
