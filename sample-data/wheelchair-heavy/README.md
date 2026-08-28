# wheelchair-heavy

**SYNTHETIC ENGINEERING DATA. Not real operator data.**

Python module: `sample_data.wheelchair_heavy` (`apps/api/sample_data/wheelchair_heavy.py`)

## Purpose

Deterministic wheelchair capacity/resource pressure.

## Size

20 trips (5 simultaneous wheelchair trips + 1 over-capacity trip + 14 realistic AMBULATORY
filler), 4 driver-vehicle pairings (2 wheelchair-capable, 2 AMBULATORY). Deterministically
generated from a fixed seed.

Originally targeted 24 trips (18 filler); reduced to 20 (14 filler) after measurement — see
"Measured outcome" below.

## Two provable guarantees (pigeonhole, not a solver guess)

1. Five wheelchair trips share one exact (zero-width) pickup instant against only two
   wheelchair-capable pairings — at most 2 of the 5 can ever be scheduled at that instant, so at
   least 3 are guaranteed unscheduled.
2. One trip requests 3 wheelchair passengers against a fleet where every vehicle's
   `wheelchair_capacity` is 2 — guaranteed `INSUFFICIENT_WHEELCHAIR_CAPACITY` regardless of timing.

## Measured outcome

16 of 20 trips scheduled, 4 unscheduled — exactly matching the provable minimum (3 from the
pigeonhole + 1 over-capacity). Observed reason codes: `INSUFFICIENT_WHEELCHAIR_CAPACITY`,
`NO_COMPATIBLE_VEHICLE`, `TRIP_QUALIFICATION_UNMET` (both side effects of the over-capacity trip
also failing type/qualification checks against the AMBULATORY pairings), and
`GLOBAL_SCHEDULING_CONTENTION` (the simultaneous wheelchair trips that lost turned out to be
individually feasible, not locally infeasible). Solve time: ~0.19s at 20 trips.

**Solve-time note**: this adversarial structure (many trips at one exact instant) scales steeply,
not linearly — 24 trips (18 filler) measured ~4.5s, well outside the "fast" tier target, so the
filler count was reduced to 14 (20 trips total) to stay comfortably fast for default CI.

## What it exercises

`INSUFFICIENT_WHEELCHAIR_CAPACITY`, `NO_COMPATIBLE_VEHICLE`, `TRIP_QUALIFICATION_UNMET`,
`GLOBAL_SCHEDULING_CONTENTION`.
