import pytest

from safarlog.analytics import (driver_ranking, fleet_totals, monthly_spend,
                                vehicle_summaries, wastage_estimate)
from safarlog.anomalies import AnomalyConfig, anomaly_summary, detect_anomalies
from safarlog.models import FuelLog, Vehicle
from tests.conftest import make_logs


def kinds(anomalies):
    return [a.kind for a in anomalies]


# --- anomalies ------------------------------------------------------------

def test_low_mileage_flagged_with_excess(van):
    logs = make_logs(count=6, litres_list=[30, 30, 30, 45, 30, 30])
    anomalies = detect_anomalies([van], logs)
    low = [a for a in anomalies if a.kind == "low_mileage"]
    assert len(low) == 1
    assert low[0].estimated_excess_litres == pytest.approx(15.0)
    assert low[0].estimated_loss_pkr == pytest.approx(15 * 270)
    assert low[0].severity == "high"
    assert "investigate" in low[0].explanation or "check" in low[0].explanation


def test_honest_logs_no_low_mileage(van):
    logs = make_logs(count=6, litres_list=[29.5, 30.5, 30, 29, 31, 30])
    assert "low_mileage" not in kinds(detect_anomalies([van], logs))


def test_small_dip_not_flagged(van):
    logs = make_logs(count=6, litres_list=[30, 30, 30, 33, 30, 30])  # -9%
    assert "low_mileage" not in kinds(detect_anomalies([van], logs))


def test_high_mileage_flagged(van):
    logs = make_logs(count=6, litres_list=[30, 30, 30, 18, 30, 30])
    assert "high_mileage" in kinds(detect_anomalies([van], logs))


def test_over_tank_capacity(van):
    logs = make_logs(count=2)
    logs.append(FuelLog("2026-02-01", "VAN-01", "Ahmed", 100_900, 60, 270, True))
    over = [a for a in detect_anomalies([van], logs)
            if a.kind == "over_tank_capacity"]
    assert len(over) == 1
    assert over[0].estimated_excess_litres == pytest.approx(15.0)


def test_odometer_backwards(van):
    logs = make_logs(count=2)
    logs.append(FuelLog("2026-02-01", "VAN-01", "Ahmed", 100_100, 20, 270, True))
    assert "odometer_backwards" in kinds(detect_anomalies([van], logs))


def test_implausible_daily_km(van):
    logs = [FuelLog("2026-01-01", "VAN-01", "Ahmed", 100_000, 36, 270, True),
            FuelLog("2026-01-02", "VAN-01", "Ahmed", 101_500, 40, 270, True)]
    assert "implausible_daily_km" in kinds(detect_anomalies([van], logs))


def test_duplicate_fill_same_day(van):
    logs = make_logs(count=2)
    logs.append(logs[-1])  # exact duplicate
    dup = [a for a in detect_anomalies([van], logs) if a.kind == "duplicate_fill"]
    assert len(dup) == 1
    assert dup[0].estimated_excess_litres == pytest.approx(30.0)


def test_multiple_fills_same_day_low_severity(van):
    logs = make_logs(count=2)
    last = logs[-1]
    logs.append(FuelLog(last.date, "VAN-01", "Ahmed", last.odometer_km + 50,
                        5, 270, False))
    multi = [a for a in detect_anomalies([van], logs)
             if a.kind == "multiple_fills_same_day"]
    assert len(multi) == 1 and multi[0].severity == "low"


def test_price_outlier(van):
    logs = make_logs(count=6)
    logs[3].price_per_litre_pkr = 340.0
    price = [a for a in detect_anomalies([van], logs) if a.kind == "price_outlier"]
    assert len(price) == 1
    assert price[0].estimated_loss_pkr > 0


def test_price_outlier_needs_enough_logs(van):
    logs = make_logs(count=2)
    logs[1].price_per_litre_pkr = 400.0
    assert "price_outlier" not in kinds(detect_anomalies([van], logs))


def test_below_expected_range_without_baseline(van):
    logs = make_logs(count=2, litres=50)  # 6 km/l, expected min 8
    assert "below_expected_range" in kinds(detect_anomalies([van], logs))


