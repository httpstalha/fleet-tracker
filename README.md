# 🚐 SafarLog — Fleet Tracker

[![CI](https://github.com/httpstalha/fleet-tracker/actions/workflows/ci.yml/badge.svg)](https://github.com/httpstalha/fleet-tracker/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12-blue)
![License](https://img.shields.io/badge/license-MIT-green)

**Fuel ka paisa kahan ja raha hai — aur gaari ki asal mileage kya hai?**
SafarLog is a fuel, mileage and maintenance tracker for small Pakistani
fleets — delivery vans, rickshaws, school vans, sales cars and pickups —
that still run on paper logbooks. It measures mileage the only honest way
(**full-tank to full-tank**), compares every segment against *that
vehicle's own* normal using robust statistics, and flags the fills that
don't add up: possible fuel theft or inflated claims, litres beyond tank
capacity, odometer going backwards, duplicate fills, inflated pump
prices. It then answers the money questions — cost per km per vehicle,
monthly spend per vehicle/driver, a **fair** driver ranking (normalised
to each vehicle's baseline, so a rickshaw driver and a school-van driver
can be compared), what maintenance is due or overdue, and next month's
fuel budget under price-rise scenarios. FastAPI service, Streamlit
dashboard and CLI over one tested core (113 tests, no network).

> ⚠️ **Honesty note:** maintenance intervals, service cost ranges and
> sample fuel prices shipped here are **illustrative, editable defaults**
> — not manufacturer schedules or market quotes. Confirm with the vehicle
> manual and your mechanic. And an anomaly flag is a **prompt to
> investigate** (logbook, pump receipt, leak, load, AC, odometer), never
> proof of theft on its own.

## The problem

A small fleet owner pays for fuel every day but usually cannot answer
three basic questions: what mileage does each vehicle actually give, what
does one kilometre cost, and is any fuel disappearing? Paper logs hide
all of it. A driver can claim 45 litres for a distance that needs 30, and
nobody notices because nobody computes mileage segment by segment — and
even if they do, one fixed rule ("below 10 km/l is bad") is useless when
the fleet mixes a 25 km/l rickshaw with an 8.5 km/l school van: it flags
every honest van fill and misses every rickshaw theft (in the evaluation
below that naive rule scores F1 0.38; SafarLog's per-vehicle robust
baseline scores 0.99). Meanwhile oil, tyres and brakes get missed until
the vehicle breaks down on route, which costs far more than the service
would have. SafarLog turns the same logbook entries — date, odometer,
litres, price, full/partial — into measured mileage, priced anomalies,
cost per km, a maintenance plan and a fuel budget.

## What it does

- **Full-to-full mileage** — segments between full fills only; partial
  fills are added into the segment they belong to. Per-segment km/l,
  distance-weighted overall mileage, and a median baseline per vehicle
  that a minority of bad segments cannot drag down.
- **Anomaly detection** — low mileage vs the vehicle's own median/MAD
  baseline (robust z-score), implausibly high mileage (unrecorded fill),
  litres exceeding tank capacity, odometer backwards, implausible daily
  km, duplicate/same-day fills, and price outliers vs the fleet median.
  Every flag has a severity, a plain explanation, and an estimated
  excess-litres / PKR-loss figure.
- **Cost analytics** — honest cost per km (segment cost ÷ segment
  distance), monthly fuel spend per vehicle and per driver, fleet
  totals, and a combined theft/leak/idling wastage estimate.
- **Fair driver ranking** — each driver's segment mileage as a ratio to
  *that vehicle's* baseline, distance-weighted. 1.00 = normal, whatever
  the vehicle.
- **Maintenance planner** — engine oil, filters, tyres, brake pads,
  battery, coolant and general service by km *and* months (whichever
  comes first): overdue / due-soon / ok / unknown, km and months
  remaining, estimated due date from average daily km, and a
  next-30-days plan sorted by urgency with an illustrative PKR range.
- **Fuel budget forecast** — next month's km from recent monthly trend
  (capped linear trend blended with the mean), litres at the vehicle's
  baseline mileage, and PKR budgets at −10% / 0% / +10% / +20% price
  scenarios (or any change you pass).
- **CSV in/out** — vehicles, fuel logs and maintenance records as plain
  CSVs (Excel/Sheets friendly), with line-numbered validation errors;
  analysis export as text, JSON or anomalies CSV.
- **Three interfaces** — FastAPI, Streamlit (sample fleet or CSV upload)
  and CLI over one core service layer.

## Quick start

```bash
pip install -r requirements.txt

# CLI — seeded sample fleet (6 vehicles, planted anomalies)
PYTHONPATH=src python -m safarlog.cli demo
PYTHONPATH=src python -m safarlog.cli demo --format json
PYTHONPATH=src python -m safarlog.cli demo --format csv   # anomalies CSV

# CLI — your own CSVs (see data/ for the format)
PYTHONPATH=src python -m safarlog.cli analyze \
  --vehicles data/vehicles.csv --fuel-logs data/fuel_logs.csv \
  --maintenance data/maintenance.csv
PYTHONPATH=src python -m safarlog.cli maintenance --sample --horizon-days 30
PYTHONPATH=src python -m safarlog.cli forecast --sample --price-change-pct 10
PYTHONPATH=src python -m safarlog.cli defaults   # editable interval table

# API
PYTHONPATH=src uvicorn safarlog.api:app --reload   # http://127.0.0.1:8000/docs

# Dashboard
PYTHONPATH=src streamlit run app.py
```

Or with Docker:

```bash
docker compose up --build
# API       http://127.0.0.1:8000/docs
# Dashboard http://127.0.0.1:8501
```

Sample output (`demo`, seeded synthetic fleet: 6 vehicles, 114 fuel logs,
84 full-to-full segments): fleet cost **PKR 25.58/km** on PKR 655,853 of
fuel; baselines from **8.47 km/l** (school van, PKR 35.47/km) to
**24.77 km/l** (rickshaw, PKR 11.98/km); **12 anomalies** flagged (11
planted low-mileage segments + 1 inflated price), an estimated
**71.5 excess litres ≈ PKR 20,187** to investigate; 9 overdue maintenance
items in the next-30-days plan (illustrative PKR 174,400–441,000); and a
next-month fuel budget of about **PKR 264,333** for ~11,478 km.

## API

| Endpoint | What it does |
|---|---|
| `GET /` | Service info + honesty note |
| `GET /health` | Health check |
| `GET /defaults` | Illustrative maintenance intervals & cost ranges |
| `GET /sample?price_change_pct=10` | Full analysis of the seeded demo fleet |
| `GET /sample/vehicles/{id}` | One sample vehicle's summary, segments, flags, maintenance, forecast |
| `GET /sample/maintenance?horizon_days=30` | Sample maintenance plan |
| `GET /sample/forecast?price_change_pct=10` | Sample fuel budget forecast |
| `POST /analyze` | Full fleet analysis from JSON vehicles/logs/records |
| `POST /vehicle-summary` | One vehicle's detail from a JSON fleet |
| `POST /maintenance/due` | Maintenance due plan (`horizon_days`) |
| `POST /forecast` | Next-month budget (`price_change_pct` scenario) |

## How the mileage & anomaly maths works

**Segments.** Only a full tank is a known quantity. A segment runs from
one full fill to the next; its fuel is every fill after the start up to
and including the closing full fill (partials included), its distance is
the odometer difference, and mileage is distance ÷ litres. Fills before
the first full tank and after the last one belong to no segment — they
still count in spend, never in mileage.

**Baseline.** Each vehicle's normal is the *median* of its segment
mileages, with spread measured by MAD (median absolute deviation). A
segment is flagged `low_mileage` when it falls below 85% of the median
**and** its modified z-score `0.6745·(x − median)/MAD` is below −2.5.
Median/MAD are robust: even with ~18% planted theft segments, the
baseline stays honest (evaluation MAPE 1.09% vs true mileage). Excess
litres = claimed litres − distance ÷ baseline; PKR loss prices that
excess at the segment's average pump price. With fewer than 4 segments
there is no trustworthy baseline yet, so segments are compared against
the vehicle's expected km/l range instead.

**Driver ranking** uses the same baseline: ratio = segment km/l ÷
vehicle baseline, distance-weighted per driver. A driver at −6% is
burning (or claiming) about 6% more than the vehicle's normal — on any
vehicle in the fleet.

## Evaluation

`python eval/run_eval.py` builds a seeded synthetic fleet (40 vehicles of
mixed types, 889 fuel logs, 640 segments) with **118 planted low-mileage
segments** claiming 22–50% more litres than the distance explains, then
scores segment-level detection. Real numbers from the current run:

| Detector | Flagged | Precision | Recall | F1 |
|---|---|---|---|---|
| **SafarLog robust per-vehicle baseline** | 115 | **1.00** | **0.97** | **0.99** |
| Naive fixed threshold (< 10 km/l for all) | 218 | 0.29 | 0.54 | 0.38 |

Baseline mileage estimation error vs each vehicle's true km/l: **MAPE
1.09%** (median APE 1.02%), even though the logs contain the planted
theft segments. Flagged excess: **908.3 L ≈ PKR 253,331** in the
synthetic fleet. Synthetic data is cleaner than real logbooks — treat
this as a sanity check of the method, not a field guarantee. The eval is
deterministic, offline, runs in CI, and writes `eval/results.json`
(generated, git-ignored).

## Data format

`data/` contains the sample fleet as three CSVs (regenerate with
`PYTHONPATH=src python scripts/generate_data.py`, validate with
`scripts/check_data.py`):

- `vehicles.csv` — `id, vehicle_type, fuel_type, tank_capacity_l,
  expected_km_per_l_min, expected_km_per_l_max, odometer_km,
  primary_driver`
- `fuel_logs.csv` — `date, vehicle_id, driver, odometer_km, litres,
  price_per_litre_pkr, full_tank, station` (`full_tank`: true/false —
  record it honestly, the whole method depends on it)
- `maintenance.csv` — `vehicle_id, service, date, odometer_km, cost_pkr,
  notes`

## Project structure

```
src/safarlog/
  models.py       Vehicle, FuelLog, TripLog, MaintenanceRecord + validation
  mileage.py      full-to-full segments, median/MAD baseline, robust z
  anomalies.py    theft/wastage, tank, odometer, duplicate, price flags
  analytics.py    cost per km, monthly spend, fair driver ranking
  maintenance.py  service intervals (illustrative), due plan
  forecast.py     next-month km/litres/PKR budget + price scenarios
  sample.py       seeded synthetic fleets with planted anomalies
  dataio.py       CSV import/export with line-numbered errors
  export.py       text / JSON / CSV report export
  service.py      one core layer behind API, dashboard and CLI
  schemas.py      pydantic request models
  api.py          FastAPI app
  cli.py          argparse CLI (demo/analyze/maintenance/forecast/defaults)
  config.py       environment settings
app.py            Streamlit dashboard
data/             sample vehicles / fuel_logs / maintenance CSVs
scripts/          generate_data.py, check_data.py
eval/run_eval.py  planted-theft detection evaluation (runs in CI)
tests/            113 tests (mileage, anomalies, maintenance, forecast,
                  CSV, export, config, API, CLI)
```

## Limitations

- Garbage in, garbage out: if `full_tank` or odometer readings are
  recorded carelessly, segments and flags inherit the error. The
  odometer/duplicate checks catch some of it, not all.
- A low-mileage flag cannot distinguish theft from a leak, long idling,
  heavy load, AC, hill routes or a faulty meter — investigate first.
- Driver attribution uses the driver of the closing fill of each segment;
  shared vehicles with mid-segment driver changes blur the ranking.
- Maintenance intervals/costs and sample prices are illustrative
  defaults; CNG/LPG are modelled as litres-equivalent only.
- No GPS/telematics, no live pump prices, no persistence — CSV/JSON in
  and out, by design.

## License

MIT — see [LICENSE](LICENSE). Copyright (c) 2026 Muhammad Talha Mazhar.
