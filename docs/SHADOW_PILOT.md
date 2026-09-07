# Dispatch Systems — Shadow-Pilot Runbook

One documented workflow that takes one operating day from a CSV bundle through the real product
path and leaves everything a shadow evaluation needs in one directory. A shadow pilot means: the
operator keeps dispatching exactly as they do today; we generate a proposal from the same day's
data and compare it against what the dispatcher actually did. Nothing here executes, notifies,
or writes back to any operator system (`CLAUDE.md` principles 4, 5, 7).

## What the runner is

`apps/api/shadow_pilot/` is a developer/evaluation tool, not a product surface. Every product
step is an HTTP call into the real FastAPI application in-process (`dispatch_api.api.create_app`),
so the routers, application services, persistence, idempotency, and audit paths a dispatcher's
browser session exercises are the ones under test. The runner composes only infrastructure: the
database it writes to and the travel-time provider it injects.

```text
CSV bundle ──▶ POST /v1/imports/csv ──▶ POST /v1/schedules/generate (twice) ──▶ persisted proposal
                                                                                  │
   independent validator re-run explicitly on the persisted proposal ◀────────────┘
   deterministic explanations, counts, reasons, SO1/SO2 metrics, travel metrics
   [--approve]  POST .../approve  ──▶  POST .../exports  ──▶ export.zip
   [--fresh-process]  child process, different PYTHONHASHSEED, fingerprints compared
   shadow_report.json + shadow_report.md
```

## Prerequisites

```bash
cd apps/api
uv sync
```

macOS note: if `pytest` or the runner fails with `ModuleNotFoundError: No module named
'dispatch_api'` even though `uv sync` succeeded, the venv carries the macOS hidden flag and
Python 3.12.14 skips its `.pth` files. Run `chflags -R nohidden .venv` and retry.

## The command

Synthetic rehearsal (no network, no key; travel is straight-line at a fixed speed and every
report says so):

```bash
cd apps/api
uv run python -m shadow_pilot --dataset shadow --out ./shadow-runs/shadow --fresh-process
```

Real operator day (once a bundle exists, see "Real operator data" below):

```bash
cd apps/api
export DISPATCH_GOOGLE_ROUTES_API_KEY=...        # shell only; never argv, never a file in the repo
uv run python -m shadow_pilot --csv-dir ./operator-days/2026-03-12 \
    --out ./shadow-runs/2026-03-12 --provider google --fresh-process --label "day 1 shadow"
```

Options:

| Flag | Meaning |
|---|---|
| `--dataset NAME` | a synthetic sample dataset (`tiny`, `normal`, `pilot`, `shadow`, ...) written to `<out>/csv-bundle/` and imported through the real connector |
| `--csv-dir DIR` | a connector CSV bundle directory (the real-operator path) |
| `--provider sample\|google` | `sample` = SYNTHETIC straight-line routing; `google` = real Google Routes, requires `DISPATCH_GOOGLE_ROUTES_API_KEY`, billable |
| `--database-url URL` | SQLAlchemy URL; default is a fresh SQLite file inside `--out`. Migrated to head automatically. Never printed. |
| `--approve` | record an explicit approval of the generated proposal (a real `approvals` row with an explicit note) and export it |
| `--fresh-process` | re-run generation in a child process under a different `PYTHONHASHSEED` and compare proposal fingerprints |
| `--label TEXT` | free text recorded in the report |

`--approve` is off by default on purpose: an approval is a recorded human act bound to this exact
proposal (`docs/specs/approval-workflow.md`). Without it the run produces no approval and no
export; the proposal JSON and the Markdown report are still complete review artifacts.

## What comes out

| File | Contents |
|---|---|
| `shadow_report.md` | human-readable summary: outcome, counts, validation, objective metrics, travel, unresolved trips with reasons, the full assignment table, reproducibility, export, timings |
| `shadow_report.json` | the same facts, machine-readable (`schema_version` 1) |
| `import.json` | the connector's full response: canonical request, provenance, row/import errors |
| `proposal.json` | the full `POST /v1/schedules/generate` response: proposal id/version, fingerprints, schedule, explanations |
| `csv-bundle/` | the bundle that was imported (written only for `--dataset`) |
| `export.zip` | `schedule.csv`, `exceptions.csv`, `manifest.json` (only with `--approve`) |
| `fresh-process/` | the child run's own artifacts (only with `--fresh-process`) |
| `shadow_pilot.sqlite` | the run's database (default), with proposals, audit events, idempotency records, approval, export |

## What every reported number means

