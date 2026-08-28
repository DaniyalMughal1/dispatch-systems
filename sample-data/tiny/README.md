# tiny

**SYNTHETIC ENGINEERING DATA. Not real operator data.**

Python module: `sample_data.tiny` (`apps/api/sample_data/tiny.py`)

## Purpose

A small, human-inspectable sanity/demo case — easy to read trip-by-trip, not a contention or
failure scenario.

## Size

5 trips, 2 driver-vehicle pairings. Hand-written, fully deterministic (no randomness).

## Measured outcome

All 5 trips scheduled, zero exceptions — every trip is individually and jointly feasible by
construction. Solve time: well under 0.1s.

## What it exercises

HC1-HC13 all satisfied for at least one trip each where applicable; one trip carries
`appointment_time` (exercising `APPOINTMENT_LATENESS`); one carries a `dropoff_window`; a mix of
AMBULATORY and WHEELCHAIR trips against a matching two-vehicle fleet.
