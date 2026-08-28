# impossible

**SYNTHETIC ENGINEERING DATA. Not real operator data.**

Python module: `sample_data.impossible` (`apps/api/sample_data/impossible.py`)

## Purpose

Independently diagnosable failure/explanation coverage — every `UnscheduledReasonCode` the
deterministic system currently produces, using only realistic, understandable scenarios (no
invented fields, no exploited solver quirks — `docs/specs/sample-datasets.md` decision D6).

## Size

7 trips, 4 driver-vehicle pairings. Hand-written, fully deterministic.

## Measured outcome

1 of 7 trips scheduled (exactly one of a contention pair — provably exact, not a range), 6
unscheduled. Solve time: ~0.001s.

## What it exercises

All nine `UnscheduledReasonCode` values are confirmed present:

- `INSUFFICIENT_SEAT_CAPACITY`, `NO_COMPATIBLE_VEHICLE`, `NO_QUALIFIED_DRIVER_FOR_VEHICLE` — a
  5-passenger trip against a 4-seat fleet.
- `INSUFFICIENT_WHEELCHAIR_CAPACITY`, `NO_COMPATIBLE_VEHICLE`, `NO_QUALIFIED_DRIVER_FOR_VEHICLE`,
  `TRIP_QUALIFICATION_UNMET` — a trip needing 2 wheelchair seats and a qualified driver, checked
  against a wheelchair pairing with only 1 seat of capacity and a second wheelchair-typed pairing
  whose driver is only qualified for AMBULATORY.
- `MAX_RIDE_TIME_INFEASIBLE` — a 1-minute ride-time budget against a real multi-kilometre leg.
- `TRAVEL_ESTIMATE_UNAVAILABLE` — pickup/dropoff locations marked unavailable in the dataset's own
  travel-time provider.
- `NO_FEASIBLE_PAIRING` — a pickup pinned exactly at both AMBULATORY pairings' shift start with a
  nonzero depot distance, confirmed infeasible even alone.
- `GLOBAL_SCHEDULING_CONTENTION` — two trips at one exact pickup instant in the afternoon, when
  only one AMBULATORY pairing is still on shift.

Two trips are deliberately multi-cause rather than perfectly isolated: the current placeholder
`VehicleType` (2 members) / `DriverQualification` (1 member) enums make it structurally impossible
to isolate every code onto its own single-cause trip within one shared fleet — see this module's
own docstring for the full explanation. This was reported, not forced, per decision D6.
