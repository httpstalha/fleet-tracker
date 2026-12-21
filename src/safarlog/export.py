"""Export an analysis dict as JSON, CSV (anomalies) or plain text."""

from __future__ import annotations

import csv
import io
import json

ANOMALY_FIELDS = ["kind", "severity", "vehicle_id", "date", "driver",
                  "segment_km_per_l", "baseline_km_per_l",
                  "estimated_excess_litres", "estimated_loss_pkr",
                  "explanation"]


def analysis_to_json(analysis: dict) -> str:
    return json.dumps(analysis, indent=2, ensure_ascii=False)


def anomalies_to_csv(anomalies: list[dict]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=ANOMALY_FIELDS,
                            extrasaction="ignore")
    writer.writeheader()
    for row in anomalies:
        writer.writerow({f: ("" if row.get(f) is None else row.get(f))
                         for f in ANOMALY_FIELDS})
    return buffer.getvalue()


def _pkr(value) -> str:
    return "n/a" if value is None else f"PKR {value:,.0f}"


def analysis_to_text(analysis: dict) -> str:
    totals = analysis["totals"]
    lines = [
        "SafarLog fleet report",
        "=" * 60,
        f"Vehicles: {totals['vehicles']}   Drivers: {totals['drivers']}   "
        f"Fuel logs: {totals['fuel_logs']}   Segments: {totals['segments']}",
        f"Total fuel: {totals['total_litres']:,.1f} L   "
        f"Spend: {_pkr(totals['total_spend_pkr'])}   "
        f"Fleet cost/km: "
        + (f"PKR {totals['fleet_cost_per_km_pkr']:.2f}"
           if totals["fleet_cost_per_km_pkr"] is not None else "n/a"),
        "",
        "Per vehicle (full-to-full mileage):",
    ]
    for row in analysis["vehicles"]:
        mileage = (f"{row['baseline_km_per_l']:.2f} km/l baseline"
                   if row["baseline_km_per_l"] is not None else "no segments yet")
        cost = (f"PKR {row['cost_per_km_pkr']:.2f}/km"
                if row["cost_per_km_pkr"] is not None else "cost/km n/a")
        lines.append(
            f"  {row['vehicle_id']:<8} {row['vehicle_type']:<13} {mileage:<22} "
            f"{cost:<16} spend {_pkr(row['total_spend_pkr'])}")
    summary = analysis["anomaly_summary"]
    lines += ["", f"Anomalies: {summary['total']} "
              f"(estimated excess {summary['estimated_excess_litres']:,.1f} L, "
              f"{_pkr(summary['estimated_loss_pkr'])})"]
    for anomaly in analysis["anomalies"][:15]:
        lines.append(
            f"  [{anomaly['severity'].upper()}] {anomaly['date']} "
            f"{anomaly['vehicle_id']} {anomaly['kind']}: "
            f"{anomaly['explanation']}")
    if len(analysis["anomalies"]) > 15:
        lines.append(f"  ... and {len(analysis['anomalies']) - 15} more "
                     "(use --format json/csv for the full list)")
    lines += ["", "Driver ranking (mileage vs each vehicle's own baseline):"]
    for row in analysis["driver_ranking"]:
        lines.append(
            f"  {row['rank']}. {row['driver']:<18} "
            f"{row['mileage_vs_baseline_pct']:+.1f}% vs baseline over "
            f"{row['distance_km']:,.0f} km")
    plan = analysis.get("maintenance") or {}
    if plan:
        lines += ["", f"Maintenance due in next {plan['horizon_days']} days: "
                  f"{len(plan['due_items'])} item(s), estimated "
                  f"{_pkr(plan['estimated_cost_low_pkr'])}–"
                  f"{_pkr(plan['estimated_cost_high_pkr'])} (illustrative)"]
        for item in plan["due_items"][:10]:
            lines.append(
                f"  {item['vehicle_id']:<8} {item['service']:<16} "
                f"{item['status']:<9} due {item['estimated_due_date'] or 'unknown'}")
    forecast = analysis.get("forecast") or {}
    if forecast:
        lines += ["", f"Next-month fuel budget forecast: "
                  f"{_pkr(forecast['total_budget_pkr'])} "
                  f"({forecast['total_predicted_km']:,.0f} km, "
                  f"{forecast['total_predicted_litres']:,.1f} L)"]
    lines += ["", analysis.get("disclaimer", "")]
    return "\n".join(lines).rstrip() + "\n"
