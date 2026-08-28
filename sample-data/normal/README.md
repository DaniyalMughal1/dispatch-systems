# normal

**SYNTHETIC ENGINEERING DATA. Not real operator data.**

Python module: `sample_data.normal` (`apps/api/sample_data/normal.py`)

## Purpose

A representative ordinary operating day.

## Size

30 trips, 6 driver-vehicle pairings (4 AMBULATORY, 2 WHEELCHAIR-capable). Deterministically
generated from a fixed seed — pickup windows are concentrated into two realistic demand bands (a
morning and an afternoon band), not spread uniformly, matching real dial-a-ride demand patterns.
One pairing has `end_location=None`, exercising the optimizer's circuit-closure fix with a real,
non-toy scenario.

## Measured outcome

All 30 trips scheduled, zero exceptions, at the fixed seed used here. This was **measured, not
guaranteed** (`docs/specs/sample-datasets.md` decision D4) — the realistic demand-band construction
happened to produce a comfortably-provisioned outcome rather than manufactured contention, which is
itself a legitimate, honest result. Solve time: ~0.34s.

## What it exercises

Varied pickup windows and appointment times, a mixed AMBULATORY/WHEELCHAIR fleet,
`DriverQualification` requirements, and the `end_location=None` circuit-closure path. Does not (at
this seed) exercise any `UnscheduledReasonCode` — see `impossible/` and `wheelchair-heavy/` for
guaranteed failure/contention coverage.