- **counts**: `total_trips`, `assigned_trips`, `unresolved_trips`, `coverage_percent`, pairings,
  vehicles/drivers used. Straight from the persisted proposal.
- **exceptions.by_reason_code**: how many unresolved trips carry each `UnscheduledReasonCode`
  (a trip may carry several, one per incompatible pairing it was checked against). `trips` lists
  each unresolved trip with its codes and the human-readable constraint messages.
- **validation**: the independent validator (`dispatch_api.independent_validator`) re-run on the
  proposal reloaded from the database. `valid` must be `true`; a `false` here is a product
  defect and the run exits non-zero.
- **objective** (`dispatch-scheduling-so1-so2-v1`): trips with an appointment, how many of them
  were assigned, total/max appointment lateness in seconds, late trip count. From the
  `APPOINTMENT_LATENESS` explanation facts, which are computed, never asserted.
- **travel**: loaded vs deadhead seconds and metres, computed by asking the run's own provider
  for the legs of each pairing's assigned sequence (`start_location -> first pickup` deadhead,
  `pickup -> dropoff` loaded, `dropoff -> next pickup` deadhead, `last dropoff -> end_location`
  deadhead when set). These describe the assigned sequences as the provider estimates them.
  They are **not** solver objectives (SO1/SO2 do not minimise travel) and, under `--provider
  sample`, they are straight-line engineering estimates, not driving. A leg the provider cannot
  estimate is counted in `unavailable_legs` and excluded, never guessed.
- **proposal**: `proposal_id`, `proposal_version`, `kind`, `objective_set`, `input_fingerprint`
  (the canonical request), `proposal_fingerprint` (the canonical schedule), `correlation_id`.
- **reproducibility**: `in_process` = a second generate of the identical input in the same
  process; `fresh_process` = a child process under a different hash seed. Both compare
  `proposal_fingerprint`. Any mismatch fails the run.
- **timings_seconds**: observed wall-clock per step. Observations, not targets.

