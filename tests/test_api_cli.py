import json

import pytest
from fastapi.testclient import TestClient

from safarlog.api import app
from safarlog.cli import main
from safarlog.sample import generate_sample_fleet

client = TestClient(app)


def sample_payload():
    fleet = generate_sample_fleet()
    return {
        "vehicles": [v.to_dict() for v in fleet["vehicles"]],
        "fuel_logs": [l.to_dict() for l in fleet["logs"]],
        "maintenance_records": [r.to_dict() for r in fleet["records"]],
    }


def test_root_and_health():
    root = client.get("/").json()
    assert root["service"] == "SafarLog Fleet Tracker"
    assert "never proof of theft" in root["disclaimer"]
    assert client.get("/health").json()["status"] == "ok"


def test_defaults_endpoint():
    body = client.get("/defaults").json()
    assert "tyres" in body["maintenance_intervals"]


def test_sample_endpoint():
    body = client.get("/sample").json()
    assert body["totals"]["vehicles"] == 6
    assert body["anomaly_summary"]["total"] > 0
    assert body["forecast"]["total_budget_pkr"] > 0
    assert body["driver_ranking"]


def test_sample_price_scenario():
    base = client.get("/sample").json()["forecast"]["total_budget_pkr"]
    raised = client.get("/sample", params={"price_change_pct": 10}).json()
    assert raised["forecast"]["total_budget_pkr"] == pytest.approx(
        base * 1.1, rel=0.01)


def test_sample_vehicle_endpoint():
    body = client.get("/sample/vehicles/VAN-01").json()
    assert body["vehicle"]["vehicle_id"] == "VAN-01"
    assert body["segments"]
    assert client.get("/sample/vehicles/NOPE").status_code == 422


def test_sample_maintenance_and_forecast_endpoints():
    plan = client.get("/sample/maintenance").json()
    assert "due_items" in plan
    forecast = client.get("/sample/forecast",
                          params={"price_change_pct": 20}).json()
    assert forecast["price_change_pct"] == 20
    assert forecast["total_budget_pkr"] > 0


def test_analyze_endpoint():
    response = client.post("/analyze", json=sample_payload())
    assert response.status_code == 200
    body = response.json()
    assert body["totals"]["segments"] == 84
    assert body["monthly_spend_by_vehicle"]


def test_vehicle_summary_endpoint():
    payload = sample_payload()
    payload["vehicle_id"] = "RIK-01"
    body = client.post("/vehicle-summary", json=payload).json()
    assert body["vehicle"]["baseline_km_per_l"] > 20
    assert body["forecast"]["vehicle_id"] == "RIK-01"


def test_maintenance_due_endpoint():
    payload = sample_payload()
    payload["horizon_days"] = 60
    body = client.post("/maintenance/due", json=payload).json()
    assert body["horizon_days"] == 60


def test_forecast_endpoint():
    payload = sample_payload()
    payload["price_change_pct"] = -10
    body = client.post("/forecast", json=payload).json()
    assert body["price_change_pct"] == -10
    assert len(body["vehicles"]) == 6


def test_analyze_unknown_vehicle_422():
    payload = sample_payload()
    payload["fuel_logs"][0]["vehicle_id"] = "GHOST-01"
    assert client.post("/analyze", json=payload).status_code == 422


def test_analyze_invalid_vehicle_422():
    payload = sample_payload()
    payload["vehicles"][0]["fuel_type"] = "hydrogen"
    assert client.post("/analyze", json=payload).status_code == 422


def test_analyze_negative_litres_422():
    payload = sample_payload()
    payload["fuel_logs"][0]["litres"] = -3
    assert client.post("/analyze", json=payload).status_code == 422


# --- CLI ------------------------------------------------------------------

def test_cli_demo_text(capsys):
    assert main(["demo"]) == 0
    out = capsys.readouterr().out
    assert "SafarLog fleet report" in out
    assert "VAN-01" in out


def test_cli_demo_json(capsys):
    assert main(["demo", "--format", "json"]) == 0
    body = json.loads(capsys.readouterr().out)
    assert body["totals"]["vehicles"] == 6


def test_cli_demo_csv(capsys):
    assert main(["demo", "--format", "csv"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("kind,severity")
    assert len(lines) > 5


def test_cli_analyze_sample(capsys):
    assert main(["analyze", "--sample", "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["totals"]["vehicles"] == 6


def test_cli_analyze_csv_files(capsys, tmp_path):
    from safarlog.dataio import fuel_logs_to_csv, vehicles_to_csv
    fleet = generate_sample_fleet()
    (tmp_path / "v.csv").write_text(vehicles_to_csv(fleet["vehicles"]))
    (tmp_path / "f.csv").write_text(fuel_logs_to_csv(fleet["logs"]))
    assert main(["analyze", "--vehicles", str(tmp_path / "v.csv"),
                 "--fuel-logs", str(tmp_path / "f.csv")]) == 0
    assert "fleet report" in capsys.readouterr().out


def test_cli_maintenance_and_forecast(capsys):
    assert main(["maintenance", "--sample"]) == 0
    assert "Maintenance due" in capsys.readouterr().out
    assert main(["forecast", "--sample", "--price-change-pct", "10"]) == 0
    assert "Next-month fuel budget" in capsys.readouterr().out
    assert main(["forecast", "--sample", "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["total_budget_pkr"] > 0


def test_cli_defaults(capsys):
    assert main(["defaults"]) == 0
    assert "engine_oil" in json.loads(capsys.readouterr().out)[
        "maintenance_intervals"]


def test_cli_missing_file_returns_error(capsys):
    assert main(["analyze", "--vehicles", "nope.csv",
                 "--fuel-logs", "nope2.csv"]) == 2
    assert "error" in capsys.readouterr().err


def test_cli_requires_input():
    with pytest.raises(SystemExit):
        main(["analyze"])
