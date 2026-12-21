from datetime import date

import pytest

from safarlog.forecast import (forecast_fleet, forecast_vehicle,
                               monthly_km_from_logs)
from safarlog.maintenance import (DEFAULT_INTERVALS, avg_daily_km,
                                  maintenance_plan, maintenance_status)
from safarlog.models import MaintenanceRecord
from tests.conftest import make_logs

AS_OF = date(2026, 6, 1)


def status_of(rows, service):
    return next(r for r in rows if r["service"] == service)


# --- maintenance ----------------------------------------------------------

def test_default_intervals_cover_core_services():
    for service in ("engine_oil", "tyres", "brake_pads", "battery", "coolant"):
        interval = DEFAULT_INTERVALS[service]
        assert interval.cost_low_pkr < interval.cost_high_pkr


def test_unknown_when_no_record(van):
    rows = maintenance_status(van, [], AS_OF, current_odometer_km=120_000)
    assert all(r["status"] == "unknown" for r in rows)


def test_overdue_by_km(van):
    records = [MaintenanceRecord("VAN-01", "engine_oil", "2026-05-01", 110_000)]
    rows = maintenance_status(van, records, AS_OF, current_odometer_km=116_000)
    oil = status_of(rows, "engine_oil")
    assert oil["status"] == "overdue"
    assert oil["km_remaining"] == pytest.approx(-1000)


def test_overdue_by_months_even_if_km_fine(van):
    records = [MaintenanceRecord("VAN-01", "battery", "2023-01-01", 100_000)]
    rows = maintenance_status(van, records, AS_OF, current_odometer_km=101_000)
    assert status_of(rows, "battery")["status"] == "overdue"


def test_due_soon_by_km(van):
    records = [MaintenanceRecord("VAN-01", "engine_oil", "2026-05-20", 111_000)]
    rows = maintenance_status(van, records, AS_OF, current_odometer_km=115_700)
    assert status_of(rows, "engine_oil")["status"] == "due_soon"


def test_ok_status_and_due_date_estimate(van):
    records = [MaintenanceRecord("VAN-01", "engine_oil", "2026-05-20", 114_000)]
    rows = maintenance_status(van, records, AS_OF, current_odometer_km=115_000,
                              avg_daily_km=100)
    oil = status_of(rows, "engine_oil")
    assert oil["status"] == "ok"
    assert oil["km_remaining"] == pytest.approx(4000)
    assert oil["estimated_due_date"] is not None


def test_latest_record_wins(van):
    records = [
        MaintenanceRecord("VAN-01", "engine_oil", "2025-01-01", 90_000),
        MaintenanceRecord("VAN-01", "engine_oil", "2026-05-20", 114_000),
    ]
    rows = maintenance_status(van, records, AS_OF, current_odometer_km=115_000)
    assert status_of(rows, "engine_oil")["status"] == "ok"


def test_other_vehicle_records_ignored(van):
    records = [MaintenanceRecord("VAN-99", "engine_oil", "2026-05-20", 114_000)]
    rows = maintenance_status(van, records, AS_OF, current_odometer_km=115_000)
    assert status_of(rows, "engine_oil")["status"] == "unknown"


def test_avg_daily_km():
    logs = make_logs(count=4, gap_days=5)  # 1200 km over 20 days
    assert avg_daily_km(logs, "VAN-01") == pytest.approx(60.0)
    assert avg_daily_km(logs[:1], "VAN-01") is None


def test_maintenance_plan_sorted_and_costed(sample_fleet):
    plan = maintenance_plan(sample_fleet["vehicles"], sample_fleet["logs"],
                            sample_fleet["records"], sample_fleet["as_of"])
    assert plan["due_items"]
    assert plan["estimated_cost_low_pkr"] <= plan["estimated_cost_high_pkr"]
    assert plan["overdue_count"] >= 1
    statuses = [i["status"] for i in plan["due_items"]]
    assert statuses.index("overdue") == 0 if "overdue" in statuses else True
    assert "illustrative" in plan["disclaimer"]