Exit codes: 0 ok; 2 provider could not be built (e.g. missing key); 3 import failed; 4 generate
failed (the API's typed error code is in `outcome.error`); 5 independent validation failed;
6 reproducibility mismatch; 7 approval/export failed.

## Safety properties (each covered by `apps/api/tests/shadow_pilot/`)

- The API key is read from the environment by the provider only and never appears in any report,
  artifact, or stdout. A missing key stops at the provider stage with the env var's *name*.
- Provider failures never fabricate an estimate: an unroutable pair becomes an explicit
  `travel_estimate_unavailable` reason on the affected trip (optimizer), an `unavailable_legs`
  count (travel metrics), or an `INDEPENDENT_VALIDATION_FAILED` outcome, never a number.
- Nothing is approved or exported unless `--approve` is passed.
- No path in the runner can execute, notify, or write back anywhere; the only outbound HTTP call
  in the codebase remains the provider's read-only routing lookup.

## Live Google Routes verification (pilot-gate item 7)

Exact command, run from `apps/api` with the key exported in the shell:

```bash
export DISPATCH_GOOGLE_ROUTES_API_KEY=...
uv run pytest tests/test_production_travel_live.py -v -m live_provider        # 1x1 smoke, 1 element
uv run pytest tests/test_pilot_live_provider.py -v -m live_provider -s        # pilot dataset, real routing
```

The second test runs the `pilot` dataset through the runner with `--provider google` and
`--fresh-process` (two cold-cache runs; expect roughly 2x the dataset's ~530 billable matrix
elements) and prints the report path.

Pass criteria, all asserted by the test:

1. `outcome.status == ok` and `validation.valid == true` (zero independent-validator violations
   against real routing).
2. `provider.version == google-routes-v1`, `routing_mode == TRAFFIC_UNAWARE` (truthful provenance).
3. `reproducibility.in_process.identical` and `reproducibility.fresh_process.identical` both
   `true` (same proposal fingerprint from two fresh processes).
4. No key material in any artifact.
5. Recorded by hand afterwards in `docs/PILOT_READINESS.md`: the live scheduled/unscheduled split
   (this becomes the dataset's live baseline; it is not predicted), every
   `travel_estimate_unavailable` reason (an unroutable synthetic point is corrected in
   `sample_data/pilot.py` the way the existing correction documents), and the billed element
   count.

If the key is absent the test skips. Item 7 was closed by this exact run on 2026-09-04
(`docs/PILOT_READINESS.md`, "Live Google Routes verification (2026-09-04)"); re-run it after any
change to `production_travel/` or `sample_data/pilot.py` and re-baseline if the split moves.

## Real operator data — what to request

The connector's fixed schema (`docs/specs/csv-import.md`, column names in
`apps/api/src/dispatch_api/connectors/csv/columns.py`) is the ask. One operating day, one bundle
directory, UTF-8 CSV, header row exactly as named, ISO 8601 datetimes with a UTC offset (e.g.
`2026-03-12T08:00:00-04:00`), decimal-degree coordinates.

| File | Required columns | Optional columns |
|---|---|---|
| `metadata.csv` (one row) | `operating_day` (YYYY-MM-DD), `operating_day_timezone` (IANA, e.g. `America/Toronto`), `schema_version` (`1`) | |
| `trips.csv` | `trip_id`, `pickup_latitude`, `pickup_longitude`, `dropoff_latitude`, `dropoff_longitude`, `pickup_window_start`, `pickup_window_end`, `passenger_count`, `wheelchair_passenger_count` (a subset of `passenger_count`), `required_vehicle_type` (`ambulatory`/`wheelchair`), `required_driver_qualifications` (`;`-separated; `wheelchair_service` or empty) | `pickup_label`, `dropoff_label`, `appointment_time`, `dropoff_window_start`, `dropoff_window_end`, `max_ride_minutes`, `dwell_time_minutes`, `return_trip_id` |
| `vehicles.csv` | `vehicle_id`, `vehicle_type`, `seat_capacity`, `wheelchair_capacity`, `availability_window_start`, `availability_window_end` | |
| `drivers.csv` | `driver_id`, `shift_start`, `shift_end`, `qualifications` (`;`-separated), `qualified_vehicle_types` (`;`-separated) | |
| `pairings.csv` | `driver_id`, `vehicle_id`, `start_latitude`, `start_longitude` | `start_label`, `end_latitude`, `end_longitude`, `end_label` |
| `vehicle_type_compatibility.csv` | `vehicle_type`, `compatible_with_vehicle_type` (defaults to each type serving itself when omitted) | |

`apps/api/shadow-runs/<any run>/csv-bundle/` from a `--dataset` run is a complete worked example
of every file.

For the shadow comparison itself, also ask for the dispatcher's **actual** plan for that day as a
separate file the product does not import: `actual_assignments.csv` with `trip_id`, `driver_id`,
`vehicle_id`, `actual_pickup_time`, `actual_dropoff_time`, and a free-text `notes` column for
anything the dispatcher had to handle by hand (late cancellations, no-shows, vehicle swaps).

Privacy boundary (`docs/specs/pilot-readiness.md` section 18): pseudonymous IDs for trips,
drivers, and vehicles; coordinates but no passenger names, phone numbers, health details, or
street addresses in labels; no files enter this repository. The connector needs coordinates,
not addresses, and no geocoding exists in the product today: if the operator only has addresses,
geocoding happens on their side or by hand before the bundle is built.

Known limits to say up front: the day is scheduled as one fixed set of driver-vehicle pairings
(no pairing optimisation, no ride pooling, no same-day re-optimisation); `wheelchair_passenger_count`
counts within `passenger_count`; every hard constraint the product enforces is listed in
`docs/ARCHITECTURE.md` (HC1-HC13), and anything the operator enforces beyond those is a model gap
to record, not something to approximate.

## Datasets for rehearsal

| Dataset | Size | Use |
|---|---|---|
| `pilot` | 23 trips / 6 pairings | pilot-readiness verification dataset; measured 22/1 with the synthetic provider, **21/2 live** against Google Routes (`google-routes-v1`, 2026-09-04 at `0f4f0f9`, fingerprint `65051327…`, see `docs/PILOT_READINESS.md`); re-measured 2026-09-07 at `d2a3c51` after the solver stages: still **21/2 live**, fingerprint `507eaf90…` (baseline v2, same document) — the movement from `65051327…` is Google's estimates changing between the dates, not the solver: the `0f4f0f9` code returns `507eaf90…` against the same-day estimates |
| `shadow` | 42 trips / 8 pairings | realistic day shape: mixed shifts, wheelchair dwell, HC7/HC13 fields, tight appointments, three constructed unschedulable trips; measured 39/3, ~1.5s solve |

Measured on the development machine, `--dataset shadow --fresh-process --approve`: ~7s wall
clock total (two in-process generates ~1.5s each, one child process ~3.4s), 39/42 assigned,
validator valid, both reproducibility checks identical, loaded 7h11m over 284.7 km, deadhead
7h02m over 279.2 km under the synthetic provider.