def test_anomaly_config_thresholds_respected(van):
    logs = make_logs(count=6, litres_list=[30, 30, 30, 45, 30, 30])
    strict = AnomalyConfig(low_mileage_ratio=0.5)
    assert "low_mileage" not in kinds(detect_anomalies([van], logs, config=strict))


def test_anomaly_summary_and_sorting(van):
    logs = make_logs(count=6, litres_list=[30, 30, 30, 45, 30, 30])
    logs.append(FuelLog("2026-03-01", "VAN-01", "Ahmed", 102_100, 60, 270, True))
    anomalies = detect_anomalies([van], logs)
    summary = anomaly_summary(anomalies)
    assert summary["total"] == len(anomalies)
    assert summary["estimated_loss_pkr"] > 0
    assert anomalies[0].severity == "high"


def test_sample_fleet_planted_theft_mostly_detected(sample_fleet):
    anomalies = detect_anomalies(sample_fleet["vehicles"], sample_fleet["logs"])
    flagged = {(a.vehicle_id, a.date.isoformat()) for a in anomalies
               if a.kind == "low_mileage"}
    planted = {(p["vehicle_id"], p["end_date"]) for p in sample_fleet["planted"]
               if p["kind"] == "planted_low_mileage"}
    assert len(flagged & planted) >= len(planted) - 1
    assert "price_outlier" in kinds(anomalies)


# --- analytics ------------------------------------------------------------

def test_vehicle_summary_cost_per_km(van):
    summary = vehicle_summaries([van], make_logs(count=4))[0]
    assert summary["baseline_km_per_l"] == pytest.approx(10.0)
    assert summary["cost_per_km_pkr"] == pytest.approx(27.0)
    assert summary["segments"] == 4
    assert summary["total_spend_pkr"] == pytest.approx((36 + 120) * 270)


def test_vehicle_summary_no_logs(van):
    summary = vehicle_summaries([van], [])[0]
    assert summary["baseline_km_per_l"] is None
    assert summary["cost_per_km_pkr"] is None
    assert summary["current_odometer_km"] == van.odometer_km


def test_monthly_spend_by_vehicle_and_driver(van):
    logs = make_logs(count=8, gap_days=10)
    by_vehicle = monthly_spend(logs, by="vehicle")
    by_driver = monthly_spend(logs, by="driver")
    assert sum(r["spend_pkr"] for r in by_vehicle) == pytest.approx(
        sum(l.cost_pkr for l in logs))
    assert {r["driver"] for r in by_driver} == {"Ahmed"}
    with pytest.raises(ValueError):
        monthly_spend(logs, by="station")


def test_driver_ranking_is_normalised(van):
    rikshaw = Vehicle(id="RIK-01", vehicle_type="rickshaw", tank_capacity_l=12,
                      primary_driver="Usman")
    logs = (make_logs(count=5)  # Ahmed, honest 10 km/l van
            + make_logs(vehicle_id="RIK-01", driver="Usman", segment_km=250,
                        litres=12.5, count=5))  # Usman 20 km/l, below rikshaw norm
    ranking = driver_ranking([van, rikshaw], logs)
    # Both at their own baseline -> ratio ~1.0 despite very different km/l.
    assert all(abs(r["mileage_vs_baseline_ratio"] - 1.0) < 0.01 for r in ranking)
    assert ranking[0]["rank"] == 1


def test_driver_ranking_penalises_excess(van):
    logs = make_logs(count=6, litres_list=[30, 30, 45, 30, 30, 30])
    ranking = driver_ranking([van], logs)
    assert ranking[0]["estimated_excess_litres"] == pytest.approx(15.0)
    assert ranking[0]["mileage_vs_baseline_pct"] < 0


def test_fleet_totals(van):
    totals = fleet_totals([van], make_logs(count=4))
    assert totals["vehicles"] == 1 and totals["segments"] == 4
    assert totals["fleet_cost_per_km_pkr"] == pytest.approx(27.0)
    assert totals["median_price_pkr"] == 270.0


def test_wastage_estimate(van):
    logs = make_logs(count=6, litres_list=[30, 30, 30, 45, 30, 30])
    estimate = wastage_estimate(detect_anomalies([van], logs))
    assert estimate["flagged_segments"] == 1
    assert estimate["estimated_excess_litres"] == pytest.approx(15.0)
    assert "investigate" in estimate["note"]
