"""Offline evaluation on a synthetic fleet with planted fuel theft.

A seeded fleet of varied vehicles (rickshaws at ~25 km/l next to school
vans at ~8 km/l) is generated with a known set of planted low-mileage
segments — fills claiming 22–50% more litres than the distance explains.

Two detectors are scored on segment-level precision / recall / F1:
1. SafarLog: segment mileage vs the vehicle's own median/MAD baseline.
2. Naive baseline: one fixed threshold for every vehicle (flag < 10 km/l),
   the rule of thumb a paper logbook check would use. It flags every
   honest van segment and misses every rickshaw theft.

Also reported: mileage estimation error — how close each vehicle's median
baseline lands to its true km/l. Writes eval/results.json (generated,
git-ignored). No network, fixed seed, runs in well under a second.
"""

from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from safarlog.anomalies import detect_anomalies  # noqa: E402
from safarlog.mileage import baseline_mileage, compute_segments  # noqa: E402
from safarlog.sample import generate_synthetic_fleet  # noqa: E402

SEED = 7
VEHICLES = 40
SEGMENTS_PER_VEHICLE = 16
NAIVE_THRESHOLD_KM_PER_L = 10.0


def _scores(flagged: set, planted: set) -> dict:
    true_positives = len(flagged & planted)
    precision = true_positives / len(flagged) if flagged else 0.0
    recall = true_positives / len(planted) if planted else 0.0
    f1 = (2 * precision * recall / (precision + recall)
          if precision + recall else 0.0)
    return {
        "flagged": len(flagged), "true_positives": true_positives,
        "precision": round(precision, 4), "recall": round(recall, 4),
        "f1": round(f1, 4),
    }


def main() -> int:
    fleet = generate_synthetic_fleet(
        seed=SEED, vehicle_count=VEHICLES,
        segments_per_vehicle=SEGMENTS_PER_VEHICLE)
    vehicles, logs = fleet["vehicles"], fleet["logs"]
    segments = compute_segments(logs)
    planted = {(p["vehicle_id"], p["end_date"]) for p in fleet["planted"]}

    anomalies = detect_anomalies(vehicles, logs, segments=segments)
    safarlog_flagged = {(a.vehicle_id, a.date.isoformat())
                        for a in anomalies if a.kind == "low_mileage"}
    naive_flagged = {(s.vehicle_id, s.end_date.isoformat())
                     for s in segments
                     if s.km_per_l < NAIVE_THRESHOLD_KM_PER_L}

    # Mileage estimation error: each vehicle's median baseline (computed
    # from logs that include the planted theft segments) vs the true km/l
    # used to generate it.
    true_mileage = fleet["true_mileage_km_per_l"]
    baseline_errors = []
    deviations = []
    for vehicle in vehicles:
        vehicle_segments = [s for s in segments if s.vehicle_id == vehicle.id]
        baseline = baseline_mileage(vehicle_segments)
        if not baseline:
            continue
        baseline_errors.append(
            abs(baseline - true_mileage[vehicle.id])
            / true_mileage[vehicle.id] * 100)
        for segment in vehicle_segments:
            if (segment.vehicle_id, segment.end_date.isoformat()) in planted:
                continue
            deviations.append(abs(segment.km_per_l - baseline) / baseline * 100)

    results = {
        "seed": SEED,
        "vehicles": len(vehicles),
        "fuel_logs": len(logs),
        "segments": len(segments),
        "planted_low_mileage_segments": len(planted),
        "naive_threshold_km_per_l": NAIVE_THRESHOLD_KM_PER_L,
        "safarlog_robust_baseline": _scores(safarlog_flagged, planted),
        "naive_fixed_threshold": _scores(naive_flagged, planted),
        "baseline_mileage_mape_pct": round(
            statistics.fmean(baseline_errors), 2),
        "baseline_mileage_median_ape_pct": round(
            statistics.median(baseline_errors), 2),
        "honest_segment_median_deviation_from_baseline_pct": round(
            statistics.median(deviations), 2),
        "estimated_excess_litres_flagged": round(sum(
            a.estimated_excess_litres for a in anomalies
            if a.kind == "low_mileage"), 1),
        "estimated_loss_pkr_flagged": round(sum(
            a.estimated_loss_pkr for a in anomalies
            if a.kind == "low_mileage"), 0),
    }
    out_path = ROOT / "eval" / "results.json"
    out_path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
