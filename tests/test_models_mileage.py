from datetime import date

import pytest

from safarlog.mileage import (baseline_mileage, compute_segments,
                              overall_mileage, robust_stats, robust_z,
                              segments_for)
from safarlog.models import (FuelLog, MaintenanceRecord, TripLog, Vehicle,
                             parse_date)
from tests.conftest import make_logs


# --- models ---------------------------------------------------------------

def test_vehicle_defaults_and_midpoint(van):
    assert van.expected_km_per_l_mid == 9.5
    assert van.tank_capacity_l == 45


@pytest.mark.parametrize("kwargs", [
    {"id": ""}, {"id": "X", "tank_capacity_l": 0},
    {"id": "X", "fuel_type": "hydrogen"},
    {"id": "X", "vehicle_type": "spaceship"},
    {"id": "X", "expected_km_per_l_min": 12, "expected_km_per_l_max": 10},
    {"id": "X", "odometer_km": -5},
])
def test_vehicle_validation(kwargs):
    with pytest.raises(ValueError):
        Vehicle(**kwargs)


def test_vehicle_type_normalised():
    assert Vehicle(id="V", vehicle_type="School Van").vehicle_type == "school_van"


def test_vehicle_round_trip(van):
    assert Vehicle.from_dict(van.to_dict()) == van


@pytest.mark.parametrize("kwargs", [
    {"litres": 0}, {"litres": -1}, {"price_per_litre_pkr": 0},
    {"odometer_km": -1}, {"driver": " "}, {"vehicle_id": ""},
])
def test_fuel_log_validation(kwargs):
    base = dict(date="2026-01-01", vehicle_id="VAN-01", driver="Ahmed",
                odometer_km=1000, litres=20, price_per_litre_pkr=270)
    base.update(kwargs)
    with pytest.raises(ValueError):
        FuelLog(**base)


def test_fuel_log_cost_and_bool_parsing():
    log = FuelLog("2026-01-01", "VAN-01", "Ahmed", 1000, 20, 270.5, "yes")
    assert log.cost_pkr == 5410.0
    assert log.full_tank is True
    assert FuelLog.from_dict({**log.to_dict(), "full_tank": "partial"}).full_tank is False


def test_parse_date_variants():
    assert parse_date("2026-02-03") == date(2026, 2, 3)
    assert parse_date(date(2026, 2, 3)) == date(2026, 2, 3)
    with pytest.raises(ValueError):
        parse_date(12345)


def test_trip_log_distance_and_validation():
    trip = TripLog("2026-01-01", "VAN-01", "Ahmed", 1000, 1125.5, "delivery")
    assert trip.distance_km == 125.5
    with pytest.raises(ValueError):
        TripLog("2026-01-01", "VAN-01", "Ahmed", 1125, 1000)


def test_maintenance_record_normalises_service():
    record = MaintenanceRecord("VAN-01", "Engine Oil", "2026-01-01", 1000, 8000)
    assert record.service == "engine_oil"
    assert MaintenanceRecord.from_dict(record.to_dict()) == record


# --- mileage --------------------------------------------------------------

def test_full_to_full_segments_basic():
    segments = compute_segments(make_logs(count=4))
    assert len(segments) == 4
    assert all(s.km_per_l == pytest.approx(10.0) for s in segments)
    assert all(s.distance_km == 300 for s in segments)


def test_initial_fill_not_counted_as_consumption():
    segments = compute_segments(make_logs(count=1, litres=25))
    assert segments[0].litres == 25  # not 36 + 25


def test_partial_fills_added_into_segment():
    logs = [
        FuelLog("2026-01-01", "VAN-01", "Ahmed", 100_000, 36, 270, True),
        FuelLog("2026-01-03", "VAN-01", "Ahmed", 100_150, 10, 270, False),
        FuelLog("2026-01-05", "VAN-01", "Ahmed", 100_300, 20, 270, True),
    ]
    segments = compute_segments(logs)
    assert len(segments) == 1
    assert segments[0].litres == 30
    assert segments[0].km_per_l == pytest.approx(10.0)
    assert segments[0].fill_count == 2


def test_logs_before_first_full_ignored():
    logs = [FuelLog("2026-01-01", "VAN-01", "Ahmed", 99_900, 10, 270, False)]
    logs += make_logs(count=2)
    assert len(compute_segments(logs)) == 2


def test_trailing_partial_not_a_segment():
    logs = make_logs(count=2)
    logs.append(FuelLog("2026-02-01", "VAN-01", "Ahmed", 100_700, 10, 270, False))
    assert len(compute_segments(logs)) == 2


def test_no_full_tank_no_segments():
    logs = [FuelLog("2026-01-01", "VAN-01", "Ahmed", 1000, 10, 270, False),
            FuelLog("2026-01-05", "VAN-01", "Ahmed", 1300, 10, 270, False)]
    assert compute_segments(logs) == []
    assert overall_mileage([]) is None
    assert baseline_mileage([]) is None


def test_multiple_vehicles_grouped():
    logs = make_logs(count=2) + make_logs(
        vehicle_id="RIK-01", driver="Usman", segment_km=250, litres=10, count=3)
    segments = compute_segments(logs)
    assert len(segments_for(segments, "VAN-01")) == 2
    rik = segments_for(segments, "RIK-01")
    assert len(rik) == 3
    assert rik[0].km_per_l == pytest.approx(25.0)


def test_overall_mileage_is_distance_weighted():
    logs = make_logs(count=2, litres_list=[30, 60])  # 10 and 5 km/l
    segments = compute_segments(logs)
    assert overall_mileage(segments) == pytest.approx(600 / 90)


def test_baseline_is_median_ignoring_theft_segment():
    logs = make_logs(count=5, litres_list=[30, 30, 45, 30, 30])
    assert baseline_mileage(compute_segments(logs)) == pytest.approx(10.0)


def test_segment_cost_per_km_and_dict():
    segment = compute_segments(make_logs(count=1))[0]
    assert segment.cost_per_km_pkr == pytest.approx(27.0)
    row = segment.to_dict()
    assert row["km_per_l"] == 10.0 and row["driver"] == "Ahmed"


def test_robust_stats_and_z():
    median, mad = robust_stats([10, 10.2, 9.8, 10.1, 6.0])
    assert median == pytest.approx(10.0)
    assert robust_z(6.0, median, mad) < -3.5
    assert robust_z(10.0, median, mad) == 0.0


def test_robust_z_zero_mad():
    assert robust_z(10, 10, 0) == 0
    assert robust_z(5, 10, 0) == -999
    with pytest.raises(ValueError):
        robust_stats([])


def test_backwards_odometer_segment_skipped():
    logs = make_logs(count=2)
    logs.append(FuelLog("2026-02-01", "VAN-01", "Ahmed", 99_000, 30, 270, True))
    assert len(compute_segments(logs)) == 2
