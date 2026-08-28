# stress

**SYNTHETIC ENGINEERING DATA. Not real operator data.**

Python module: `sample_data.stress` (`apps/api/sample_data/stress.py`) — opt-in only, not part of
default `uv run pytest`. Run explicitly: `uv run pytest tests/test_sample_data_stress.py -v -m benchmark`.

## Purpose

A larger synthetic scenario for future performance/regression engineering work — not an
explanation-case dataset.

## Size: reduced from the original 100/20 target after measurement

The originally-requested 100-trip/20-pairing candidate was built and measured against the real
optimizer first, as required (`docs/specs/sample-datasets.md` decision D3). It did **not** reach
`OPTIMAL` within the existing per-phase `MAX_SOLVE_SECONDS=30.0` guard (phase A reached only
`FEASIBLE` after ~31s). Per the approved safety rule, `MAX_SOLVE_SECONDS` was not raised — the
committed size was reduced instead.

| Candidate | Result |
|---|---|
| 100 trips / 20 pairings | Failed — phase A only `FEASIBLE` after ~31s |
| 80 / 16 | Failed — ~52s |
| 70 / 14 | Failed — ~41s |
| 65 / 13 | Failed — ~39s |
| **60 / 12 (committed default)** | **Succeeded — ~18s, confirmed deterministic across repeated runs** |
| 60 / 10 (for reference) | Succeeded — ~7.5s, matches the existing optimization-quality benchmark's large tier exactly |

60/12 was chosen as the largest size that reliably reached `OPTIMAL` with real margin below the
guard, while remaining a distinct, non-redundant scenario from the existing 60/10 benchmark tier
(same trip count, more pairings — a different combinatorial dimension). 150/30 was never
attempted, per the approved instruction not to without stopping for approval first.

`build_dataset(num_trips=..., num_pairings=...)` still accepts explicit overrides for anyone who
wants to re-measure a larger candidate later; the module docstring documents this table so that
work doesn't need to be repeated blind.

## What it exercises

Performance/regression coverage only — uniform AMBULATORY, realistic pickup-window spread. Not
intended to exercise every hard constraint or explanation case (see `impossible/` and
`wheelchair-heavy/` for that).
