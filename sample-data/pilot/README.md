# pilot

**SYNTHETIC ENGINEERING DATA. Not real operator data.**

Python module: `sample_data.pilot` (`apps/api/sample_data/pilot.py`)

## Purpose

A representative single-day scenario for MVP pilot-readiness verification
(`docs/specs/pilot-readiness.md`). Not a substitute for real operator data or dispatcher review —
see `docs/PILOT_READINESS.md` for that distinction.

## Size

23 trips, 6 driver-vehicle pairings (4 AMBULATORY, 2 WHEELCHAIR-capable). Inside the
already-validated "medium" benchmark tier (20 trips/4 pairings), not the 60-trip large tier that
has shown flaky solve-time/optimality behavior in this environment.

## Composition

- 20 trips generated from realistic morning/afternoon demand bands (reuses `normal/`'s proven,
  non-manufactured time-window-pressure pattern), mixed AMBULATORY (~80%) and in-capacity
  WHEELCHAIR (~20%) trips, ~40% carrying `appointment_time` with moderately tight margins.
- 1 legitimate `return_trip_id` relationship: an outbound trip and its same-day return leg — no
  other sample dataset exercises this field.
- 1 guaranteed, single-cause, non-adversarial unscheduled trip: wheelchair demand (3) exceeds
  every vehicle's `wheelchair_capacity` (2), regardless of timing.

Every trip is valid canonical input — no artificially invalid data was constructed merely to force
an exception. The one guaranteed unscheduled trip results from real feasibility infeasibility, not
a manufactured invalid input.

## Measured outcome

At the fixed seed used here: **22 of 23 trips scheduled, 1 unscheduled** (the overcapacity trip).
Solve time: ~0.28s (comfortably inside the "medium" tier's 3.0s ceiling). Zero appointment
lateness was observed among scheduled trips — every `APPOINTMENT_LATENESS` fact present was
`lateness_seconds == 0`. This is **measured, not guaranteed** (mirrors `normal/`'s and
`wheelchair-heavy/`'s own documented discipline): the fleet is comfortably provisioned enough at
this seed that no scheduled trip lands late, which is itself a legitimate, honest result, not a
defect and not something this dataset was constructed to force either way.

The overcapacity trip's `UnscheduledReasonCode`s, checked against every pairing:
`INSUFFICIENT_WHEELCHAIR_CAPACITY` (against both WHEELCHAIR pairings), plus
`NO_COMPATIBLE_VEHICLE`/`TRIP_QUALIFICATION_UNMET` (against all four AMBULATORY pairings) —
honest multi-cause reporting, the same pattern `impossible/` already documents for trips checked
against an incompatible vehicle type.

The independent validator (`dispatch_api.independent_validator.validate_schedule`) reports zero
violations against this dataset's generated proposal.

## What it exercises

Mixed vehicle types, per-pairing wheelchair qualification, vehicle `availability_window` and
driver `shift` constraints, realistic pickup-window pressure, appointment-time pressure, a
`return_trip_id` relationship, and one legitimate, non-adversarial unscheduled outcome — the
specific mix `docs/specs/pilot-readiness.md` section 4 identified as missing from every existing
dataset.