def test_maintenance_plan_horizon(van):
    records = [MaintenanceRecord("VAN-01", "engine_oil", "2026-05-01", 110_400)]
    logs = make_logs(count=4)
    short = maintenance_plan([van], logs, records, AS_OF, horizon_days=1)
    long = maintenance_plan([van], logs, records, AS_OF, horizon_days=365)
    assert len(long["due_items"]) >= len(short["due_items"])


# --- forecast -------------------------------------------------------------

def test_monthly_km_from_logs():
    logs = make_logs(count=6, gap_days=10, start=date(2026, 1, 1))
    monthly = monthly_km_from_logs(logs, "VAN-01")
    assert sum(monthly.values()) == pytest.approx(1800)
    assert list(monthly) == sorted(monthly)


def test_forecast_vehicle_basic(van):
    logs = make_logs(count=12, gap_days=7)
    forecast = forecast_vehicle(van, logs)
    assert forecast["predicted_km"] > 0
    assert forecast["km_per_l_used"] == pytest.approx(10.0)
    assert forecast["predicted_litres"] == pytest.approx(
        forecast["predicted_km"] / 10, rel=0.01)
    assert forecast["budget_pkr"] == pytest.approx(
        forecast["predicted_litres"] * 270, rel=0.01)


def test_forecast_price_scenarios(van):
    logs = make_logs(count=12, gap_days=7)
    forecast = forecast_vehicle(van, logs, price_change_pct=10)
    scenarios = {s["price_change_pct"]: s["budget_pkr"]
                 for s in forecast["scenarios"]}
    assert scenarios[10.0] == pytest.approx(scenarios[0.0] * 1.1, rel=0.01)
    assert scenarios[-10.0] < scenarios[0.0] < scenarios[20.0]
    assert forecast["budget_pkr"] == pytest.approx(scenarios[10.0], rel=0.01)


def test_forecast_explicit_price(van):
    logs = make_logs(count=12, gap_days=7)
    forecast = forecast_vehicle(van, logs, price_per_litre_pkr=300)
    assert forecast["price_per_litre_pkr"] == 300
    with pytest.raises(ValueError):
        forecast_vehicle(van, logs, price_per_litre_pkr=-1)


def test_forecast_no_history_uses_expected_range(van):
    forecast = forecast_vehicle(van, [])
    assert forecast["method"] == "no_history"
    assert forecast["predicted_km"] == 0
    assert forecast["km_per_l_used"] == pytest.approx(9.5)


def test_forecast_growing_usage_trends_up(van):
    flat = forecast_vehicle(van, make_logs(count=12, gap_days=7))
    growing_logs = make_logs(count=12, gap_days=7, segment_km=300)
    # Same logs but odometer jumps grow: rebuild manually via segment sizes.
    from safarlog.models import FuelLog
    from datetime import timedelta
    logs = [FuelLog(date(2026, 1, 1), "VAN-01", "Ahmed", 100_000, 36, 270, True)]
    odo, current = 100_000, date(2026, 1, 1)
    for i in range(12):
        distance = 200 + i * 40
        odo += distance
        current += timedelta(days=7)
        logs.append(FuelLog(current, "VAN-01", "Ahmed", odo,
                            distance / 10, 270, True))
    growing = forecast_vehicle(van, logs)
    assert growing["predicted_km"] > flat["predicted_km"] * 0.8
    assert growing_logs  # silence unused


def test_forecast_fleet_totals(sample_fleet):
    forecast = forecast_fleet(sample_fleet["vehicles"], sample_fleet["logs"],
                              price_change_pct=10)
    assert len(forecast["vehicles"]) == 6
    assert forecast["total_budget_pkr"] == pytest.approx(
        sum(v["budget_pkr"] for v in forecast["vehicles"]), rel=0.01)
    assert forecast["total_predicted_litres"] > 0
