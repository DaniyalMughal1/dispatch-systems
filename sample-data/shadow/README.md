# shadow

**SYNTHETIC ENGINEERING DATA. Not real operator data.**

Python module: `sample_data.shadow` (`apps/api/sample_data/shadow.py`)

## Purpose

A realistic operating-day *shape* for shadow-pilot rehearsal (`docs/SHADOW_PILOT.md`): large
enough and varied enough to prove the existing system survives the kind of day a 10-vehicle
operator actually runs, before any real operator data arrives. It is a rehearsal fixture, not a
substitute for real operator data or dispatcher review, and it is not the pilot-readiness
verification dataset (`pilot/` keeps that role).

## Size

42 trips, 8 driver-vehicle pairings (6 AMBULATORY, 2 WHEELCHAIR-capable). Sized from a measured
solve-time probe of pilot-shaped inputs on the development machine (40 trips/8 pairings ~1.8s,
50/10 ~3.5-4.7s), deliberately below the 60-trip tier that has shown flaky solve behaviour.

## Composition

Only rules the contract already approves are used (HC1-HC13, SO1/SO2, fixed pairings). Nothing
new was invented to make the day interesting.

- **Fleet and shifts**: four full-day (06:00-20:00) AMBULATORY pairings, one morning-only
  (06:00-13:00) and one afternoon-only (13:00-20:00) AMBULATORY pairing, two full-day WHEELCHAIR
  pairings. One WHEELCHAIR pairing has `end_location=None` (no fixed return-to-depot leg).
- **37 demand-band trips** generated from the same morning/afternoon pattern as `normal/` and
  `pilot/`: ~20% WHEELCHAIR (each with `dwell_time_minutes=5` for lift loading), ~45% with a
  tight `appointment_time` (SO2 pressure), ~15% with `max_ride_minutes=90` (HC13), ~10% with a
  feasible `dropoff_window` (HC7). Measured counts at this seed: 9 wheelchair trips, 19 with an
  appointment, 7 with a ride limit, 2 with a dropoff window.
- **1 legitimate `return_trip_id` pair** (home -> clinic in the morning, clinic -> home in the
  afternoon), the outbound leg carrying an appointment.
- **3 guaranteed, single-cause, non-adversarial unschedulable trips**, each valid canonical
  input:
  - `shadow-trip-wc-overcapacity`: wheelchair demand 3 > every vehicle's capacity 2 (HC2).
  - `shadow-trip-group-overcapacity`: 5 passengers > every vehicle's 4 seats (HC1).
  - `shadow-trip-after-hours`: pickup window 21:00-21:30, after every shift and availability
    window ends (HC11); surfaced as `NO_FEASIBLE_PAIRING` because the explanation layer's
    single-trip re-solve confirms it is infeasible even alone.

## Measured outcome

At the fixed seed used here: **39 of 42 trips scheduled, 3 unscheduled**, and the three
unscheduled trips are exactly the three constructed ones. No trip was lost to contention, and
zero appointment lateness was observed (every `APPOINTMENT_LATENESS` fact was 0): the fleet is
comfortably provisioned for this demand at this seed. Both facts are **measured, not
guaranteed** (the same discipline `normal/` and `pilot/` document). Solve time: ~1.5s on the
development machine. The independent validator reports zero violations.

Unscheduled reason codes, checked against every pairing (honest multi-cause reporting, the
pattern `impossible/` documents):

| Trip | Reason codes |
|---|---|
| `shadow-trip-wc-overcapacity` | `insufficient_wheelchair_capacity`, plus `no_compatible_vehicle`/`trip_qualification_unmet` against AMBULATORY pairings |
| `shadow-trip-group-overcapacity` | `insufficient_seat_capacity`, plus `no_compatible_vehicle` against WHEELCHAIR pairings |
| `shadow-trip-after-hours` | `no_feasible_pairing` |

## Routability against a real provider

Not yet probed. Coordinates are drawn inside the same generation box as `pilot/`, which extends
over the Toronto shoreline, so a draw can land on open water and return `ROUTE_NOT_FOUND` from a
real routing provider (that happened once in `pilot/` and was corrected). Running this dataset
with `--provider google` is expected to surface any such point as an explicit
`travel_estimate_unavailable` reason, never a fabricated estimate; correct any unroutable point
the way `pilot.py` documents before treating a live outcome as the dataset's baseline.

## Running it

```bash
cd apps/api
uv run python -m shadow_pilot --dataset shadow --out ./shadow-runs/shadow --fresh-process
```

See `docs/SHADOW_PILOT.md` for what the report contains.
