import json

import pytest

from safarlog.config import Settings
from safarlog.dataio import (fuel_logs_from_text, fuel_logs_to_csv,
                             load_fleet, maintenance_from_text,
                             maintenance_to_csv, vehicles_from_text,
                             vehicles_to_csv)
from safarlog.export import (analysis_to_json, analysis_to_text,
                             anomalies_to_csv)
from safarlog.sample import generate_sample_fleet, generate_synthetic_fleet
from safarlog.service import analyze_fleet, defaults_payload, sample_report

VEHICLES_CSV = """id,vehicle_type,fuel_type,tank_capacity_l,expected_km_per_l_min,expected_km_per_l_max,odometer_km,primary_driver
VAN-01,delivery_van,petrol,45,8,11,100000,Ahmed
RIK-01,rickshaw,petrol,12,20,28,90000,Usman
"""

FUEL_CSV = """date,vehicle_id,driver,odometer_km,litres,price_per_litre_pkr,full_tank,station
2026-01-01,VAN-01,Ahmed,100000,36,270,true,Pump A
2026-01-05,VAN-01,Ahmed,100300,30,270,true,Pump A
2026-01-09,VAN-01,Ahmed,100600,30,272,yes,Pump B
"""


def test_vehicles_csv_parse():
    vehicles = vehicles_from_text(VEHICLES_CSV)
    assert [v.id for v in vehicles] == ["VAN-01", "RIK-01"]
    assert vehicles[1].tank_capacity_l == 12


def test_fuel_csv_parse_bool_variants():
    logs = fuel_logs_from_text(FUEL_CSV)
    assert len(logs) == 3 and all(l.full_tank for l in logs)


def test_csv_missing_column_error():
    with pytest.raises(ValueError, match="missing columns"):
        fuel_logs_from_text("date,vehicle_id\n2026-01-01,VAN-01\n")


def test_csv_bad_row_reports_line():
    bad = FUEL_CSV + "2026-01-10,VAN-01,Ahmed,100900,-5,270,true,Pump A\n"
    with pytest.raises(ValueError, match="line 5"):
        fuel_logs_from_text(bad)


def test_csv_empty_error():
    with pytest.raises(ValueError, match="empty"):
        vehicles_from_text("")


def test_csv_round_trips(sample_fleet):
    vehicles = vehicles_from_text(vehicles_to_csv(sample_fleet["vehicles"]))
    logs = fuel_logs_from_text(fuel_logs_to_csv(sample_fleet["logs"]))
    records = maintenance_from_text(maintenance_to_csv(sample_fleet["records"]))
    assert len(vehicles) == 6
    assert len(logs) == len(sample_fleet["logs"])
    assert len(records) == len(sample_fleet["records"])
    assert logs[0].vehicle_id == sample_fleet["logs"][0].vehicle_id


def test_load_fleet_unknown_vehicle(tmp_path):
    (tmp_path / "v.csv").write_text(VEHICLES_CSV)
    (tmp_path / "f.csv").write_text(
        FUEL_CSV + "2026-01-10,XXX-99,Ahmed,100900,20,270,true,Pump A\n")
    with pytest.raises(ValueError, match="unknown vehicles"):
        load_fleet(tmp_path / "v.csv", tmp_path / "f.csv")


def test_load_fleet_ok(tmp_path):
    (tmp_path / "v.csv").write_text(VEHICLES_CSV)
    (tmp_path / "f.csv").write_text(FUEL_CSV)
    fleet = load_fleet(tmp_path / "v.csv", tmp_path / "f.csv")
    assert len(fleet["vehicles"]) == 2 and len(fleet["logs"]) == 3
    assert fleet["records"] == []


def test_sample_fleet_deterministic():
    first = generate_sample_fleet(seed=42)
    second = generate_sample_fleet(seed=42)
    assert [l.to_dict() for l in first["logs"]] == \
        [l.to_dict() for l in second["logs"]]
    assert first["planted"] == second["planted"]


def test_sample_fleet_shape(sample_fleet):
    assert len(sample_fleet["vehicles"]) == 6
    assert sample_fleet["planted"]
    assert all(l.litres <= 55 for l in sample_fleet["logs"])


def test_synthetic_fleet_ground_truth():
    fleet = generate_synthetic_fleet(seed=7, vehicle_count=10,
                                     segments_per_vehicle=8)
    assert len(fleet["vehicles"]) == 10
    assert set(fleet["true_mileage_km_per_l"]) == {
        v.id for v in fleet["vehicles"]}


def test_export_json_csv_text(sample_fleet):
    report = analyze_fleet(sample_fleet["vehicles"], sample_fleet["logs"],
                           sample_fleet["records"], as_of=sample_fleet["as_of"])
    parsed = json.loads(analysis_to_json(report))
    assert parsed["totals"]["vehicles"] == 6
    csv_text = anomalies_to_csv(report["anomalies"])
    assert csv_text.splitlines()[0].startswith("kind,severity")
    assert len(csv_text.splitlines()) == len(report["anomalies"]) + 1
    text = analysis_to_text(report)
    assert "SafarLog fleet report" in text
    assert "Driver ranking" in text
    assert "never proof of theft" in text


def test_sample_report_and_defaults():
    report = sample_report()
    assert report["sample"] is True
    assert report["planted_anomalies"]
    defaults = defaults_payload()
    assert "engine_oil" in defaults["maintenance_intervals"]


def test_analyze_rejects_empty_and_unknown(sample_fleet):
    with pytest.raises(ValueError):
        analyze_fleet([], [])
    logs = sample_fleet["logs"][:1]
    logs[0].vehicle_id = "NOPE-01"
    with pytest.raises(ValueError, match="unknown"):
        analyze_fleet(sample_fleet["vehicles"], logs)


def test_settings_defaults_and_env(monkeypatch):
    assert Settings.from_env().currency == "PKR"
    monkeypatch.setenv("SAFARLOG_MAX_DAILY_KM", "500")
    monkeypatch.setenv("SAFARLOG_LOW_MILEAGE_RATIO", "0.8")
    settings = Settings.from_env()
    assert settings.max_daily_km == 500
    assert settings.low_mileage_ratio == 0.8


@pytest.mark.parametrize("name,value", [
    ("SAFARLOG_MAX_DAILY_KM", "abc"),
    ("SAFARLOG_MAX_DAILY_KM", "-1"),
    ("SAFARLOG_LOW_MILEAGE_RATIO", "1.5"),
    ("SAFARLOG_PRICE_DEVIATION_PCT", "0"),
])
def test_settings_validation(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError):
        Settings.from_env()
