# Dispatch Systems

**Constraint-aware scheduling for medical and accessible transportation.**

Dispatch Systems turns a day's trips, drivers, vehicles, and operating rules into a proposed
schedule that a dispatcher can inspect, revise, and approve. It works beside an existing dispatch
system and never dispatches anything on its own.

**[Example](#a-worked-example)** · **[Quickstart](#quickstart)** ·
**[How it works](#how-it-works)** · **[Documentation](#documentation)**

![The Dispatch Systems operator workspace showing a stored proposal: a summary block with 22 scheduled, 1 unresolved, 23 total trips and straight-line routing provenance, followed by scheduled trips grouped under each driver and vehicle pairing with pickup, drop-off, lateness, and fact columns.](docs/assets/readme/operator-workspace-schedule.png)

<sub>A stored proposal for the synthetic <code>pilot</code> day, reopened in the operator
workspace: 22 of 23 trips scheduled, grouped by driver and vehicle. Captured locally with
synthetic straight-line travel times, as the Routing line shows.</sub>

## The problem

A rider has a pickup window and often an appointment to reach. A wheelchair rider needs a free
wheelchair position, and some trips need a driver trained for wheelchair service. Drivers and
vehicles are available for only part of the day, and every leg takes real travel time.
Dispatchers reconcile these rules by hand. Dispatch Systems reads the same day as CSV, proposes a
schedule, explains what it could not place, and leaves the decision with the dispatcher.

## A worked example

**In:** one operating day as a CSV bundle: 23 trips, some needing wheelchair positions or
appointments, and six fixed driver/vehicle pairings (four ambulatory, two wheelchair-capable).
**Out:** a driver, vehicle, pickup time, and drop-off time for each scheduled trip, and structured
reasons for each trip left unscheduled.

The recorded live-routing baseline for this scenario
([source](docs/PILOT_READINESS.md#live-google-routes-verification-v2-2026-09-07--pass-versioned-live-baseline-v2-for-the-pilot-dataset)):

| Baseline v2 | |
|---|---|
| Recorded | 2026-09-07, commit `d2a3c51` |
| Demand | Synthetic: 23 trips, 6 fixed pairings |
| Travel times | Real Google Routes estimates, `TRAFFIC_UNAWARE` |
| Scheduled | 21 of 23 (91.3%), all 6 pairings used |
| Appointments | 6 appointment trips scheduled, 1 late by 35 min 37 s |
| Independent validator | 0 hard-constraint violations |
| Reproducibility | Same proposal fingerprint on a repeat run and in a fresh process |

The trips and fleet are invented; only the travel times are real. This is engineering evidence
from that date, not a rerun and not a customer result.

Why two trips were not scheduled:

- **`pilot-trip-wc-overcapacity`** carries three wheelchair riders, and every wheelchair van has
  two positions: `insufficient_wheelchair_capacity`, with the message
  `trip.wheelchair_passenger_count (3) exceeds vehicle.wheelchair_capacity (2)`.
- **`pilot-trip-11`** had eligible vehicles but did not fit in the optimal schedule alongside the
  other trips: `global_scheduling_contention`, confirmed by re-solving that trip on its own.

Lateness is a secondary objective, not a hard rule. Coverage comes first, so the solver accepts a
late arrival rather than dropping a trip.

## What a dispatcher can do

| | |
|---|---|
| **Import a day** | Upload the CSV bundle. If any row fails validation, nothing is imported, and each error names its file and row. |
| **Generate and inspect** | Review assignments grouped by driver and vehicle, appointment lateness, and the reasons behind each unscheduled trip. |
| **Simulate a change** | Apply one of nine supported edits, such as a time window, a wheelchair count, or a driver's shift. The result is a new proposal; the original is untouched. |
| **Compare proposals** | See metric deltas and per-trip changes. If the inputs differ, it shows facts but does not rank the proposals. |
| **Reopen stored proposals** | Each proposal is saved with its inputs and the travel estimates it used, and opens by link. |
| **Approve and export** | Approve one exact proposal and download `schedule.csv`, `exceptions.csv`, and a manifest. Unapproved proposals cannot be exported. |

![Animated walkthrough of the operator workspace: importing a CSV bundle, generating a schedule grouped by driver and vehicle, reading the reason codes for an unscheduled wheelchair trip, simulating one rider transferring to a seat, and comparing the baseline with the simulation, which schedules 23 of 23 trips.](docs/assets/readme/operator-workflow.gif)

<sub>Import, generate, read why a trip was not scheduled, simulate one rider transferring to a
seat, compare. Recorded from the real web app and API on the synthetic <code>pilot</code> day
with synthetic straight-line travel times.</sub>

## How it works

- **Exact, two-stage optimization.** OR-Tools CP-SAT first maximizes the number of scheduled
  trips, then holds that number fixed and minimizes total appointment lateness. One worker and a
  fixed seed keep it deterministic. If either stage cannot prove an optimum within 30 seconds,
  generation fails instead of returning a partial schedule. "Optimal" means optimal for these
  objectives and constraints, nothing broader.
- **An independent second check.** A separate validator re-checks all 13 hard constraints
  (capacity, wheelchair positions, vehicle type, qualifications, time windows, reachability,
  shifts, travel duration, and ride time). It never imports the optimizer or OR-Tools. If it finds
  a violation, no result is returned.
- **Explanations built from facts.** Assignments and unscheduled trips carry typed reason codes,
  computed after scheduling and unable to change it.
- **Replayable records.** Each proposal is stored with its input, fingerprints, and every travel
  estimate it used, so it can be replayed and re-validated later.
- **Approval bound to one proposal.** Approval checks the input and proposal fingerprints; any
  change creates a new proposal that needs its own approval.
- **One service layer.** The workspace, the HTTP API, and the CLI runner share the same typed
  services, and a test fails if an API route calls the optimizer directly.

No language model is involved in scheduling, feasibility, validation, or explanations.

```mermaid
flowchart TB
    UI["Operator workspace<br/>Next.js with server-side proxy"] --> API["HTTP API<br/>FastAPI, bearer credential"]
    API --> CSV["CSV connector"]
    API --> SVC["Application services<br/>generate · simulate · compare · approve · export"]
    SVC --> CORE
    subgraph CORE["Deterministic decision core"]
        direction LR
        VAL["Input<br/>validation"] --> OPT["CP-SAT<br/>optimizer"] --> CHK["Independent<br/>validator"] --> EXP["Explanation<br/>facts"]
    end
    CORE -.-> TT["Travel times<br/>Google Routes or synthetic"]
    SVC --> DB[("Proposals, routing snapshots,<br/>approvals, exports, audit events")]
    SVC --> ZIP["Approved export<br/>schedule · exceptions · manifest"]
```

## Quickstart

### CLI demo: no API key, no network

Needs Python 3.12+ and [uv](https://docs.astral.sh/uv/). Runs the synthetic `pilot` day through
import, generation, persistence, validation, and explanations, with synthetic travel times.

```bash
cd apps/api
uv sync
uv run python -m shadow_pilot --dataset pilot --out /tmp/dispatch-demo
```

Expect `23 total / 22 assigned / 1 unresolved` and `valid=True`; the full report is in
`/tmp/dispatch-demo/shadow_report.md`. Add `--fresh-process` to check reproducibility or
`--approve` to write `export.zip`. Use a new `--out` folder for each run.

### Web workspace

Needs Python 3.12+, uv, Node.js (tested with 24), and pnpm. Generating from the workspace calls
Google Routes, so it needs `DISPATCH_GOOGLE_ROUTES_API_KEY` and makes billable requests.

```bash
# Terminal 1: API on http://localhost:8000 (SQLite at apps/api/dispatch_api.db by default)
cd apps/api
uv sync
uv run alembic upgrade head
uv run python scripts/bootstrap_api_credential.py --organization-name demo --actor-id pilot-operator-ui
export DISPATCH_GOOGLE_ROUTES_API_KEY=...   # shell only; never commit it
uv run uvicorn dispatch_api.api:create_app --factory --port 8000
```

```bash
# Terminal 2: workspace on http://localhost:3000
cd apps/web
pnpm install
cp .env.example .env.local   # set DISPATCH_API_BEARER_TOKEN to the token printed above
pnpm dev
```

Upload the files from `/tmp/dispatch-demo/csv-bundle/` or the three-trip bundle in
[apps/web/public/demo-data](apps/web/public/demo-data). The token stays on the Next.js server;
never put it in a `NEXT_PUBLIC_` variable. Without a Google key, import works but Generate
fails, because the API never invents travel times.
[docs/LOCAL_SETUP.md](docs/LOCAL_SETUP.md) covers PostgreSQL, troubleshooting, and the
development-only synthetic-routing setup used for the images above.

## Status and limitations

- **Engineering prototype.** Evaluated on synthetic scenarios, with real routing for the `pilot`
  day. No real operator data or dispatcher review yet; the
  [design partner handoff](docs/DESIGN_PARTNER_HANDOFF.md) describes that step.
- **Model scope.** Fixed driver/vehicle pairings, two vehicle types, one driver qualification,
  and coordinates rather than addresses. No ride pooling, mileage minimization, or same-day
  re-planning. Re-solving after an edit can move trips the edit did not touch. Evidenced range:
  roughly 20–45 trips and 5–10 pairings per day.
- **No execution.** Exports are files. Nothing dispatches, notifies drivers, or writes back to an
  operator's system.
- **No agent interface.** No MCP server or external agent integration exists.
- **Basic access control.** Organization-scoped bearer credentials; the workspace uses one
  server-side credential. No user logins, roles, or SSO.
- **Data.** The model has no fields for passenger names, contact details, or health information.

## Repository

| Path | Purpose |
|---|---|
| [`apps/api`](apps/api) | Optimizer, validator, explanations, services, API, persistence, CSV connector, CLI runner |
| [`apps/web`](apps/web) | Operator workspace |
| [`sample-data`](sample-data) | Synthetic scenarios and what each one tests |
| [`docs`](docs) | Architecture, evaluation, and operational guides |

Built with Python, OR-Tools CP-SAT, FastAPI, PostgreSQL (SQLite locally) with SQLAlchemy and
Alembic, Next.js, React, and TypeScript.

## Documentation

- [Product scope](docs/PRODUCT.md) and [architecture](docs/ARCHITECTURE.md)
- [Pilot readiness](docs/PILOT_READINESS.md): verification evidence, including live-routing runs
- [Shadow pilot runbook](docs/SHADOW_PILOT.md): the CLI runner and its report
- [Design partner handoff](docs/DESIGN_PARTNER_HANDOFF.md): what a first operator pilot needs
- [Local setup](docs/LOCAL_SETUP.md): configuration and troubleshooting
- [Project decisions](docs/PROJECT_DECISIONS.md): settled design decisions
