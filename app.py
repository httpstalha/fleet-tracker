"""Streamlit dashboard for SafarLog (streamlit is imported only here).

Run:  PYTHONPATH=src streamlit run app.py
"""

import streamlit as st

from safarlog import DISCLAIMER
from safarlog.dataio import (fuel_logs_from_text, maintenance_from_text,
                             vehicles_from_text)
from safarlog.sample import generate_sample_fleet
from safarlog.service import analyze_fleet

st.set_page_config(page_title="SafarLog Fleet Tracker", page_icon="🚐",
                   layout="wide")
st.title("🚐 SafarLog — Fleet Tracker")
st.caption("Full-to-full mileage, fuel anomaly flags, cost per km, fair "
           "driver ranking, maintenance plan and next-month fuel budget.")
st.warning(DISCLAIMER)

with st.sidebar:
    st.header("Data")
    source = st.radio("Fleet data", ["Sample fleet", "Upload CSVs"])
    price_change = st.slider("Fuel price change scenario (%)", -20, 40, 0)
    horizon = st.slider("Maintenance horizon (days)", 7, 90, 30)

fleet = generate_sample_fleet()
vehicles, logs, records, as_of = (fleet["vehicles"], fleet["logs"],
                                 fleet["records"], fleet["as_of"])
if source == "Upload CSVs":
    vehicles_file = st.file_uploader("vehicles.csv", type="csv")
    fuel_file = st.file_uploader("fuel_logs.csv", type="csv")
    maintenance_file = st.file_uploader("maintenance.csv (optional)", type="csv")
    if vehicles_file and fuel_file:
        try:
            vehicles = vehicles_from_text(vehicles_file.read().decode("utf-8"))
            logs = fuel_logs_from_text(fuel_file.read().decode("utf-8"))
            records = (maintenance_from_text(
                maintenance_file.read().decode("utf-8"))
                if maintenance_file else [])
            as_of = max((l.date for l in logs), default=as_of)
        except ValueError as exc:
            st.error(str(exc))
            st.stop()
    else:
        st.info("Upload vehicles.csv and fuel_logs.csv — showing the sample "
                "fleet meanwhile.")

report = analyze_fleet(vehicles, logs, records, as_of=as_of,
                       price_change_pct=float(price_change))
totals = report["totals"]
col1, col2, col3, col4 = st.columns(4)
col1.metric("Vehicles", totals["vehicles"])
col2.metric("Fuel spend", f"PKR {totals['total_spend_pkr']:,.0f}")
col3.metric("Fleet cost / km",
            f"PKR {totals['fleet_cost_per_km_pkr']:.2f}"
            if totals["fleet_cost_per_km_pkr"] is not None else "n/a")
col4.metric("Anomalies", report["anomaly_summary"]["total"],
            help="Prompts to investigate, not proof of theft.")

st.subheader("Per-vehicle mileage & cost (full-to-full)")
st.table([{
    "Vehicle": r["vehicle_id"], "Type": r["vehicle_type"],
    "Baseline km/l": r["baseline_km_per_l"],
    "Overall km/l": r["overall_km_per_l"],
    "Cost/km (PKR)": r["cost_per_km_pkr"],
    "Spend (PKR)": r["total_spend_pkr"], "Segments": r["segments"],
} for r in report["vehicles"]])

st.subheader("Anomaly flags — investigate, don't accuse")
if report["anomalies"]:
    st.table([{
        "Severity": a["severity"], "Date": a["date"],
        "Vehicle": a["vehicle_id"], "Driver": a["driver"],
        "Kind": a["kind"], "Excess L": a["estimated_excess_litres"],
        "Est. loss (PKR)": a["estimated_loss_pkr"],
        "Explanation": a["explanation"],
    } for a in report["anomalies"]])
else:
    st.success("No anomalies flagged.")
wastage = report["wastage_estimate"]
st.caption(f"Possible wastage/theft/idling excess: "
           f"{wastage['estimated_excess_litres']:,.1f} L "
           f"(PKR {wastage['estimated_loss_pkr']:,.0f}). {wastage['note']}")

st.subheader("Driver ranking (vs each vehicle's own baseline — fair)")
st.table([{
    "Rank": r["rank"], "Driver": r["driver"],
    "vs baseline %": r["mileage_vs_baseline_pct"],
    "Distance km": r["distance_km"], "Segments": r["segments"],
    "Excess L": r["estimated_excess_litres"],
} for r in report["driver_ranking"]])

st.subheader(f"Maintenance due (next {horizon} days, illustrative costs)")
plan = report["maintenance"]
due = [item for item in plan["all_status"]
       if item["status"] in ("overdue", "due_soon")]
if due:
    st.table([{
        "Vehicle": i["vehicle_id"], "Service": i["service"],
        "Status": i["status"], "Km remaining": i["km_remaining"],
        "Due date": i["estimated_due_date"],
        "Cost range (PKR)": f"{i['cost_low_pkr']:,}–{i['cost_high_pkr']:,}",
    } for i in due])
else:
    st.success("Nothing overdue or due soon.")
st.caption(plan["disclaimer"])

st.subheader("Next-month fuel budget forecast")
forecast = report["forecast"]
st.metric("Total budget", f"PKR {forecast['total_budget_pkr']:,.0f}"
          if forecast["total_budget_pkr"] is not None else "n/a")
st.table([{
    "Vehicle": r["vehicle_id"], "Predicted km": r["predicted_km"],
    "km/l used": r["km_per_l_used"], "Litres": r["predicted_litres"],
    "Budget (PKR)": r["budget_pkr"],
} for r in forecast["vehicles"]])
