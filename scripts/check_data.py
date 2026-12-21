"""Validate the CSVs in data/ and print a one-screen summary.

Run:  PYTHONPATH=src python scripts/check_data.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from safarlog.dataio import load_fleet  # noqa: E402
from safarlog.service import analyze_fleet  # noqa: E402


def main() -> int:
    data_dir = ROOT / "data"
    fleet = load_fleet(data_dir / "vehicles.csv", data_dir / "fuel_logs.csv",
                       data_dir / "maintenance.csv")
    report = analyze_fleet(fleet["vehicles"], fleet["logs"], fleet["records"])
    totals = report["totals"]
    print(f"vehicles={totals['vehicles']} fuel_logs={totals['fuel_logs']} "
          f"maintenance_records={len(fleet['records'])} "
          f"segments={totals['segments']}")
    print(f"total_spend_pkr={totals['total_spend_pkr']:,.0f} "
          f"fleet_cost_per_km_pkr={totals['fleet_cost_per_km_pkr']}")
    print(f"anomalies={report['anomaly_summary']['total']} "
          f"by_kind={report['anomaly_summary']['by_kind']}")
    for row in report["vehicles"]:
        assert row["segments"] > 0, f"{row['vehicle_id']} has no segments"
    print("OK: data files parse and every vehicle has measurable segments.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
