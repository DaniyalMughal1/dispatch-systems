# Spec: public interactive demo (dispatchs.ca)

Status: approved for implementation by the project owner on 2026-11-29 (scope: Dispatch a Day,
You vs. CP-SAT, The Envelope; constraint explanations integrated into Dispatch a Day rather than a
standalone experience). This is a portfolio and evaluation surface, not a product stage of
`docs/BUILD_PLAN.md`; it adds no capability to the deterministic core and changes no protected path.

## Goal

A public, no-account website that shows the real engine at work on synthetic data: a solved
operating day with typed what-if edits, a hand-dispatch challenge judged by the real independent
validator, and the measured limits of the exact solver.

## Boundaries (non-negotiable)

1. **Every displayed plan comes from the engine.** Proposals are produced by
   `dispatch_api.services.simulate_schedule` (input validation, CP-SAT, independent validator,
   explanations, fingerprints). What-ifs use `dispatch_api.overrides.apply_manual_overrides`;
   comparisons use `dispatch_api.services.compare_proposals`. The demo never re-implements a hard
   constraint or an objective and never presents an animation as solver progress.
2. **No change to the decision core.** `optimizer.py`, `constraints.py`,
   `independent_validator.py`, `explanations.py`, `models.py` and the services are used unmodified.
   Solver diagnostics are read from `optimizer._LAST_DIAGNOSTICS` only in the demo adapter, as the
   benchmark harness already does; the displayed result is always the service result, and the build
   asserts the two are equal.
3. **Isolation from production data.** No database, no credentials, no Google Routes provider, no
   production routing snapshots. Travel times and road geometry are recorded once from a
   self-hosted OSRM router over an OpenStreetMap extract (`apps/api/demo_site/data/`) and replayed
   by `MatrixTravelTimeProvider`, which describes itself truthfully (`osrm`, `CAR_NO_TRAFFIC`).
4. **Synthetic data only.** Riders, trips, appointments, drivers and vehicles are invented.
   Facilities carry generic labels; homes are random points snapped to public roads.
5. **Honest labelling.** Precomputed results say when and on what machine they were solved; live
   results say they were solved just now. A new trip request is labelled as a new day input,
   because the engine's overrides cannot create trips. Feasible (validator) and proven optimal
   (CP-SAT bound) are presented as different claims. Planned vehicle positions are labelled as
   planned, never as tracking.
6. **No consequential actions.** The demo approves, exports, dispatches and notifies nothing.

## Components

| Component | Location | Notes |
|---|---|---|
| Demo adapter | `apps/api/demo_site/` | Scenarios, OSRM recording, matrix provider, codec, precompute build, challenge planner, live API |
| Recorded routing data | `apps/api/demo_site/data/` | 78 stops, 78×78 matrix, 1,408 leg geometries, Envelope re-verification |
| Website | `apps/site/` | Next.js, static; MapLibre over OpenFreeMap; reads `public/data/` |
| Browser validator | `apps/site/public/validator-worker.js`, `public/engine/` | Pyodide runs byte-identical copies of the validator files (SHA-256 checked) |
| Live solver (optional) | `apps/api/demo_site/server.py` | One bounded endpoint; the site works without it |

## Live versus precomputed

* **Precomputed (always available):** the original day, 50 recorded what-ifs covering all nine
  override types and three new requests, the challenge's optimal plan, and the Envelope data.
* **In the browser:** the challenge's validation (real Python validator under Pyodide).
* **Live (only when `NEXT_PUBLIC_DEMO_API_URL` is set):** custom what-if edits solved on request.
  Limits: three changes per request, 8 KB bodies, one solve at a time per process, a 15 s queue,
  a per-client token bucket, an LRU cache keyed by input fingerprint. A failure leaves the
  precomputed experience fully usable.

## Known limitations (stated on the site)

* The objectives (SO1 coverage, then SO2 lateness) have many equally optimal answers and the
  engine has no plan-stability objective, so a small edit can reassign many trips.
* Empty mileage is reported, not optimized; there are no shared rides; pairings are fixed.
* Determinism is per platform: the Linux container returned the same objective values as the
  macOS build machine for the same input, but a different optimal assignment. Live results are
  labelled as live, recorded ones with their machine.
* The Envelope timings come from one development machine; two headline runs were re-verified on
  the build machine and the date is shown.

## Tests

`apps/api/tests/demo_site/` re-validates every displayed schedule, re-solves the baseline and
sampled what-ifs to prove recorded fingerprints reproduce, checks the browser's engine copies are
byte-identical, checks the Envelope transcription against `docs/STRESS_TEST_MATRIX.md` §11.10, and
exercises the live API's limits. `apps/site/tests/` checks the view model and label coverage
against the recorded data.
