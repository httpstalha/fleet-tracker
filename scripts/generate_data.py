"""Generate the sample CSVs in data/ from the seeded synthetic fleet.

Run:  PYTHONPATH=src python scripts/generate_data.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from safarlog.dataio import (fuel_logs_to_csv, maintenance_to_csv,  # noqa: E402
                            vehicles_to_csv)
from safarlog.sample import generate_sample_fleet  # noqa: E402


def main() -> int:
    fleet = generate_sample_fleet()
    data_dir = ROOT / "data"
    data_dir.mkdir(exist_ok=True)
    (data_dir / "vehicles.csv").write_text(
        vehicles_to_csv(fleet["vehicles"]), encoding="utf-8")
    (data_dir / "fuel_logs.csv").write_text(
        fuel_logs_to_csv(fleet["logs"]), encoding="utf-8")
    (data_dir / "maintenance.csv").write_text(
        maintenance_to_csv(fleet["records"]), encoding="utf-8")
    print(f"wrote {len(fleet['vehicles'])} vehicles, {len(fleet['logs'])} "
          f"fuel logs, {len(fleet['records'])} maintenance records to {data_dir}")
    print(f"planted anomalies: {len(fleet['planted'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
