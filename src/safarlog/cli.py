"""Command-line interface: ``safarlog <command>`` (or python -m safarlog.cli)."""

from __future__ import annotations

import argparse
import json
import sys

from .dataio import load_fleet
from .export import analysis_to_json, analysis_to_text, anomalies_to_csv
from .sample import generate_sample_fleet
from .service import (analyze_fleet, defaults_payload, forecast_payload,
                      maintenance_payload)


def _add_fleet_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--vehicles", help="vehicles CSV path")
    parser.add_argument("--fuel-logs", help="fuel logs CSV path")
    parser.add_argument("--maintenance", help="maintenance records CSV path")
    parser.add_argument("--sample", action="store_true",
                        help="use the seeded synthetic demo fleet")


def _load(args):
    if args.sample:
        fleet = generate_sample_fleet()
        return fleet["vehicles"], fleet["logs"], fleet["records"], fleet["as_of"]
    if not args.vehicles or not args.fuel_logs:
        raise SystemExit(
            "error: give --sample, or both --vehicles and --fuel-logs CSVs")
    fleet = load_fleet(args.vehicles, args.fuel_logs, args.maintenance)
    return fleet["vehicles"], fleet["logs"], fleet["records"], None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="safarlog",
        description="Fleet fuel, mileage and maintenance tracker: "
                    "full-to-full mileage, anomaly flags, cost per km, "
                    "driver ranking, maintenance plan, fuel budget forecast. "
                    "Flags are prompts to investigate, not proof of theft.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_demo = sub.add_parser("demo", help="analyse the seeded sample fleet")
    p_demo.add_argument("--format", default="text",
                        choices=["text", "json", "csv"])
    p_demo.add_argument("--price-change-pct", type=float, default=0.0)

    p_analyze = sub.add_parser("analyze", help="analyse CSV fleet data")
    _add_fleet_args(p_analyze)
    p_analyze.add_argument("--format", default="text",
                           choices=["text", "json", "csv"])
    p_analyze.add_argument("--price-change-pct", type=float, default=0.0)

    p_maint = sub.add_parser("maintenance", help="maintenance due plan")
    _add_fleet_args(p_maint)
    p_maint.add_argument("--horizon-days", type=int, default=30)
    p_maint.add_argument("--format", default="text", choices=["text", "json"])

    p_fc = sub.add_parser("forecast", help="next-month fuel budget forecast")
    _add_fleet_args(p_fc)
    p_fc.add_argument("--price-change-pct", type=float, default=0.0,
                      help="e.g. 10 for a 10%% price rise scenario")
    p_fc.add_argument("--format", default="text", choices=["text", "json"])

    sub.add_parser("defaults", help="illustrative maintenance intervals (JSON)")
    return parser


def _print_analysis(analysis: dict, fmt: str) -> None:
    if fmt == "json":
        print(analysis_to_json(analysis))
    elif fmt == "csv":
        print(anomalies_to_csv(analysis["anomalies"]), end="")
    else:
        print(analysis_to_text(analysis), end="")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "demo":
            fleet = generate_sample_fleet()
            analysis = analyze_fleet(
                fleet["vehicles"], fleet["logs"], fleet["records"],
                as_of=fleet["as_of"], price_change_pct=args.price_change_pct)
            _print_analysis(analysis, args.format)
        elif args.command == "analyze":
            vehicles, logs, records, as_of = _load(args)
            analysis = analyze_fleet(
                vehicles, logs, records, as_of=as_of,
                price_change_pct=args.price_change_pct)
            _print_analysis(analysis, args.format)
        elif args.command == "maintenance":
            vehicles, logs, records, as_of = _load(args)
            plan = maintenance_payload(vehicles, logs, records, as_of=as_of,
                                       horizon_days=args.horizon_days)
            if args.format == "json":
                print(json.dumps(plan, indent=2))
            else:
                print(f"Maintenance due in next {plan['horizon_days']} days "
                      f"(as of {plan['as_of']}): {len(plan['due_items'])} "
                      f"item(s), est. PKR {plan['estimated_cost_low_pkr']:,}–"
                      f"{plan['estimated_cost_high_pkr']:,} (illustrative)")
                for item in plan["due_items"]:
                    print(f"  {item['vehicle_id']:<8} {item['service']:<16} "
                          f"{item['status']:<9} due "
                          f"{item['estimated_due_date'] or 'unknown'}  "
                          f"PKR {item['cost_low_pkr']:,}–{item['cost_high_pkr']:,}")
                print(plan["disclaimer"])
        elif args.command == "forecast":
            vehicles, logs, _records, _as_of = _load(args)
            forecast = forecast_payload(
                vehicles, logs, price_change_pct=args.price_change_pct)
            if args.format == "json":
                print(json.dumps(forecast, indent=2))
            else:
                print(f"Next-month fuel budget "
                      f"(price change {args.price_change_pct:+g}%): "
                      f"PKR {forecast['total_budget_pkr']:,.0f} for "
                      f"{forecast['total_predicted_km']:,.0f} km / "
                      f"{forecast['total_predicted_litres']:,.1f} L")
                for row in forecast["vehicles"]:
                    budget = (f"PKR {row['budget_pkr']:,.0f}"
                              if row["budget_pkr"] is not None else "n/a")
                    print(f"  {row['vehicle_id']:<8} {row['predicted_km']:>8,.0f} km  "
                          f"{row['predicted_litres'] or 0:>7,.1f} L  {budget}")
        elif args.command == "defaults":
            print(json.dumps(defaults_payload(), indent=2))
    except (ValueError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
