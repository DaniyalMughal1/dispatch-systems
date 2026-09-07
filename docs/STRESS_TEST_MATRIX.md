# Dispatch Systems — Stress Test Matrix

The validation corpus exists to break the scheduler before a customer does. This document is
the authoritative record of what has been challenged, how, with what data, and what was found.
Section 10 records the dense-demand solver scalability stage and section 11 the exact-solver
configuration stage (both 2026-09-06). It is regenerated in part (`cd apps/api && uv run python -m sample_data.corpus.matrix` prints
the catalogue and coverage tables in the appendix) and completed by hand with observed results.
Every result below was measured on the development machine on 2026-09-05 at the commits named
in each section; nothing is predicted.

Nothing in the corpus changes HC1-HC13, IV1-IV9, SO1/SO2, the V1 scope, the passenger /
wheelchair semantics, fixed driver-vehicle pairings, or approval requirements. A failing
dataset triggered an investigation of the implementation; four implementation defects were
fixed (section 3); no contract was changed (one spec wording update is flagged in section 9).

## 1. Corpus architecture

| Category | Location | What it is | Provenance |
|---|---|---|---|
| A. Contract fixtures | `apps/api/sample_data/corpus/contract/` | 109 small deterministic scenarios, one rule at a time, every threshold pinned from both sides (threshold-1 / threshold / threshold+1) | `DISPATCH_TEST_ONLY` |
| B. Adversarial days | `apps/api/sample_data/corpus/adversarial/` | 12 contract-valid operating days combining 3-6 pressures | `SYNTHETIC` |
| C. Public benchmark adaptations | `apps/api/sample_data/corpus/benchmarks/` | Cordeau (2006) a/b and Cordeau-Laporte (2003) pr DARP instances, download-on-demand, SHA-256 pinned | `ORIGINAL_PUBLIC_DATA` / `DERIVED` + `SYNTHETIC` enrichment (recorded seed) |
| D. Real-demand-derived days | `apps/api/sample_data/corpus/real_demand/` | Manhattan Dial-a-Ride Benchmark (NYC TLC 2015-2016, CC BY 4.0): virtual-stop coordinates, OSRM durations, passenger counts, request instants; five text members fetched by HTTP range from the 760 MB zip | `ORIGINAL_PUBLIC_DATA` / `DERIVED` + `SYNTHETIC` enrichment |
| E. Scale / stress | `apps/api/sample_data/corpus/scale.py` | spread-out ladder 10 → 500 trips; dense 15-minute-window ladder | `SYNTHETIC` |
| F. Generative | `apps/api/sample_data/corpus/generative.py` | seeded random contract-valid days, six profiles, validator as oracle | `SYNTHETIC` |
| Mutation | `apps/api/sample_data/corpus/mutation.py` | eleven single-change mutations of known-good days | `SYNTHETIC` |

Every scenario carries a `Provenance` with a complete per-field origin map (`ORIGINAL_PUBLIC_DATA`,
`DERIVED`, `SYNTHETIC`, `DISPATCH_TEST_ONLY`). Wheelchair, accessibility and qualification data
is never attributed to a public source: no public dataset used here records it. Public taxi
demand is used for geography, timing, density and passenger counts only and is never presented
as NEMT data.

The generic runner (`apps/api/tests/corpus/runner.py`) executes every scenario the same way:
IV1-IV9 → `optimizer.schedule` → **independent validator as oracle** → explanations → accounting
(every trip exactly once, every exception non-empty, every unscheduled trip explained, dropoff
never before pickup) → scenario expectations → a second run with identical fingerprint.

### How to run

```bash
cd apps/api
uv run pytest tests/corpus                                   # default suite, ~60 s
uv run pytest tests/corpus -m benchmark                      # 900-day sweep, scale ladders, slow mutations
uv run python -m sample_data.corpus.benchmarks.download      # fetch pinned public inputs (never committed)
uv run pytest tests/corpus/test_public_benchmarks.py -m public_benchmark -s
uv run pytest tests/corpus/test_live_google_sampling.py -m live_provider -s   # key in env, ~90 billable elements
uv run python -m sample_data.corpus.scale                    # scale ladder table
uv run python -m sample_data.corpus.matrix                   # this document's appendix
```

## 2. Results summary

| Suite | Scenarios / cases | Result (2026-09-05, HEAD of this branch) |
|---|---|---|
| A. contract fixtures | 109 scenarios (+ names-unique check) | **pass** (7 failed at first run → 4 defects fixed, 3 fixture corrections) |
| B. adversarial days | 12 scenarios | **pass** |
| F. generative, default | 6 profiles × 12 seeds = 72 days | **pass** |
| F. generative, sweep (`-m benchmark`) | 6 profiles × 150 seeds = 900 days | see section 6 |
| Mutation | 6 base days × 10-11 mutations = 63 cases (+ 10 on the 42-trip `shadow` day under `-m benchmark`) | **pass** |
| Determinism | 100 repeats; 3 days × 3 `PYTHONHASHSEED` fresh processes; 6 profiles × 4 seeds × 3 row-order permutations; 3 prefetch orders; partial cache; every registry scenario built twice | **pass** |
| Provider failures (stateful) | 10 tests | **pass** |
| C. Cordeau DARP | 21 instances parsed and adapted; 17 solved through the oracle | **pass**, coverage 85-100% (section 4) |
| D. Manhattan NYC-TLC | 3 slices inside the envelope pass the oracle; 5 slices beyond it are recorded xfails | **envelope finding** (section 5) |
| E. scale ladder | 10/25/50/60/75 optimal; 100/200/500 exceed the 30 s optimality guard | **envelope finding** (section 5) |
| Live Google Routes sampling | 6 probes | **pass** (section 7) |

Full backend suite at HEAD: `uv run pytest` → 834 passed, 1 skipped; `uv run mypy` strict clean;
`ruff check` / `ruff format --check` clean.

## 3. Defects discovered, minimised, and fixed

Each was found by a corpus fixture that now serves as its permanent regression test. None
required a change to HC/IV/SO semantics.

| # | Minimal reproducer (fixture) | Symptom | Root cause | Fix (commit) |
|---|---|---|---|---|
| 1 | `numerical/pickup_window_with_microseconds` (window 8:00:00.5-8:00:01.5), also `zero_width_window_at_half_second`, `shift_with_microseconds`, `dropoff_window_with_microseconds` | `OptimizerInternalError` (HTTP 500) on contract-valid input: the solver picked 8:00:00, outside the real window | CP-SAT bounds were `int(datetime.timestamp())`, truncating sub-second window edges *outward* | windows rounded inward with exact integer arithmetic; a window with no whole second keeps the trip out of the model → `NO_FEASIBLE_PAIRING`; SO2 appointment instant rounds up so solver lateness equals reported lateness (`fix(optimizer): round every window inward…`) |
| 2 | `time/identity_trip_then_departure_with_equal_pickups` (identity trip `z-stay` x→x 0 s, then `a-leave` x→y, both pinned 8:00) | `OptimizerInternalError`: post-solve verification saw an impossible route (HC9) on a legal schedule | optimizer verification, independent validator and explanations all ordered equal-pickup ties by `trip_id`; the departure's id sorted first | route order is `(pickup, dropoff, trip_id)`; the validator spec's description of its reconstruction sort updated to match (`fix(scheduling): reconstruct route order…`). Residual: two zero-duration trips at the same instant and location under an asymmetric provider still order by id |
| 3 | `provider/depot_leg_unavailable_loser_reports_contention` (pairing B's depot unroutable; two pinned 9:00 trips compete for pairing A) | the loser was explained as `travel_estimate_unavailable` only, although it lost to contention on a routable pairing | leg-level `TRAVEL_ESTIMATE_UNAVAILABLE` facts collected for another pairing's depot arc suppressed the `RESOURCE_CONTENTION` fallback | every modeled-but-unselected trip carries `RESOURCE_CONTENTION` in addition to leg facts; the explanation re-solve then classifies correctly and the arc failure stays an accurate secondary fact (`fix(optimizer): a trip that lost in the model…`) |
| 4 | `iv/no_pairings_at_all` (one trip, zero drivers/vehicles/pairings — IV-valid) | the unscheduled trip's explanation had zero reasons | `NO_STATICALLY_ELIGIBLE_PAIRING` breaks down per pairing; with no pairings the breakdown is empty | empty breakdown → `NO_FEASIBLE_PAIRING` with the optimizer's violation as `source_violation` (`fix(explanations): never leave an unscheduled trip…`) |

Fixture corrections during the same pass (not product defects): an SO2 tie in
`time/pickup_exactly_at_window_start` (appointment moved so only one pickup is on time); an
over-tight `max_scheduled` in `adversarial/accessible_rush`; a trip in `adversarial/end_of_day_crunch`
that is genuinely infeasible alone (`NO_FEASIBLE_PAIRING`, not contention); the public adapters'
compatibility (an accessible van must be allowed to carry ambulatory riders, otherwise a3-24 and
b4-40 were starved to 17% and 10% for a reason unrelated to the product).

Observations recorded, not changed: (a) the HC13 precheck runs before the batch prefetch, so each
trip with `max_ride_minutes` costs one cold 1×1 lookup (one billable Google element each) before
batching; (b) SO2 systematically takes the HC12-legal *early* dropoff (`nominal − 60 s`) to shave
lateness, which is contract-permitted but means reported dropoffs sit 60 s before travel physically
completes; (c) a negative `TravelEstimate.duration_seconds` from a malformed provider is trusted by
the optimizer as a negative arc; the independent validator rejects any schedule that exploits it
(`VEHICLE_DOUBLE_BOOKED`), so no such schedule reaches a caller, but nothing rejects the estimate
at the provider boundary (`tests/corpus/test_provider_failures.py::test_negative_duration_estimate…`).

## 4. Public benchmark results (C)

Cordeau instances, `-m public_benchmark`, wheelchair-serves-both compatibility, default
enrichment (seed 20260401: 15% wheelchair requests, 50% accessible vehicles). Wall time covers two
`schedule()` calls (determinism check) plus the explanation layer's contention re-solves.
Coverage is structurally below the DARP optimum of 100% because V1 does not pool riders; it is
reported for robustness, not solution quality.

| Instance | Family | Trips | Pairings | Q / L (min) | Scheduled | Coverage | Validator | Wall |
|---|---|---|---|---|---|---|---|---|
| a2-16 | branch-and-cut | 16 | 2 | 3 / 30 | 16 | 100% | valid | 0.16 s |
| a2-20 | branch-and-cut | 20 | 2 | 3 / 30 | 17 | 85% | valid | 2.81 s |
| a2-24 | branch-and-cut | 24 | 2 | 3 / 30 | 23 | 96% | valid | 2.54 s |
| a3-24 | branch-and-cut | 24 | 3 | 3 / 30 | 24 | 100% | valid | 1.42 s |
| a3-36 | branch-and-cut | 36 | 3 | 3 / 30 | 34 | 94% | valid | 2.52 s |
| a4-32 | branch-and-cut | 32 | 4 | 3 / 30 | 32 | 100% | valid | 3.64 s |
| a4-48 | branch-and-cut | 48 | 4 | 3 / 30 | 48 | 100% | valid | 9.87 s |
| a5-50 | branch-and-cut | 50 | 5 | 3 / 30 | 50 | 100% | valid | 10.68 s |
| a6-60 | branch-and-cut | 60 | 6 | 3 / 30 | 60 | 100% | valid | 24.95 s |
| b2-16 | branch-and-cut | 16 | 2 | 6 / 45 | 16 | 100% | valid | 0.22 s |
| b3-30 | branch-and-cut | 30 | 3 | 6 / 45 | 29 | 97% | valid | 2.03 s |
| b4-40 | branch-and-cut | 40 | 4 | 6 / 45 | 40 | 100% | valid | 5.18 s |
| b5-50 | branch-and-cut | 50 | 5 | 6 / 45 | 49 | 98% | valid | 12.86 s |
| pr01 | tabu | 24 | 3 | 6 / 90 | 24 | 100% | valid | 0.81 s |
| pr02 | tabu | 48 | 5 | 6 / 90 | 48 | 100% | valid | 9.98 s |
| pr07 | tabu | 36 | 4 | 6 / 90 | 36 | 100% | valid | 3.98 s |
| pr11 | tabu | 24 | 3 | 6 / 90 | 24 | 100% | valid | 1.13 s |
| a8-96, pr03, pr05, pr09 | — | 96 / 72 / 120 / 108 | 8 / 7 / 11 / 8 | — | parsed and adapted only | — | — | beyond the envelope in section 5 |

Also passing: the same three smallest instances with hostile enrichment (40% wheelchair
requests, half the accessible vans driven by an unqualified driver).

## 5. Scale results (E) and the real-demand envelope (D)

Spread-out synthetic ladder (`python -m sample_data.corpus.scale`, pairings ≈ trips/6, demand in
two bands 06:00-11:00 and 13:00-18:00, area 4·√trips km):

| Trips | Pairings | Travel pairs | Generate | Solver | Scheduled | Validator | Explain | Peak RSS |
|---|---|---|---|---|---|---|---|---|
| 10 | 2 | 140 | 0.02 s | OPTIMAL | 10/10 | <1 ms (valid) | <10 ms | 92 MB |
| 25 | 4 | 431 | 0.08 s | OPTIMAL | 17/25 | <1 ms (valid) | <10 ms | 97 MB |
| 50 | 8 | 2,177 | 5.02 s | OPTIMAL | 49/50 | <1 ms (valid) | <10 ms | 140 MB |
| 60 | 10 | 2,881 | 15.69 s | OPTIMAL | 51/60 | <1 ms (valid) | — | 600 MB |
| 75 | 12 | 4,057 | 12.64 s | OPTIMAL | 63/75 | <1 ms (valid) | — | 600 MB |
| 100 | 17 | 7,829 | 30.53 s | **not proven OPTIMAL in 30 s (FEASIBLE) → `OptimizerInternalError`** | — | — | — | 344 MB |
| 200 | 33 | 31,310 | 33.69 s | **UNKNOWN in 30 s → `OptimizerInternalError`** | — | — | — | 1,816 MB |
| 500 | 83 | 179,570 | 88.51 s | **UNKNOWN → `OptimizerInternalError`** (58 s of that is building 180k arcs) | — | — | — | 4,798 MB |

Dense 15-minute-window ladder (every trip requests pickup within one 15-minute window, 5-15 min
legs, the shape of consecutive Manhattan taxi requests):

| Trips / pairings | Synthetic (`scale/dense-window-*`) | Manhattan slice (real stops, OSRM durations) |
|---|---|---|
| 8 / 2 | — | OPTIMAL, 4 scheduled, 0.0 s |
| 10 / 4 | — | OPTIMAL, 9 scheduled, 0.1 s |
| 12 / 4 | OPTIMAL, 11 scheduled, 0.2 s | OPTIMAL, 11 scheduled, 0.4 s |
| 16 / 4 | OPTIMAL, 12 scheduled, 5.6 s | **FEASIBLE after 30 s → `OptimizerInternalError`** |
| 20 / 4 | **FEASIBLE after 30 s** | **FEASIBLE after 30 s and after 180 s** |
| 24 / 6 | **FEASIBLE after 30 s** | — |
| 40 / 8 | — | **FEASIBLE after 30 s and after 180 s** |
| 80 / 12 | — | **UNKNOWN after 30 s** |

Reading: the product never returns an unproven schedule (the contract), but the practical
envelope has two very different edges. Spread-out days are fine to ~75 trips / 12 pairings on
this machine and fall over between 75 and 100. **Dense same-window demand fails from about 16-20
trips on 4 vehicles**, which is inside the 20-45 trip range the pilot documentation calls the
working range. A 30 s → 180 s limit does not rescue the 20/4 real slice, so this is a search
hardness problem (near-identical windows, many feasible sequences per vehicle), not a time-limit
tuning problem. Memory at 500 trips (4.8 GB) shows the O(trips² × pairings) arc model itself is a
ceiling independent of the solver.

## 6. Generative and mutation results (F)

Six profiles: `small` (8/2), `medium` (20/4), `dense` (24/3, 5-15 min windows, 80% appointments),
`accessible` (18/4, 60% wheelchair trips, 25% accessible pairings, 90% dwell), `cross-compat`
(16/3, wheelchair vans serve both types), `flaky-roads` (14/3, 10% of locations unroutable). Every
generated request passes IV1-IV9 by construction (asserted). Default suite: 72 days pass the
oracle. Sweep (`-m benchmark`, 150 seeds per profile, 900 days): **900/900 days pass** (6 profiles × 150 seeds, 225 s wall, zero validator rejections, zero raises on valid input).
`PINNED_SEEDS` in `tests/corpus/test_generative.py` is the slot for any seed that ever fails; it
is empty because none has.

Mutations (`+1 passenger`, `+1 wheelchair`, `−1 min window`, `±1 min travel`, driver loses
qualifications, availability shifted, appointment moved, trip duplicated, vehicle removed,
pairing start moved) on `tiny`, `normal`, `wheelchair_heavy`, `pilot` and two generated days: 63
cases pass; the SO1 maximum only ever moved in the contract-allowed direction (tightening never
gained a trip, loosening never lost one).

## 7. Determinism and live Google Routes sampling

Determinism (`tests/corpus/test_determinism.py`): the tie-break torture day (8 identical trips,
4 identical pairings) 100 times → one fingerprint; three generated days in fresh child processes
under `PYTHONHASHSEED` 1, 4242 and 999983 → the in-process fingerprint; 72 shuffled row orders
(trips, vehicles, drivers, pairings all permuted) → identical SO1/SO2 objective; reversed and
shuffled prefetch order and a half-warm cache → identical fingerprint; every registry scenario
built twice from scratch → identical fingerprint. Shuffled row order is asserted on the objective
value, not the fingerprint, because the canonical request itself changes.

Live Google Routes (`-m live_provider`, 2026-09-05, six probes, ~90 billable elements, key never
printed): 50 m displacement → 167 s / 443 m (one-way streets, realistic); same-location pair →
0 s / 0 m; Union Station → Pearson → 1,952 s / 31.2 km; asymmetric one-way pair → 143 s forward vs
110 s back; a point in Lake Ontario → explicit `ROUTE_NOT_FOUND`, no fabricated estimate; the
`tiny` day through the optimizer and validator → 5/5 scheduled, valid.

## 8. Remaining untested areas

- **Two zero-duration trips at the same instant and location under an asymmetric provider**: the
  `(pickup, dropoff, trip_id)` route reconstruction still orders them by id; a provider that
  routes x→x' in 0 s but x'→x in >0 s could make a legal schedule fail verification. Not
  reachable with symmetric providers; not constructed against Google.
- **Persistence, audit, approval and export under corpus inputs**: the corpus drives
  `optimizer` / validator / explanations directly. The persistence path is exercised by the
  existing API, PostgreSQL `live_db` and shadow-pilot runner suites, not by every corpus day.
- **Google Routes rate-limit, quota-exhausted and mid-batch vendor-error paths**: mocked-transport
  tests exist in `test_production_travel.py`; the corpus only samples six live shapes.
- **Multi-day windows and DST transitions** in `operating_day_timezone`: all datetimes are
  normalised to UTC so the core is indifferent, but no corpus day crosses a DST boundary.
- **The CSV importer against benchmark-shaped inputs**: by design the adapters bypass the
  importer; importer robustness is covered only by its own fixture suite.
- **Large-scale ridesharing DARP instances (Chicago / NYC / DC, Zenodo 7986104)**: the archives
  are 7-zip and the travel matrix is HDF5; this machine has neither a 7-zip extractor nor `h5py`
  (a dependency decision, section 9). Not adapted.
- **Larger Cordeau instances** (a8-96, pr03, pr05, pr09) are parsed and adapted but not solved:
  they sit beyond the envelope measured in section 5.
- **Property-based shrinking**: the generator is seeded `random`, not Hypothesis; a failing seed is
  pinned whole rather than minimised automatically.
- **Frontend and connector layers** are outside this corpus entirely.

## 9. Product changes required

Implementation defects fixed on this branch (no contract change): the four in section 3.

Implementation-level follow-ups that need no contract change but were **not** made here because
they touch the solver model or provider boundary (protected paths under
`docs/DEVELOPMENT_WORKFLOW.md`) and change tie-breaking or cost, so they need an explicit go:

1. **Time-window arc pruning in the CP-SAT model**: an ordered between-arc a→b is impossible when
   b's pickup window ends before a's can start (and, once own legs are known, when a's earliest
   HC12-legal dropoff plus travel exceeds b's window end). Sound, removes roughly half the arcs on
   spread-out days, halves the Google elements requested, and shrinks the 4.8 GB model at 500
   trips. It may change which of several equally optimal schedules is chosen, so recorded proposal
   fingerprints (including the pilot live baseline) would need re-baselining.
2. **Reject malformed estimates at the provider boundary** (negative duration or distance) as
   `TravelTimeUnavailableError` instead of trusting them into the model.
3. **Run the HC13 precheck after the batch prefetch** (or prefetch own legs first) to stop paying
   one 1×1 element per `max_ride_minutes` trip.

Decisions that **do** touch the contract and are proposals only:

4. **Dense-window envelope** (section 5). Options, each a product/contract decision: (a) accept a
   proven-feasible but unproven-optimal schedule when the guard expires, returning the optimality
   gap in the proposal metadata (changes the SO1 "maximum" guarantee into "best found within
   budget, gap reported"); (b) an adaptive or operator-configurable time budget (V1 has no config
   surface); (c) multi-worker CP-SAT (loses the single-worker determinism that the fresh-process
   fingerprint contract relies on); (d) model strengthening beyond pruning (symmetry breaking
   across identical pairings). Evidence: 180 s does not rescue 20 real requests on 4 vehicles.
5. **Validator spec wording**: `docs/specs/independent-validator.md` now describes the
   reconstruction sort as `(scheduled_pickup_time, scheduled_dropoff_time, str(trip_id))`. This is
   an orchestration detail, not an HC/IV/SO change, but it edits an approved spec and is flagged
   for confirmation.
6. **Dependencies (stop-and-propose)**: `hypothesis` for property-based testing with automatic
   shrinking; `h5py` (plus a 7-zip extractor on the machine) to adapt the large-scale ridesharing
   DARP instances. Neither was added.

## 10. Dense-demand solver scalability stage (2026-09-06)

Approved scope: provably safe arc pruning and safe symmetry breaking only. HC1-HC13, IV1-IV9,
SO1/SO2, the guard (`MAX_SOLVE_SECONDS`), single-worker determinism and the OPTIMAL-only contract
are untouched. Every number below was measured on the same machine; BEFORE is the diagnostics-only
commit (`1d4cb5e`, run from a separate worktree) and AFTER is the reduced model.

### 10.1 Root cause, quantified

The CP-SAT model is one `AddCircuit` per pairing over its statically eligible candidates. For a
pairing with `n` candidates that is `n` assignment literals, `n` depot-out arcs, `n` depot-in or
closure arcs, and `n·(n−1)` between-arcs, each with a reified time constraint
`pickup_b >= dropoff_a + travel`. Model size is therefore O(trips² × pairings):

| Case | Trips × pairings | Eligible (trip, pairing) | Between-arcs | CP variables | CP constraints |
|---|---|---|---|---|---|
| dense 20/4 | 80 | 80 | 1,520 | 1,804 | 5,208 |
| Manhattan 16/4 | 64 | 60 | 844 | 1,060 | 3,024 |
| Manhattan 20/4 | 80 | 72 | 1,240 | 1,500 | 4,312 |
| spread 100/17 | 1,700 | 1,053 | 72,810 | 76,184 | 226,867 |
| spread 200/33 | 6,600 | 3,648 | 516,624 | 527,973 | 1,579,256 |

Between-arcs dominate (84% of variables at dense 20/4, 98% at spread 200). But size alone does not
explain the dense failures: Manhattan 16/4 is a 1,060-variable model that CP-SAT cannot close in
30 s, while Cordeau a6-60 (20,622 variables) closes in 13 s. The difference is the objective bound.
On a dense 15-minute window every candidate can precede almost every other (both orders of most
arc pairs remain time-feasible), so the number of distinct route orders per pairing is close to
`n!` restricted only by travel, and phase A's upper bound never tightens: the solver reports a
best bound of 18 for 16 trips (i.e. it has not even proven the trivial bound `Σ assign ≤ 16`) while
holding an 11-trip solution. Spread-out days are easy because time windows impose a near-total
order on the candidates of each pairing; the search space is then polynomial in practice.

Symmetry among pairings is *not* a factor in the measured hard cases: the synthetic dense
pairings start at different depots and the Manhattan fleet rows start at different stops, so no
two pairings are interchangeable. Trip-level symmetry is negligible too: each Manhattan slice
holds exactly one pair of identical requests.

### 10.2 Arc pruning rules (R0-R4) and their proofs

All bounds are derived only from constraints the model itself imposes on an assigned candidate
(HC6 pickup window, HC7 dropoff window, HC11 usable window, the HC12 band
`dropoff ∈ [pickup + dwell + own − 60, pickup + dwell + own + 60]`, and `dropoff ≥ pickup`), with
the same inward whole-second rounding the model uses (`_candidate_bounds` in `optimizer.py`).
For a candidate (t, p): `P_lo/P_hi` bound the pickup instant and `D_lo/D_hi` the dropoff instant
whenever `assign[t,p]` is true. Each rule removes only something that contradicts those bounds,
i.e. something no feasible solution of the unreduced model can use; the feasible set, and hence
both optima, are unchanged.

| Rule | Removes | Condition | Why it is safe |
|---|---|---|---|
| R0 | the assignment literal (t, p) | `P_lo > P_hi` or `D_lo > D_hi` | no whole-second instant satisfies the model's own bounds on that pairing; the literal could never be true. The trip still counts as "modeled" for exception reporting, so the result is byte-identical to the unreduced model where the solver would have found the same infeasibility |
| R1 | depot-out arc for (t, p) | `window_start + depot_out > P_hi` | the arc's constraint `pickup ≥ window_start + depot_out` contradicts `pickup ≤ P_hi` |
| R2 | depot-in arc for (t, p) | `D_lo + depot_in > window_end` | the arc's constraint `dropoff + depot_in ≤ window_end` contradicts `dropoff ≥ D_lo` |
| R3 | between-arc a → b on p | `D_lo(a) + travel(a,b) > P_hi(b)` | the arc's constraint `pickup_b ≥ dropoff_a + travel` with `dropoff_a ≥ D_lo(a)` and `pickup_b ≤ P_hi(b)` is contradictory. R3′ is the same test with `travel = 0` (travel is non-negative) and own legs unknown, used before any provider call so impossible orders are never requested |
| R4 | a candidate with no way in (no depot-out and no incoming arc) or, with an end location, no way out | fixpoint over the pairing | `AddCircuit` cannot visit a node without an incoming and an outgoing arc |

Removing an arc from `AddCircuit` is equivalent to fixing its literal false, so the model with
the arc absent has exactly the feasible set of the model with the arc present but unusable.
Boundary tests pin R0-R3 at threshold − 1, exact threshold and threshold + 1
(`tests/test_optimizer_reduction.py`); the corpus contract fixtures pin the same thresholds end to
end. Nothing about objective quality, geography, nearest neighbours or distance thresholds is used.

### 10.3 Symmetry breaking

Two pairings are interchangeable only when their **exact** contract-visible signature is equal
(`_pairing_signature`: vehicle type, seat capacity, wheelchair capacity, availability window, shift,
driver qualifications, qualified vehicle types, start location, end location — identifiers
excluded) **and** their resolved arc sets (own, depot-out, depot-in, between) are identical, so a
partial provider failure on one of them disables the symmetry. For a group p₀, p₁, … in request
order the clauses are `assign[t_i, p_j] ⇒ OR_{k<i} assign[t_k, p_{j−1}]`: the lowest-index trip on
p_j is strictly greater than on p_{j−1}, and a used p_j implies a used p_{j−1}.

Safety: any feasible solution can be permuted among a group's pairings so its trip sets are ordered
by smallest trip index (empty last); because every constraint and both objectives are identical on
interchangeable pairings, the permuted solution is feasible with the same SO1 count and SO2 lateness
and satisfies the clauses. An optimum therefore always survives; which of several equal optima is
returned may change (a tie-break effect only). Tests prove the group does **not** form when twins
differ by exactly one property: wheelchair capacity, seat capacity, driver qualification, qualified
vehicle types, availability (by one second), shift (by one second), vehicle type, start location,
end location, or a single resolved arc.

### 10.4 Model size, before and after

| Case | Arcs before | Arcs after | Pruned | CP constraints before → after | Assign vars before → after |
|---|---|---|---|---|---|
| dense 10/2 | 180 | 72 | 60.0% | 724 → 400 | 20 → 20 |
| dense 16/4 | 960 | 480 | 50.0% | 3,400 → 1,960 | 64 → 64 |
| dense 20/4 | 1,520 | 536 | 64.7% | 5,208 → 2,256 | 80 → 80 |
| dense 25/5 | 3,000 | 1,400 | 53.3% | 9,985 → 5,185 | 125 → 125 |
| dense 40/8 | 12,480 | 5,920 | 52.6% | 39,856 → 20,176 | 320 → 320 |
| spread 25 | 1,190 | 240 | 51.0%* | 4,190 → 999 | 71 → 41 |
| spread 50 | 9,648 | 3,144 | 53.3%* | 31,093 → 10,586 | 258 → 209 |
| spread 75 | 21,786 | 4,630 | 57.4%* | 69,516 → 16,265 | 486 → 333 |
| spread 100 | 72,810 | 17,839 | 58.6%* | 226,867 → 54,299 | 1,053 → 734 |
| spread 200 | 516,624 | 128,063 | 62.6%* | 1,579,256 → 333,243 | 3,648 → 2,583 |
| Cordeau a2-16 | 422 | 203 | 51.9% | 1,604 → 947 | 30 → 30 |
| Cordeau a4-32 | 3,602 | 1,724 | 52.1% | 12,040 → 6,466 | 122 → 122 |
| Cordeau a6-60 | 19,464 | 9,422 | 51.6% | 61,744 → 31,850 | 344 → 344 |
| Cordeau b4-40 | 6,240 | 3,024 | 51.5% | 20,328 → 10,800 | 160 → 160 |
| Cordeau pr02 | 9,580 | 5,001 | 47.8% | 30,926 → 17,323 | 220 → 220 |
| Cordeau pr07 | 4,764 | 2,406 | 49.5% | 15,700 → 8,696 | 140 → 140 |
| Manhattan 12/4 | 444 | 278 | 37.4% | 1,696 → 1,198 | 44 → 44 |
| Manhattan 16/4 | 844 | 594 | 29.6% | 3,024 → 2,274 | 60 → 60 |
| Manhattan 20/4 | 1,240 | 722 | 41.8% | 4,312 → 2,758 | 72 → 72 |
| Manhattan 40/8 | 9,640 | 5,603 | 41.9% | 31,056 → 18,945 | 280 → 280 |

`*` On spread days the "arcs considered" count itself falls (R0 removes candidates whose windows miss
a pairing, R4 removes stranded ones), so the pruning percentage is relative to the reduced
candidate set; relative to BEFORE, spread 200 kept 128,063 of 516,624 arcs (75% removed) and spread
100 kept 17,839 of 72,810 (76% removed). Travel lookups fall by the same proportion, which is the
billable-element saving against Google Routes.

### 10.5 Performance, before and after (same machine, single worker, 30 s guard)

| Case | Before: A + B | Status | After: A + B | Status | Objective / bound (A) |
|---|---|---|---|---|---|
| dense 10/2 | 0.014 + 0.008 s | OPTIMAL 5/10 | 0.024 + 0.009 s | OPTIMAL 5/10 | 5 / 5 |
| dense 16/4 | 3.59 + 0.38 s | OPTIMAL 12/16 | 3.54 + 0.38 s | OPTIMAL 12/16 | 12 / 12 |
| dense 20/4 (scale seed) | 0.30 + 0.19 s | OPTIMAL 12/20 | 0.30 + 0.19 s | OPTIMAL 12/20 | 12 / 12 |
| dense 25/5 | 30.0 s | FEASIBLE, guard | 30.0 s | FEASIBLE, guard | 15 / 25 |
| dense 40/8 | 30.0 s | FEASIBLE, guard | 30.0 s | FEASIBLE, guard | 22 / 41 |
| spread 25 | 0.043 + 0.026 s | OPTIMAL | 0.035 + 0.023 s | OPTIMAL | 17 / 17 |
| spread 50 | 1.02 + 3.92 s | OPTIMAL | 0.81 + 4.82 s | OPTIMAL | 49 / 49 |
| spread 75 | 3.24 + 9.03 s | OPTIMAL | 3.27 + 15.4 s | OPTIMAL | 63 / 63 |
| spread 100 | 30.0 s | FEASIBLE, guard | 30.0 s | FEASIBLE, guard | 99 / 99 (bound met, proof missing) |
| spread 200 | 3.6 s build + 30 s | UNKNOWN | 0.9 s build + 30 s | UNKNOWN | — |
| Cordeau a6-60 | 6.75 + 5.93 s | OPTIMAL | 7.84 + 6.31 s | OPTIMAL | 60 / 60 |
| Cordeau pr02 | 2.97 + 1.93 s | OPTIMAL | 2.82 + 1.77 s | OPTIMAL | 48 / 48 |
| Manhattan 12/4 | 0.16 + 0.22 s | OPTIMAL 11/12 | 0.16 + 0.22 s | OPTIMAL 11/12 | 11 / 11 |
| Manhattan 16/4 | 30.0 s | FEASIBLE, guard | 30.0 s | FEASIBLE, guard | 11 / 18 |
| Manhattan 20/4 | 30.0 s | FEASIBLE, guard | 30.0 s | FEASIBLE, guard | 11 / 22 |
| Manhattan 40/8 | 30.0 s | FEASIBLE, guard | 30.0 s | FEASIBLE, guard | 22 / 39 |

Reading: the reduction halves the model and cuts the build time of the largest case four-fold, and
every solvable case still solves with identical objective values, but **it does not change the
outcome of a single hard case**. Phase-A best objective and bound are the same before and after
on every failing case; phase-B (SO2) on the 75-trip spread day is even slower (9 s → 15 s, a
search-path effect on a different but equally optimal model). The hard cases fail because the
bound does not move, and pruning cannot supply a bound: on a dense window the surviving arcs still
admit both orders of most pairs.

### 10.6 Differential proof

`tests/corpus/test_differential.py` schedules every case twice in one process, unreduced (via the
test-only switch `_TEST_ONLY_DISABLE_MODEL_REDUCTION`) and reduced, and asserts equal status, SO1
count, SO2 lateness, validator verdict, per-trip explanation codes whenever the scheduled sets
coincide, and never-larger model size.

| Corpus | Cases | SO1 / SO2 / validator / explanations | Identical fingerprint | Equal objective, different tie-break | Unreduced timed out |
|---|---|---|---|---|---|
| A. contract + B. adversarial (registry, IV-valid) | 99 | all equal | 84 | 15 | 0 |
| F. generative (6 profiles × 12 seeds) | 72 | all equal | 44 | 28 | 0 |
| Mutation cases (6 bases) | 63 | all equal | 54 | 9 | 0 |
| **Default total** | **234** | **all equal** | **182** | **52** | **0** |
| C. Cordeau (10 instances) + D. Manhattan (3 slices) | 13 | all equal | 3 | 10 | 0 |

Every tie-break-only case is one with several equally optimal schedules (same-instant contention
fixtures, the tie-break torture day, the adversarial days, and generated days with idle capacity);
in each, both proposals are valid with identical SO1 and SO2 values. The Cordeau instances differ by tie-break in 10 of 10 cases because their full-day windows leave many equally optimal route orders; all three Manhattan slices are fingerprint-identical. Zero cases changed status,
objective value, validator verdict or explanation content; zero previously feasible schedules became
infeasible and zero infeasible ones became feasible. The reduction was also proven structurally
(section 10.2) and never accepted because it "seemed equivalent".

### 10.7 What would close the hard cases (diagnostic only, no product change)

The failing cases are a **bound-derivation** problem, and the diagnostic probe below (a
monkeypatched solver parameter in a scratch script, no product code) shows it is solvable exactly
and deterministically. `linearization_level=2` makes CP-SAT build the full LP relaxation of the
model with cuts, which is what gives phase A an upper bound; it is a static solver parameter, single
worker, deterministic, and changes neither the model nor the objective.

| Case (reduced model) | Single worker, default (control) | `linearization_level=2`, 1 worker | 8 workers (non-deterministic) | 8 workers + `linearization_level=2` |
|---|---|---|---|---|
| Manhattan 16/4 | FEASIBLE 11, bound 18 after 60 s | **OPTIMAL 11 in 11.0 s** | OPTIMAL 11 in 3.9 s | OPTIMAL 11 in 3.5 s |
| Manhattan 20/4 | FEASIBLE 11, bound 22 after 60 s | **OPTIMAL 11 in 26.4 s** | OPTIMAL 11 in 7.0 s | OPTIMAL 11 in 9.0 s |
| dense 25/5 | FEASIBLE 15, bound 25 after 60 s | **OPTIMAL 15 in 13.5 s** | OPTIMAL 15 in 12.2 s | OPTIMAL 15 in 9.7 s |

With `linearization_level=2` the representative Manhattan 20/4 case proves optimality inside the
documented 30 s guard on a single worker. This is not one of the two approved techniques (it is a
solver parameter, not a model reduction), so it is **not switched on** here; see section 10.11.
The full ladder under that setting is recorded below for the decision.

| Case (reduced model, `linearization_level=2`, 1 worker) | Solve A + B | Status | vs. default single worker |
|---|---|---|---|
| dense 10/2 | 0.015 + 0.007 s | OPTIMAL | same |
| dense 16/4 | 0.60 + 1.02 s | OPTIMAL | A 3.5 s → 0.6 s |
| dense 20/4 (scale seed) | 0.52 + 1.17 s | OPTIMAL | same order |
| dense 25/5 | 11.76 + 1.55 s | **OPTIMAL 15/25** | was FEASIBLE at the guard |
| dense 40/8 | 30 s | FEASIBLE 20, bound 40 | still fails |
| spread 25 | 0.016 + 0.017 s | OPTIMAL | same |
| spread 50 | 1.00 + 1.38 s | OPTIMAL | B 4.8 s → 1.4 s |
| spread 75 | 5.13 + 6.85 s | OPTIMAL | A 3.3 s → 5.1 s, B 15.4 s → 6.9 s |
| spread 100 | 30 s | FEASIBLE 94, bound 98 | still fails, but the bound now moves |
| spread 200 | 30 s | FEASIBLE 140, bound 179 | still fails (was UNKNOWN) |
| Cordeau a6-60 | 11.98 + 6.33 s | OPTIMAL | A 7.8 s → 12.0 s |
| Cordeau pr02 | 16.62 + 5.35 s | OPTIMAL | A 2.8 s → 16.6 s (the one clear regression) |
| Cordeau a2-16 / a4-32 / b4-40 / pr07 | ≤ 1.5 s each phase | OPTIMAL | same order |
| Manhattan 12/4 | 0.17 + 0.91 s | OPTIMAL | B 0.2 s → 0.9 s |
| Manhattan 16/4 | 11.13 + 0.12 s | **OPTIMAL 11/16** | was FEASIBLE at the guard |
| Manhattan 20/4 | 25.71 + 0.90 s | **OPTIMAL 11/20** | was FEASIBLE at the guard |
| Manhattan 40/8 | 30 s | FEASIBLE 20, bound 38 | still fails |

The setting trades bound strength for LP cost: it closes the 16-25 trip dense cases and keeps every
easy case inside the guard, but pr02 phase A grows from 2.8 s to 16.6 s and Manhattan 20/4 sits
at 26.6 s total, only 3.4 s under the guard on this machine. 40-trip dense windows and 100-trip
spread days stay out of reach on a single worker either way.

### 10.8 Fingerprints

`compute_proposal_fingerprint` hashes exactly four things: the fingerprint schema version, the
input fingerprint (canonical request), the objective-set identifier, and the canonical
`SchedulingResult` (assignments with their instants, and exceptions with their violation
messages). No solver or model internals, no arc counts, no ordering artefacts: assignments are
listed in request-pairing order and route order, exceptions in request-trip order. A purely
internal reduction can therefore change a fingerprint in exactly two ways, both of which are
changes to the proposal itself rather than artefacts: (1) a different one of several equally optimal
schedules is returned (a tie-break), or (2) the exception content differs. Case (2) does occur for
unroutable legs: an arc that R3′ proves impossible is no longer requested, so an unroutable pair
that could never have been used no longer contributes a `travel_estimate_unavailable` fact to a
trip's exception list. That is a more accurate proposal, and it is the only non-tie-break
fingerprint change the differential harness observed. Fingerprint semantics are correct as they
stand and need no change; recorded expected fingerprints for datasets with ties (or with unroutable
pairs) are expected to move when the solver changes and must be re-recorded deliberately, never
silently. The pilot live baseline (`65051327…`, recorded 2026-09-04 for the `pilot` dataset under
the previous solver) is therefore superseded by this stage and must be re-measured before it is
cited again. Re-measured 2026-09-07 at `d2a3c51` (docs/PILOT_READINESS.md, "Live Google Routes
verification v2 (2026-09-07)"): 21/2, SO2 2137 s, validator valid, fingerprint `507eaf90…`. The
`0f4f0f9` code returns the identical `507eaf90…` against the same-day live estimates, so this stage
did not move the pilot's live fingerprint after all; the movement from `65051327…` is Google's
routing data changing between the two dates.

### 10.9 Secondary hardenings

- **Negative travel estimates**: `TravelEstimate` now rejects a negative duration or distance at
  construction (a structural rule, like timezone-aware datetimes), and the Google client degrades an
  element with a negative `duration` or `distanceMeters` to an unavailable pair for that element
  only. No IV/HC change: a negative travel time has no meaning under the contract.
- **HC13 precheck after batch prefetch**: the own legs of ride-capped trips are prefetched in one
  batch before `check_trip_max_ride_time_feasibility` runs. Logically redundant (identical lookups,
  identical answers); it only removes one billable single-element request per ride-capped trip.
  `tests/corpus/test_determinism.py` now asserts zero cache misses.

### 10.10 Practical V1 envelope (measured, not extrapolated)

| Day shape | Proves optimal inside the 30 s guard | Does not |
|---|---|---|
| Spread-out (two demand bands, 15-45 min windows), synthetic | 75 trips / 12 pairings (3 + 15 s) | 100 / 17 (99 found, proof missing), 200 / 33 |
| Cordeau DARP shapes (full-day windows, tight inbound/outbound sides) | 60 requests / 6 vehicles (14 s), 48 / 5 (5 s) | not measured beyond 60 |
| One 15-minute window, synthetic | 16 / 4 (4 s), 20 / 4 (0.5 s, this seed) | 25 / 5, 40 / 8 |
| One 15-minute window, real Manhattan taxi demand | 12 / 4 (0.4 s) | 16 / 4, 20 / 4, 40 / 8 |

### 10.11 Next decision

Exact model reduction alone is **not sufficient** for dense demand: it halves the model on every
case and pays for itself in provider lookups, but it does not move a single hard case because the
difficulty is proving the SO1 upper bound, not model size. The measured options are:

1. **`linearization_level=2` (recommended first step)**: exact, deterministic, single worker, one
   parameter. Closes Manhattan 16/4 (11 s), Manhattan 20/4 (26 s) and dense 25/5 (13.5 s) inside
   the 30 s guard. It is a solver-parameter change on a protected path and shifts tie-breaks, so
   fingerprints of tie-heavy datasets and the pilot live baseline would be re-recorded; it needs an
   explicit go, and the ladder in 10.7 shows its cost on the easy cases.
2. **Multi-worker search**: faster still (3.5-9 s) but non-deterministic across runs, which the
   fresh-process fingerprint contract forbids; not recommended without a determinism redesign.
3. **FEASIBLE-vs-OPTIMAL / time-budget product semantics**: only needed if the cases beyond option 1
   (Manhattan 40/8, dense 40/8, spread 100+) must be served; that is a product decision and was not
   approved here.

## 11. Exact-solver configuration stage (2026-09-06)

Approved scope: choose and implement the smallest deterministic exact-solver configuration that
materially improves dense-demand performance while preserving correctness and avoiding
unacceptable regressions elsewhere. HC1-HC13, IV1-IV9, SO1/SO2, the guard (`MAX_SOLVE_SECONDS`),
single-worker determinism, the OPTIMAL-only contract and the model itself are untouched; no
time-budget, FEASIBLE-acceptance, optimality-gap, heuristic-fallback or solver-race semantics
were added. Every number below was measured on the same development machine (Apple M5, OR-Tools
9.15.6755, Python 3.12.14) on 2026-09-06; the machine carried a background load average of
about 3 from an unrelated file-provider process throughout, so absolute times are a few percent
pessimistic and comparable across the profiles, which ran back to back. Raw records (one JSON
line per case and profile, with fingerprints) were produced by a scratch harness that wrapped the
production `CpSolver` and changed only the named parameters; the shipped selector was then
re-measured with the committed code (the "P" column).

### 11.1 The configuration that was in production (before this stage)

`_solve` set three parameters explicitly and inherited everything else from OR-Tools 9.15:

| Parameter | Value | Explicit or default |
|---|---|---|
| `num_search_workers` | 1 | explicit |
| `random_seed` | 0 (`OPTIMIZER_RANDOM_SEED`) | explicit (OR-Tools default is 1) |
| `max_time_in_seconds` | 30.0 (`MAX_SOLVE_SECONDS`, both phases) | explicit (OR-Tools default is unbounded) |
| `linearization_level` | 1 | OR-Tools default, not stated |
| `cp_model_presolve` | true | OR-Tools default, not stated |
| `symmetry_level` | 2 | OR-Tools default, not stated |
| `search_branching` | `AUTOMATIC_SEARCH` | OR-Tools default, not stated |
| `cut_level`, `max_num_cuts`, `use_phase_saving`, `optimize_with_core`, `interleave_search`, `use_lns_only` | 1, 10000, true, false, false, false | OR-Tools defaults, not stated |

Because the production worker count was already 1, profile C ("`linearization_level=2` with the
existing worker configuration") is the same parameter set as profile B; it was still run as a
separate pass and serves as a whole-ladder determinism repeat (identical status, objectives and
fingerprints on all 27 cases, see 11.3).

### 11.2 Profiles benchmarked

| Profile | `linearization_level` | `num_search_workers` | Everything else |
|---|---|---|---|
| A, CURRENT | 1 (default) | 1 | seed 0, 30 s guard, OR-Tools defaults |
| B, LINEARIZED SINGLE WORKER | 2 | 1 | same |
| C, LINEARIZED CURRENT WORKERS | 2 | 1 (the current configuration) | same, identical to B |
| P, shipped | selected per request: 1 or 2 | 1 | same |

All profiles solve the identical model (same arc pruning R0-R4, same symmetry breaking, same
HC/SO transcription). 27 cases: synthetic dense 15-minute-window 12/4, 16/4, 20/4, 25/5, 40/8;
spread 25, 50, 60, 75, 100; Cordeau a2-16, b2-16, pr01 (easy), a3-36, a4-32, b4-40, pr07
(medium), a4-48, a5-50, b5-50, a6-60, pr02 (difficult), a8-96 (largest parsed); Manhattan
12/4, 16/4, 20/4, 40/8. Build time is model construction after travel prefetch; solve times are
phase A (SO1) + phase B (SO2); "obj / bound" is phase A's best objective and best bound;
fingerprints are the first twelve hex digits of `compute_proposal_fingerprint`.

### 11.3 Profile A / B / C matrix

| Case | Trips | Pairings | Build | A: solve A+B | A: status | A: obj/bound | B: solve A+B | B: status | B: obj/bound | B gap | C = B? | Scheduled A → B | Validator A / B | Fingerprint A | Fingerprint B |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dense 12/4 | 12 | 4 | 0.00 s | 0.02 + 0.02 s | OPTIMAL | 9 / 9 | 0.04 + 0.01 s | OPTIMAL | 9 / 9 | 0% | yes | 9 → 9 | valid / valid | 6c25bc7f1a1e | e2e83e2896c4 |
| dense 16/4 | 16 | 4 | 0.01 s | 3.44 + 0.35 s | OPTIMAL | 12 / 12 | 0.61 + 1.01 s | OPTIMAL | 12 / 12 | 0% | yes | 12 → 12 | valid / valid | ff33c0ec9b32 | 8ecdbd9616f3 |
| dense 20/4 | 20 | 4 | 0.01 s | 0.29 + 0.19 s | OPTIMAL | 12 / 12 | 0.53 + 1.13 s | OPTIMAL | 12 / 12 | 0% | yes | 12 → 12 | valid / valid | ee2099427697 | d70fca9c3c69 |
| dense 25/5 | 25 | 5 | 0.01 s | 30.00 s | **FEASIBLE (guard)** | 15 / 25 | 11.29 + 1.49 s | **OPTIMAL** | 15 / 15 | 0% | yes | — → 15 | — / valid | — | 4b7f990eecf4 |
| dense 40/8 | 40 | 8 | 0.06 s | 30.00 s | FEASIBLE (guard) | 22 / 41 | 30.03 s | FEASIBLE (guard) | 20 / 40 | 50% | yes | — → — | — / — | — | — |
| spread 25 | 25 | 4 | 0.00 s | 0.04 + 0.02 s | OPTIMAL | 17 / 17 | 0.02 + 0.02 s | OPTIMAL | 17 / 17 | 0% | yes | 17 → 17 | valid / valid | cdd1728eadcc | 7b4668a6375c |
| spread 50 | 50 | 8 | 0.03 s | 0.83 + 4.76 s | OPTIMAL | 49 / 49 | 1.00 + 1.37 s | OPTIMAL | 49 / 49 | 0% | yes | 49 → 49 | valid / valid | 495660bdcf59 | d9145a863f74 |
| spread 60 | 60 | 10 | 0.04 s | 3.07 + 11.68 s | OPTIMAL | 51 / 51 | 4.11 + 30.00 s | **A OPTIMAL, B FEASIBLE (guard)** | 51 / 51 | 0% | yes | 51 → — | valid / — | 8f142a73837f | — |
| spread 75 | 75 | 12 | 0.04 s | 3.31 + 15.82 s | OPTIMAL | 63 / 63 | 4.86 + 6.64 s | OPTIMAL | 63 / 63 | 0% | yes | 63 → 63 | valid / valid | 3fb967e9631b | 6ebd10a23c4e |
| spread 100 | 100 | 17 | 0.15 s | 30.00 s | FEASIBLE (guard) | 96 / 99 | 30.00 s | FEASIBLE (guard) | 94 / 98 | 4% | yes | — → — | — / — | — | — |
| cordeau a2-16 | 16 | 2 | 0.00 s | 0.08 + 0.07 s | OPTIMAL | 16 / 16 | 0.07 + 0.07 s | OPTIMAL | 16 / 16 | 0% | yes | 16 → 16 | valid / valid | ace47e50d9d7 | 2b9700ca2428 |
| cordeau b2-16 | 16 | 2 | 0.00 s | 0.09 + 0.09 s | OPTIMAL | 16 / 16 | 0.08 + 0.07 s | OPTIMAL | 16 / 16 | 0% | yes | 16 → 16 | valid / valid | 4ced11b1433c | 5067ad93de4e |
| cordeau pr01 | 24 | 3 | 0.01 s | 0.18 + 0.15 s | OPTIMAL | 24 / 24 | 0.22 + 0.15 s | OPTIMAL | 24 / 24 | 0% | yes | 24 → 24 | valid / valid | a55737b6df5c | 50d18ff89c77 |
| cordeau a3-36 | 36 | 3 | 0.01 s | 0.65 + 0.58 s | OPTIMAL | 34 / 34 | 0.66 + 0.64 s | OPTIMAL | 34 / 34 | 0% | yes | 34 → 34 | valid / valid | ad834fc78411 | 812750b11231 |
| cordeau a4-32 | 32 | 4 | 0.02 s | 0.84 + 0.89 s | OPTIMAL | 32 / 32 | 0.93 + 0.80 s | OPTIMAL | 32 / 32 | 0% | yes | 32 → 32 | valid / valid | 70d6a1cdfacb | 78fd24388d09 |
| cordeau b4-40 | 40 | 4 | 0.03 s | 1.04 + 0.95 s | OPTIMAL | 40 / 40 | 1.11 + 0.96 s | OPTIMAL | 40 / 40 | 0% | yes | 40 → 40 | valid / valid | 5bb52bd4adf6 | e5277b30faef |
| cordeau pr07 | 36 | 4 | 0.02 s | 0.81 + 0.71 s | OPTIMAL | 36 / 36 | 1.42 + 0.75 s | OPTIMAL | 36 / 36 | 0% | yes | 36 → 36 | valid / valid | 3d2c18829f02 | 4473e51824ff |
| cordeau a4-48 | 48 | 4 | 0.04 s | 2.11 + 1.70 s | OPTIMAL | 48 / 48 | 2.44 + 2.12 s | OPTIMAL | 48 / 48 | 0% | yes | 48 → 48 | valid / valid | 54a1a6c2e5e6 | d3e7bd7b9453 |
| cordeau a5-50 | 50 | 5 | 0.04 s | 2.58 + 1.94 s | OPTIMAL | 50 / 50 | 4.51 + 2.22 s | OPTIMAL | 50 / 50 | 0% | yes | 50 → 50 | valid / valid | 5d63ed001b8e | eb70fd2188bc |
| cordeau b5-50 | 50 | 5 | 0.04 s | 3.04 + 2.81 s | OPTIMAL | 49 / 49 | 3.32 + 2.81 s | OPTIMAL | 49 / 49 | 0% | yes | 49 → 49 | valid / valid | 3a2924dbba9f | 6d403d4d4fb0 |
| cordeau a6-60 | 60 | 6 | 0.08 s | 7.73 + 6.26 s | OPTIMAL | 60 / 60 | 11.43 + 5.98 s | OPTIMAL | 60 / 60 | 0% | yes | 60 → 60 | valid / valid | cf5ddb88f4b8 | f70ffdc4364f |
| cordeau pr02 | 48 | 5 | 0.04 s | 2.82 + 1.77 s | OPTIMAL | 48 / 48 | 15.78 + 5.05 s | OPTIMAL | 48 / 48 | 0% | yes | 48 → 48 | valid / valid | 1d2a146e5693 | 34a12e501478 |
| cordeau a8-96 | 96 | 8 | 0.23 s | 12.86 + 17.66 s | OPTIMAL | 96 / 96 | 30.00 s | **FEASIBLE (guard)** | 91 / 96 | 5% | yes | 96 → — | valid / — | d79a271bd8bb | — |
| manhattan 12/4 | 12 | 4 | 0.00 s | 0.15 + 0.22 s | OPTIMAL | 11 / 11 | 0.16 + 0.86 s | OPTIMAL | 11 / 11 | 0% | yes | 11 → 11 | valid / valid | 16d70dbea96c | cad343d40161 |
| manhattan 16/4 | 16 | 4 | 0.01 s | 30.00 s | **FEASIBLE (guard)** | 11 / 18 | 10.67 + 0.12 s | **OPTIMAL** | 11 / 11 | 0% | yes | — → 11 | — / valid | — | 2658eb968bcf |
| manhattan 20/4 | 20 | 4 | 0.01 s | 30.00 s | **FEASIBLE (guard)** | 11 / 22 | 24.62 + 0.89 s | **OPTIMAL** | 11 / 11 | 0% | yes | — → 11 | — / valid | — | f749abf791d1 |
| manhattan 40/8 | 40 | 8 | 0.04 s | 30.00 s | FEASIBLE (guard) | 22 / 39 | 30.00 s | FEASIBLE (guard) | 20 / 38 | 47% | yes | — → — | — / — | — | — |

Reading. Global `linearization_level=2` closes the three representative dense cases (dense 25/5
in 12.8 s, Manhattan 16/4 in 10.8 s, Manhattan 20/4 in 25.5 s) and on every case both profiles
close, the SO1 count, the SO2 lateness (phase-B objective, not shown) and the validator verdict
are identical; fingerprints differ on every such case because the LP-guided search lands on a
different one of several equally optimal schedules (section 11.7). But applied globally it
**breaks two cases that the current configuration proves**: spread 60 (phase A OPTIMAL in 4 s,
then the SO2 phase runs to the guard with the optimum found but unproven) and Cordeau a8-96
(96 requests on 8 vehicles, 91/96 at the guard), and it slows Cordeau pr02 (4.6 s → 20.8 s),
a6-60 (14 s → 17.4 s) and a5-50 (4.5 s → 6.7 s). Spread 60 is an ordinary spread-out day inside
the working range, so option 1 (global) fails its own acceptance criteria, and option 2 was
evaluated.

### 11.4 Structural selection: the evidence and the threshold

The property that separates the two populations is how many candidate pairs remain
order-feasible in **both** directions after reduction, `mutual_pair_ratio` = (unordered
candidate pairs {a, b} on one pairing with both a → b and b → a kept) / (all unordered
candidate pairs), summed over pairings. It is computed from the reduced arcs the model is built
from, so it is a pure function of the normalized request and the provider's estimates: known
before solving, identical on every run of the same problem, and independent of elapsed time,
partial solution quality or the guard.

| Case | Candidates | Unordered pairs | Mutual pairs | Ratio | Arcs / candidate | Selected | P: solve A+B | P: status | P: obj/bound | Scheduled | Validator | Fingerprint P | = A? | = B? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dense 12/4 | 48 | 264 | 12 | 0.0455 | 2.67 | STANDARD_EXACT | 0.04 + 0.02 s | OPTIMAL | 9 / 9 | 9/12 | valid | 6c25bc7f1a1e | yes | no |
| dense 16/4 | 64 | 480 | 132 | 0.2750 | 7.5 | DENSE_EXACT | 0.58 + 0.98 s | OPTIMAL | 12 / 12 | 12/16 | valid | 8ecdbd9616f3 | no | yes |
| dense 20/4 | 80 | 760 | 104 | 0.1368 | 6.7 | DENSE_EXACT | 0.51 + 1.13 s | OPTIMAL | 12 / 12 | 12/20 | valid | d70fca9c3c69 | no | yes |
| dense 25/5 | 125 | 1500 | 340 | 0.2267 | 11.2 | DENSE_EXACT | 11.34 + 1.50 s | **OPTIMAL** | 15 / 15 | 15/25 | valid | 4b7f990eecf4 | no | yes |
| dense 40/8 | 320 | 6240 | 1560 | 0.2500 | 18.5 | DENSE_EXACT | 30.00 s | FEASIBLE (guard) | 20 / 40 | —/40 | — | — | yes | yes |
| spread 25 | 41 | 206 | 2 | 0.0097 | 4.95 | STANDARD_EXACT | 0.04 + 0.02 s | OPTIMAL | 17 / 17 | 17/25 | valid | cdd1728eadcc | yes | no |
| spread 50 | 209 | 3145 | 12 | 0.0038 | 14.04 | STANDARD_EXACT | 0.80 + 4.75 s | OPTIMAL | 49 / 49 | 49/50 | valid | 495660bdcf59 | yes | no |
| spread 60 | 315 | 5455 | 14 | 0.0026 | 15.28 | STANDARD_EXACT | 3.05 + 11.42 s | OPTIMAL | 51 / 51 | 51/60 | valid | 8f142a73837f | yes | no |
| spread 75 | 333 | 5224 | 0 | 0.0000 | 13.33 | STANDARD_EXACT | 3.32 + 15.70 s | OPTIMAL | 63 / 63 | 63/75 | valid | 3fb967e9631b | yes | no |
| spread 100 | 734 | 19612 | 32 | 0.0016 | 21.9 | STANDARD_EXACT | 30.00 s | FEASIBLE (guard) | 96 / 99 | —/100 | — | — | yes | yes |
| cordeau a2-16 | 30 | 211 | 0 | 0.0000 | 6.77 | STANDARD_EXACT | 0.08 + 0.07 s | OPTIMAL | 16 / 16 | 16/16 | valid | ace47e50d9d7 | yes | no |
| cordeau b2-16 | 31 | 225 | 0 | 0.0000 | 6.97 | STANDARD_EXACT | 0.09 + 0.09 s | OPTIMAL | 16 / 16 | 16/16 | valid | 4ced11b1433c | yes | no |
| cordeau pr01 | 66 | 696 | 28 | 0.0402 | 10.97 | STANDARD_EXACT | 0.18 + 0.15 s | OPTIMAL | 24 / 24 | 24/24 | valid | a55737b6df5c | yes | no |
| cordeau a3-36 | 96 | 1500 | 0 | 0.0000 | 15.19 | STANDARD_EXACT | 0.67 + 0.58 s | OPTIMAL | 34 / 34 | 34/36 | valid | ad834fc78411 | yes | no |
| cordeau a4-32 | 122 | 1801 | 0 | 0.0000 | 14.13 | STANDARD_EXACT | 0.89 + 0.88 s | OPTIMAL | 32 / 32 | 32/32 | valid | 70d6a1cdfacb | yes | no |
| cordeau b4-40 | 160 | 3120 | 4 | 0.0013 | 18.9 | STANDARD_EXACT | 1.06 + 0.97 s | OPTIMAL | 40 / 40 | 40/40 | valid | 5bb52bd4adf6 | yes | no |
| cordeau pr07 | 140 | 2382 | 48 | 0.0202 | 17.19 | STANDARD_EXACT | 0.81 + 0.73 s | OPTIMAL | 36 / 36 | 36/36 | valid | 3d2c18829f02 | yes | no |
| cordeau a4-48 | 183 | 4125 | 0 | 0.0000 | 22.17 | STANDARD_EXACT | 2.18 + 1.72 s | OPTIMAL | 48 / 48 | 48/48 | valid | 54a1a6c2e5e6 | yes | no |
| cordeau a5-50 | 236 | 5481 | 5 | 0.0009 | 22.77 | STANDARD_EXACT | 2.70 + 1.95 s | OPTIMAL | 50 / 50 | 50/50 | valid | 5d63ed001b8e | yes | no |
| cordeau b5-50 | 226 | 5009 | 5 | 0.0010 | 21.37 | STANDARD_EXACT | 3.08 + 2.88 s | OPTIMAL | 49 / 49 | 49/50 | valid | 3a2924dbba9f | yes | no |
| cordeau a6-60 | 344 | 9732 | 0 | 0.0000 | 27.39 | STANDARD_EXACT | 7.83 + 6.37 s | OPTIMAL | 60 / 60 | 60/60 | valid | cf5ddb88f4b8 | yes | no |
| cordeau pr02 | 220 | 4790 | 222 | 0.0463 | 22.73 | STANDARD_EXACT | 2.84 + 1.79 s | OPTIMAL | 48 / 48 | 48/48 | valid | 1d2a146e5693 | yes | no |
| cordeau a8-96 | 683 | 29085 | 11 | 0.0004 | 41.49 | STANDARD_EXACT | 13.16 + 17.93 s | OPTIMAL | 96 / 96 | 96/96 | valid | d79a271bd8bb | yes | no |
| manhattan 12/4 | 44 | 222 | 102 | 0.4595 | 6.32 | DENSE_EXACT | 0.16 + 0.88 s | OPTIMAL | 11 / 11 | 11/12 | valid | cad343d40161 | no | yes |
| manhattan 16/4 | 60 | 422 | 230 | 0.5450 | 9.9 | DENSE_EXACT | 11.12 + 0.12 s | **OPTIMAL** | 11 / 11 | 11/16 | valid | 2658eb968bcf | no | yes |
| manhattan 20/4 | 72 | 620 | 234 | 0.3774 | 10.03 | DENSE_EXACT | 25.03 + 0.92 s | **OPTIMAL** | 11 / 11 | 11/20 | valid | f749abf791d1 | no | yes |
| manhattan 40/8 | 280 | 4820 | 2005 | 0.4160 | 20.01 | DENSE_EXACT | 30.01 s | FEASIBLE (guard) | 20 / 38 | —/40 | — | — | yes | yes |

The two populations do not overlap. Every case profile B rescues or is neutral on has a ratio
of **0.137 or more** (synthetic dense 16/4 0.275, 20/4 0.137, 25/5 0.227, 40/8 0.250; Manhattan
12/4 0.460, 16/4 0.545, 20/4 0.377, 40/8 0.416). Every case profile B slows or breaks has a
ratio of **0.047 or less** (pr02 0.046, pr01 0.040, pr07 0.020, a5-50 0.0009, a6-60 0.0, a8-96
0.0004, spread 60 0.003, every other spread case ≤ 0.010). The shipped threshold,
`DENSE_MUTUAL_PAIR_RATIO_THRESHOLD = 0.09`, is the midpoint of that gap (0.046 → 0.137); any
value in the gap classifies all 27 cases the same way, and a test pins the constant inside it.
The five sample datasets and the shadow day fall in or below the gap and stay on
STANDARD_EXACT, where each closes in well under a second: `tiny` 0.000, `stress` 0.004,
`shadow` 0.037, `normal` 0.044, `wheelchair_heavy` 0.059, `pilot` 0.070 (synthetic provider;
the live ratio for `pilot` depends on Google's estimates and is recorded with the live
baseline). `dense 12/4` (0.045) also stays on STANDARD_EXACT and closes in 0.06 s.

The shipped selector reproduces profile A on every STANDARD_EXACT case and profile B on every
DENSE_EXACT case, status, objectives and fingerprint alike (the last two columns), so the
benchmark matrix above is the complete description of what production now does.

### 11.5 What shipped

`dispatch_api.optimizer` now declares two explicit `SolverProfile` values and one selector:

| | `STANDARD_EXACT` | `DENSE_EXACT` |
|---|---|---|
| `linearization_level` | 1 (the previous inherited default, now stated) | 2 |
| `num_search_workers` | 1 | 1 |
| `random_seed` | 0 | 0 |
| `max_time_in_seconds` | 30.0, each phase | 30.0, each phase |
| Everything else | OR-Tools 9.15 defaults | OR-Tools 9.15 defaults |
| Selected when | `mutual_pair_ratio` < 0.09 | `mutual_pair_ratio` ≥ 0.09 |

`SolveDiagnostics` records `mutual_pair_ratio` and `solver_profile` for every solve (diagnostic
only, never part of the public result). No runtime fallback exists: one profile is chosen before
the first solve and both phases run under it; a non-OPTIMAL status under either profile still
raises `OptimizerInternalError` exactly as before. `tests/test_solver_profile.py` pins the
selection boundary from both sides, that the threshold sits inside the measured gap, that every
parameter above is in force at both solve calls for either profile, that the selection ignores
the time budget, and that the two profiles agree on SO1, SO2 and validity on ordered and dense
days. `tests/corpus/test_public_benchmarks.py` moves Manhattan 16/4 and 20/4 from the
beyond-envelope xfail list into the oracle-asserted list.

Not shipped, deliberately: a solver-profile field on `ScheduleMetadata`, the persisted
`proposals` row or `audit_events`. None of the existing version fields (`fingerprint_schema_version`,
`api_version`, `proposal_version`, `objective_set`) describes the solver configuration, and adding
one changes the public `GenerateScheduleResult` shape and the persistence schema (a migration).
That is a stop-and-propose item (section 11.9), not something this stage may do silently.

### 11.6 Dense demand, before and after

| Case | Before (default search) | After (structural profile) |
|---|---|---|
| synthetic dense 16/4 | OPTIMAL 12/16, 3.8 s | OPTIMAL 12/16, 1.6 s |
| synthetic dense 20/4 | OPTIMAL 12/20, 0.5 s | OPTIMAL 12/20, 1.6 s |
| synthetic dense 25/5 | **FEASIBLE 15, bound 25 at the guard → `OptimizerInternalError`** | **OPTIMAL 15/25, 12.8 s, validator valid** |
| synthetic dense 24/6 (`tests/corpus/test_scale.py`) | **FEASIBLE at the guard** | **OPTIMAL 13/24, 0.9 s, validator valid** |
| synthetic dense 40/8 | FEASIBLE 22, bound 41 at the guard | FEASIBLE 20, bound 40 at the guard (still fails) |
| Manhattan 12/4 | OPTIMAL 11/12, 0.4 s | OPTIMAL 11/12, 1.0 s |
| Manhattan 16/4 | **FEASIBLE 11, bound 18 at the guard** | **OPTIMAL 11/16, 11.2 s, validator valid** |
| Manhattan 20/4 | **FEASIBLE 11, bound 22 at the guard (also after 180 s)** | **OPTIMAL 11/20, 26.0 s, validator valid** |
| Manhattan 40/8 | FEASIBLE 22, bound 39 at the guard | FEASIBLE 20, bound 38 at the guard (still fails) |

Manhattan 20/4 sits at 26 s total on this machine, about 4 s under the guard, and is the least
comfortable case that now closes; a slower deployment machine would push it back out. 40 trips
in one 15-minute window on 8 vehicles remain out of reach for any single-worker exact
configuration measured here (the bound reaches 38-40 but the LP cannot close 20 → 38 in 30 s).

### 11.7 Regressions

No workload that closed under the previous configuration fails or changes objective under the
shipped selector; the shipped selector reproduces profile A's timings on every STANDARD_EXACT
case (the P column of 11.4 versus the A column of 11.3 agree within run-to-run noise). The
regressions that global `linearization_level=2` would have caused, and that the selector
avoids, are: spread 60 (SO2 phase 11.7 s → guard, proposal lost), Cordeau a8-96 (30.5 s → guard,
proposal lost), Cordeau pr02 (4.6 s → 20.8 s), a6-60 (14.0 s → 17.4 s), a5-50 (4.5 s → 6.7 s).
Within the DENSE_EXACT population the profile is slower on two small cases that were already
fast, dense 20/4 (0.5 s → 1.6 s, SO2 phase 0.19 s → 1.13 s) and Manhattan 12/4 (0.4 s → 1.0 s,
SO2 phase 0.22 s → 0.88 s): the LP is overhead a sub-second search does not need. Both remain
far inside the budget and are accepted as the price of the same profile closing 25/5, 16/4 and
20/4.

### 11.8 Tie-break contract and fingerprints

The question was whether the approved "deterministic tie-breaking" contract means (A)
deterministic within a fixed version and configuration, or (B) one canonical proposal that
must survive a change of mathematically equivalent solver implementation. The authoritative
sources say (A), explicitly:

- `docs/PROJECT_DECISIONS.md`, decision `deterministic-equal-optima`: "For identical input, model
  build, and dependency version, deterministic input and model order plus a single worker and
  fixed seed are sufficient; equal optima do not require a canonical secondary objective."
  Determinism is scoped to identical model build and dependency version; a canonical ordering
  among equal optima is declined by name.
- `docs/specs/application-services.md` §10: `compute_proposal_fingerprint` "proves the exact same
  schedule was produced from that exact input under the same objective semantics" and "the same
  request producing the same schedule ... always yields the same proposal fingerprint". It is a
  content-identity digest of the schedule that was produced; it makes no claim that a different
  implementation would produce the same schedule.
- `docs/specs/approval-workflow.md` §"What this means for approval": binding an approval to
  `(proposal_id, proposal_fingerprint)` proves "a human explicitly approved this exact,
  already-decided schedule"; it "does not prove that schedule remains reproducible".
- `docs/specs/simulation-comparison.md` §7 and decision `comparison-objective-preference`: SO1,
  then SO2, "OBJECTIVE_TIE otherwise. No other metric ... ever breaks the tie" — the contract has
  no total order over equally optimal schedules, by decision.
- Tests: `tests/test_optimizer.py::test_deterministic_result_for_identical_input` and
  `tests/corpus/test_determinism.py` assert equality of repeated runs, fresh processes and
  provider orderings **within one codebase**; no test pins a solved fingerprint across versions
  (the only pinned digests, `tests/test_canonical_fingerprint_regression.py`, hash a hand-built
  result to protect the canonicalization, not the solver).

The one plain-language statement, `docs/DESIGN_PARTNER_HANDOFF.md` ("The same day run twice
produces the same proposal, so anything you see can be reproduced"), is consistent with (A) when
both runs are on the same deployed version, which is the situation a design partner is in; it
does not promise identity across upgrades, and this stage does not change its wording. The
contract therefore requires (A) only, the current objective imposes no canonical total order and
was never meant to, and **proposal fingerprints may legitimately change across implementation
versions while every objective value stays identical**. That is exactly what the differential
harness observed for the model reduction (247 cases: 185 identical fingerprints, 62 tie-break
differences, zero objective, status, validator or explanation differences) and what the A → B
columns in 11.3 show for this stage: every DENSE_EXACT case's fingerprint differs from profile
A's, with identical SO1 count, SO2 lateness and validator verdict. No secondary objective or
tie-break layer was added; a canonical proposal identity across versions would be a new contract
decision, not a solver change. Recorded fingerprints for datasets with ties, including the pilot
live baseline, must be re-recorded deliberately after such a change and never overwritten.

### 11.9 Regression results

Run after the two commits of this stage (`9f8c7af`, `2166b7a`) with the shipped selector, back
to back in one detached chain on 2026-09-06:

| Suite | Command | Result |
|---|---|---|
| Ruff lint / format | `uv run ruff check .` / `uv run ruff format --check .` | clean |
| Strict mypy | `uv run mypy` | clean, 174 source files |
| Complete backend suite (HC/SO/IV, independent validator, explanations, services, API, persistence, connectors, overrides, approval, exports, shadow-pilot runner, contract corpus, adversarial days, 72 generative days, 63 mutations, determinism, provider failures, differential default) | `uv run pytest` | **1121 passed**, 1 skipped, 124 deselected (opt-in markers) |
| Corpus benchmark tier: 900-day generative sweep (6 profiles × 150 seeds), scale ladder, dense ladder, slow mutations | `uv run pytest tests/corpus -m benchmark` | **14 passed**, 3 xfailed (spread 100 FEASIBLE at the guard, 200 and 500 UNKNOWN, unchanged from section 5) |
| Optimizer benchmark tiers (5/2, 20/4, 60/10) and the 60/12 `stress` dataset ceiling | `uv run pytest tests/test_optimizer_benchmark.py tests/test_sample_data_stress.py -m benchmark` | **7 passed**, 25 s |
| Public benchmarks: 21 Cordeau instances parsed, 17 through the oracle, 3 hostile enrichments, Manhattan 8/2, 10/4, 12/4, **16/4, 20/4** through the oracle | `uv run pytest tests/corpus/test_public_benchmarks.py -m public_benchmark` | **46 passed**, 3 xfailed (Manhattan 40/8 at offsets 0 and 500, 80/12) |
| Differential proof, default corpus (unreduced vs reduced model) | `uv run pytest tests/corpus/test_differential.py` | **234 cases, all equal** on status, SO1, SO2, validator and explanations; 120 identical fingerprints, 114 equal-objective tie-break differences, 0 timeouts |
| Differential proof, Cordeau + Manhattan | `... -m public_benchmark` | **13 passed** |
| Frontend | `npm test` / `npm run typecheck` / `npm run lint` | 52/52 tests, `tsc` clean, ESLint clean |

Two readings. First, the dense ladder inside `-m benchmark` now proves every level:
12/4 (9 scheduled, 0.04 s), 16/4 (12, 1.7 s), 20/4 (12, 1.7 s) and **24/6 (13 scheduled, 0.9 s),
which was FEASIBLE at the guard in section 5**; its xfail branch is no longer taken. Second, the
differential harness's tie-break count rose from 52 to 114 of 234 without a single objective
difference: the harness's unreduced arm keeps every arc, so its `mutual_pair_ratio` is higher
than the reduced arm's and some small cases now solve under `DENSE_EXACT` unreduced and
`STANDARD_EXACT` reduced. The harness still proves what it exists to prove (reduction changes no
status, objective, validator verdict or explanation); the extra fingerprint movement is the
same equal-optimum tie-break effect described in 11.8, now with two exact search paths instead of
one. Opt-in suites needing external resources (`live_db` PostgreSQL, `live_provider` Google
Routes) were not run; the first is out of scope for a solver change, the second was blocked at
the time (docs/PILOT_READINESS.md, "Solver-configuration stages (2026-09-06)") and was run on
2026-09-07 — PASS, baseline v2 recorded there.

### 11.10 Practical V1 envelope (measured with the shipped selector, 30 s guard, this machine)

| Demand shape | Trips | Pairings | Ratio | Profile | Status | Time (build + A + B) |
|---|---|---|---|---|---|---|
| Spread, two demand bands, 15-45 min windows | 25 | 4 | 0.010 | STANDARD | OPTIMAL 17/25 | 0.06 s |
| Spread | 50 | 8 | 0.004 | STANDARD | OPTIMAL 49/50 | 5.6 s |
| Spread | 60 | 10 | 0.003 | STANDARD | OPTIMAL 51/60 | 14.5 s |
| Spread | 75 | 12 | 0.000 | STANDARD | OPTIMAL 63/75 | 19.1 s |
| Spread | 100 | 17 | 0.002 | STANDARD | **FEASIBLE 96, bound 99, guard** | — |
| Moderately constrained: sample `normal` (30-45 min windows, appointments) | 30 | 6 | 0.044 | STANDARD | OPTIMAL 30/30 | 0.3 s |
| Moderately constrained: sample `pilot` | 23 | 6 | 0.070 | STANDARD | OPTIMAL 22/23 | 0.15 s |
| Moderately constrained: sample `shadow` | 42 | 8 | 0.037 | STANDARD | OPTIMAL 39/42 | 1.5 s |
| Moderately constrained: sample `stress` | 60 | 12 | 0.004 | STANDARD | OPTIMAL 60/60 | 17.9 s |
| Full-day DARP windows, Cordeau a-class (Q=3, L=30) | 60 | 6 | 0.000 | STANDARD | OPTIMAL 60/60 | 14.3 s |
| Full-day DARP windows, Cordeau a8-96 | 96 | 8 | 0.000 | STANDARD | OPTIMAL 96/96 | 31.3 s |
| Full-day DARP windows, Cordeau pr02 | 48 | 5 | 0.046 | STANDARD | OPTIMAL 48/48 | 4.7 s |
| Dense, one 15-minute window, synthetic | 16 | 4 | 0.275 | DENSE | OPTIMAL 12/16 | 1.6 s |
| Dense, synthetic | 20 | 4 | 0.137 | DENSE | OPTIMAL 12/20 | 1.7 s |
| Dense, synthetic | 24 | 6 | — | DENSE | OPTIMAL 13/24 | 0.9 s |
| Dense, synthetic | 25 | 5 | 0.227 | DENSE | OPTIMAL 15/25 | 12.9 s |
| Dense, synthetic | 40 | 8 | 0.250 | DENSE | **FEASIBLE 20, bound 40, guard** | — |
| Dense, real Manhattan taxi demand, OSRM durations | 12 | 4 | 0.460 | DENSE | OPTIMAL 11/12 | 1.0 s |
| Dense, Manhattan | 16 | 4 | 0.545 | DENSE | OPTIMAL 11/16 | 11.3 s |
| Dense, Manhattan | 20 | 4 | 0.377 | DENSE | OPTIMAL 11/20 | 26.0 s |
| Dense, Manhattan | 40 | 8 | 0.416 | DENSE | **FEASIBLE 20, bound 38, guard** | — |

Reading: spread and moderately constrained demand closes to 75 trips / 12 pairings (and the
60/12 `stress` day) with a 100/17 spread day the first failure; full-day DARP windows close to 96
requests on 8 vehicles; dense same-window demand now closes to 25 trips on 5 pairings synthetic
and 20 on 4 from real taxi demand, with 40/8 the first failure in both. Density, not trip count,
sets the edge: a 96-request full-day instance proves optimal while 40 same-window requests do
not.

### 11.11 FEASIBLE-vs-OPTIMAL decision

Can the exact configuration cover a useful V1 operating envelope without changing product
semantics? **Yes.** The pilot documentation's 20-45 trip working range is covered for spread and
moderately constrained days (every sample dataset, spread to 75, the 42-trip shadow day) and,
after this stage, for dense same-window demand up to 20-25 trips on 4-5 vehicles, which is the
shape section 5 found failing at 16-20. The remaining failure envelope (40 same-window trips on
8 vehicles; 100 spread trips on 17 pairings; 80/12 Manhattan) lies outside the documented V1
working range, so no time-bounded FEASIBLE semantics, optimality-gap reporting or approximate
mode is needed now. Those remain future product decisions and nothing here pre-empts them.

## Appendix — generated catalogue and coverage

Generated by `uv run python -m sample_data.corpus.matrix` at the commit named at the top.
Public benchmark (C), real-demand (D) and scale (E) scenarios are built from downloaded or
generated inputs and appear in sections 4-5 rather than in the registry tables below. Persistence
and reproducibility rows: reproducibility is the `DETERMINISM` column; persistence is not a corpus
behaviour (section 8).

### Scenario catalogue (A. contract, B. adversarial)

| Scenario | Category | Trips | Pairings | Provenance | Challenges | Expected |
|---|---|---|---|---|---|---|
| `time/pickup_exactly_at_window_start` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC6, HC8, SO2 | scheduled = {t}; validator valid; every trip accounted; deterministic |
| `time/pickup_exactly_at_window_end` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC6, HC8 | scheduled = {t}; validator valid; every trip accounted; deterministic |
| `time/pickup_one_second_after_window_end` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC6, HC8 | unscheduled = {t}; t: no_feasible_pairing; validator valid; every trip accounted; deterministic |
| `time/dropoff_window_end_at_hc12_lower_edge` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC12, HC7, NUMERICAL | scheduled = {t}; validator valid; every trip accounted; deterministic |
| `time/dropoff_window_end_beyond_hc12_tolerance` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC12, HC7, NUMERICAL | unscheduled = {t}; t: no_feasible_pairing; validator valid; every trip accounted; deterministic |
| `time/dropoff_window_start_at_hc12_upper_edge` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC12, HC7, NUMERICAL | scheduled = {t}; validator valid; every trip accounted; deterministic |
| `time/dropoff_window_start_beyond_hc12_upper_edge` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC12, HC7, NUMERICAL | unscheduled = {t}; t: no_feasible_pairing; validator valid; every trip accounted; deterministic |
| `time/sub_minute_trip` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC12, NUMERICAL, SO2 | scheduled = {t}; lateness = 0s; validator valid; every trip accounted; deterministic |
| `time/zero_travel_identity_trip` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC12, NUMERICAL | scheduled = {t}; validator valid; every trip accounted; deterministic |
| `time/identity_trip_then_departure_with_equal_pickups` | A. contract fixture | 2 | 1 | DISPATCH_TEST_ONLY | HC12, HC9, NUMERICAL, TIE_BREAK | scheduled = {a-leave, z-stay}; validator valid; every trip accounted; deterministic |
| `time/dwell_longer_than_travel` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC12 | scheduled = {t}; validator valid; every trip accounted; deterministic |
| `time/very_long_leg_feasible` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC11, HC12 | scheduled = {t}; validator valid; every trip accounted; deterministic |
| `time/very_long_leg_past_shift_end` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC11, HC12 | unscheduled = {t}; t: no_feasible_pairing; validator valid; every trip accounted; deterministic |
| `time/shift_starts_exactly_when_departure_needed` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC8, NUMERICAL | scheduled = {t}; validator valid; every trip accounted; deterministic |
| `time/shift_starts_one_second_too_late` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC8, NUMERICAL | unscheduled = {t}; t: no_feasible_pairing; validator valid; every trip accounted; deterministic |
| `time/shift_ends_exactly_at_dropoff` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC11, HC12, NUMERICAL | scheduled = {t}; validator valid; every trip accounted; deterministic |
| `time/shift_ends_beyond_hc12_reach` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC11, HC12, NUMERICAL | unscheduled = {t}; t: no_feasible_pairing; validator valid; every trip accounted; deterministic |
| `time/end_location_return_exactly_at_shift_end` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC10, NUMERICAL | scheduled = {t}; validator valid; every trip accounted; deterministic |
| `time/end_location_return_one_second_late` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC10, HC12, NUMERICAL | unscheduled = {t}; t: no_feasible_pairing; validator valid; every trip accounted; deterministic |
| `time/end_location_makes_feasible_route_impossible` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC10 | unscheduled = {t}; t: no_feasible_pairing; validator valid; every trip accounted; deterministic |
| `time/chain_exact_fit` | A. contract fixture | 3 | 1 | DISPATCH_TEST_ONLY | HC12, HC7, HC9, NUMERICAL, SO1 | scheduled = {t1, t2, t3}; validator valid; every trip accounted; deterministic |
| `time/chain_broken_by_one_second` | A. contract fixture | 3 | 1 | DISPATCH_TEST_ONLY | HC12, HC7, HC9, NUMERICAL, SO1 | 2 <= scheduled <= 2; validator valid; every trip accounted; deterministic |
| `time/appointment_cluster_exact_lateness` | A. contract fixture | 3 | 1 | DISPATCH_TEST_ONLY | HC12, HC9, NUMERICAL, SO2 | scheduled = {t1, t2, t3}; lateness = 420s; validator valid; every trip accounted; deterministic |
| `capacity/exactly_full_seats` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC1 | scheduled = {t}; validator valid; every trip accounted; deterministic |
| `capacity/seats_exceeded_by_one` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC1 | unscheduled = {t}; t: insufficient_seat_capacity; validator valid; every trip accounted; deterministic |
| `capacity/exactly_full_wheelchair_capacity` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC2 | scheduled = {t}; validator valid; every trip accounted; deterministic |
| `capacity/wheelchair_capacity_exceeded_by_one` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC2 | unscheduled = {t}; t: insufficient_wheelchair_capacity; validator valid; every trip accounted; deterministic |
| `capacity/wheelchair_passengers_count_against_seats_too` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC1, HC2, IV2 | unscheduled = {t}; t: insufficient_seat_capacity; validator valid; every trip accounted; deterministic |
| `capacity/large_group_with_wheelchairs_fits` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC1, HC2 | scheduled = {t}; validator valid; every trip accounted; deterministic |
| `capacity/only_one_accessible_vehicle` | A. contract fixture | 2 | 3 | DISPATCH_TEST_ONLY | EXPLANATION, HC2, HC3, HC5, SO1 | 1 <= scheduled <= 1; all unscheduled: global_scheduling_contention; validator valid; every trip accounted; deterministic |
| `capacity/accessible_vehicle_but_driver_unqualified` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC5 | unscheduled = {t}; t: trip_qualification_unmet; validator valid; every trip accounted; deterministic |
| `capacity/zero_seat_vehicle` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC1, IV3 | unscheduled = {t}; t: insufficient_seat_capacity; validator valid; every trip accounted; deterministic |
| `capacity/huge_passenger_count` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC1, NUMERICAL | unscheduled = {t}; t: insufficient_seat_capacity; validator valid; every trip accounted; deterministic |
| `compat/correct_vehicle_wrong_driver` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC4 | unscheduled = {t}; t: no_qualified_driver_for_vehicle; validator valid; every trip accounted; deterministic |
| `compat/correct_driver_wrong_vehicle` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC2, HC3 | unscheduled = {t}; t: insufficient_wheelchair_capacity+no_compatible_vehicle; validator valid; every trip accounted; deterministic |
| `compat/multiple_compatible_pairings_only_one_time_feasible` | A. contract fixture | 1 | 2 | DISPATCH_TEST_ONLY | HC11, HC8 | scheduled = {t}; validator valid; every trip accounted; deterministic |
| `compat/specialized_vehicle_needed_by_three_trips_at_once` | A. contract fixture | 3 | 4 | DISPATCH_TEST_ONLY | EXPLANATION, HC2, HC3, SO1 | 1 <= scheduled <= 1; all unscheduled: global_scheduling_contention; validator valid; every trip accounted; deterministic |
| `compat/compatibility_leaves_exactly_one_feasible_assignment` | A. contract fixture | 2 | 2 | DISPATCH_TEST_ONLY | HC3, SO1 | scheduled = {busy, flex}; validator valid; every trip accounted; deterministic |
| `compat/identity_compatibility_blocks_ambulatory_on_wheelchair_van` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC3 | unscheduled = {t}; t: no_compatible_vehicle; validator valid; every trip accounted; deterministic |
| `compat/driver_qualified_for_no_vehicle_type` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC4 | unscheduled = {t}; t: no_qualified_driver_for_vehicle; validator valid; every trip accounted; deterministic |
| `contention/two_trips_one_pairing_same_instant` | A. contract fixture | 2 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC9, SO1, TIE_BREAK | 1 <= scheduled <= 1; all unscheduled: global_scheduling_contention; validator valid; every trip accounted; deterministic |
| `contention/ten_trips_two_pairings_same_instant` | A. contract fixture | 10 | 2 | DISPATCH_TEST_ONLY | DETERMINISM, EXPLANATION, SO1, TIE_BREAK | 2 <= scheduled <= 2; all unscheduled: global_scheduling_contention; validator valid; every trip accounted; deterministic |
| `contention/low_value_long_trip_blocks_two_short_trips` | A. contract fixture | 3 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC9, SO1 | scheduled = {short-1, short-2}; unscheduled = {long}; long: global_scheduling_contention; validator valid; every trip accounted; deterministic |
| `contention/dense_morning_rush` | A. contract fixture | 12 | 3 | DISPATCH_TEST_ONLY | EXPLANATION, HC10, HC8, HC9, SO1, SO2 | 3 <= scheduled <= ?; all unscheduled: global_scheduling_contention; validator valid; every trip accounted; deterministic |
| `contention/dense_afternoon_return_rush` | A. contract fixture | 12 | 3 | DISPATCH_TEST_ONLY | EXPLANATION, HC10, HC8, HC9, SO1, SO2 | 3 <= scheduled <= ?; all unscheduled: global_scheduling_contention; validator valid; every trip accounted; deterministic |
| `contention/simultaneous_wheelchair_demand_spike` | A. contract fixture | 6 | 6 | DISPATCH_TEST_ONLY | EXPLANATION, HC2, HC3, SO1 | 2 <= scheduled <= 2; all unscheduled: global_scheduling_contention; validator valid; every trip accounted; deterministic |
| `contention/individually_feasible_globally_infeasible` | A. contract fixture | 5 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, SO1 | 1 <= scheduled <= 1; all unscheduled: global_scheduling_contention; validator valid; every trip accounted; deterministic |
| `contention/tie_break_torture` | A. contract fixture | 8 | 4 | DISPATCH_TEST_ONLY | DETERMINISM, SO1, TIE_BREAK | 4 <= scheduled <= 4; all unscheduled: global_scheduling_contention; validator valid; every trip accounted; deterministic |
| `return/outbound_and_return_both_schedulable` | A. contract fixture | 2 | 1 | DISPATCH_TEST_ONLY | HC9, IV5, RETURN_TRIP | scheduled = {back, out}; validator valid; every trip accounted; deterministic |
| `return/outbound_possible_return_impossible` | A. contract fixture | 2 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC11, RETURN_TRIP | scheduled = {out}; unscheduled = {back}; back: no_feasible_pairing; validator valid; every trip accounted; deterministic |
| `return/return_competes_with_unrelated_trip` | A. contract fixture | 3 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, RETURN_TRIP, SO1 | 2 <= scheduled <= 2; all unscheduled: global_scheduling_contention; validator valid; every trip accounted; deterministic |
| `return/tight_appointment_followed_by_return` | A. contract fixture | 2 | 1 | DISPATCH_TEST_ONLY | RETURN_TRIP, SO2 | scheduled = {back, out}; lateness = 0s; validator valid; every trip accounted; deterministic |
| `return/linked_trips_geographically_far_apart` | A. contract fixture | 2 | 1 | DISPATCH_TEST_ONLY | HC9, RETURN_TRIP, SO1 | 1 <= scheduled <= 1; all unscheduled: global_scheduling_contention; validator valid; every trip accounted; deterministic |
| `start_end/first_pickup_next_to_start` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC8, NUMERICAL | scheduled = {t}; validator valid; every trip accounted; deterministic |
| `start_end/first_pickup_extremely_far_from_start` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC8 | unscheduled = {t}; t: no_feasible_pairing; validator valid; every trip accounted; deterministic |
| `start_end/twin_pairings_differ_only_in_start_position` | A. contract fixture | 1 | 2 | DISPATCH_TEST_ONLY | HC8 | scheduled = {t}; validator valid; every trip accounted; deterministic |
| `start_end/route_feasible_only_if_start_deadhead_ignored` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC11, HC8 | unscheduled = {t}; t: no_feasible_pairing; validator valid; every trip accounted; deterministic |
| `start_end/end_location_none_versus_far_end` | A. contract fixture | 1 | 2 | DISPATCH_TEST_ONLY | HC10 | scheduled = {t}; validator valid; every trip accounted; deterministic |
| `start_end/last_trip_must_leave_time_for_return` | A. contract fixture | 2 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC10, SO1 | scheduled = {t1}; unscheduled = {t2}; t2: no_feasible_pairing; validator valid; every trip accounted; deterministic |
| `iv/iv1_zero_passengers` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | IV1 | IV rejects: IV1 |
| `iv/iv2_wheelchair_exceeds_passengers` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | IV2 | IV rejects: IV2 |
| `iv/iv2_negative_wheelchair_count` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | IV2 | IV rejects: IV2 |
| `iv/iv3_negative_seat_capacity` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | IV3 | IV rejects: IV3 |
| `iv/iv3_negative_wheelchair_capacity` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | IV3 | IV rejects: IV3 |
| `iv/iv4_pickup_window_reversed` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | IV4 | IV rejects: IV4 |
| `iv/iv4_dropoff_window_reversed` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | IV4 | IV rejects: IV4 |
| `iv/iv4_vehicle_window_reversed` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | IV4 | IV rejects: IV4 |
| `iv/iv4_driver_shift_reversed` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | IV4 | IV rejects: IV4 |
| `iv/iv5_return_trip_is_self` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | IV5 | IV rejects: IV5 |
| `iv/iv5_return_trip_unknown` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | IV5 | IV rejects: IV5 |
| `iv/iv6_pairing_unknown_driver` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | IV6, IV7 | IV rejects: IV6, IV7 |
| `iv/iv6_pairing_unknown_vehicle` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | IV6 | IV rejects: IV6 |
| `iv/iv7_driver_in_two_pairings` | A. contract fixture | 1 | 2 | DISPATCH_TEST_ONLY | IV7 | IV rejects: IV7 |
| `iv/iv7_driver_in_no_pairing` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | IV7 | IV rejects: IV7 |
| `iv/iv7_vehicle_in_two_pairings` | A. contract fixture | 1 | 2 | DISPATCH_TEST_ONLY | IV7 | IV rejects: IV7 |
| `iv/iv8_missing_compatibility_entry` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | IV8 | IV rejects: IV8 |
| `iv/iv9_negative_dwell` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | IV9 | IV rejects: IV9 |
| `iv/duplicate_trip_ids` | A. contract fixture | 2 | 1 | DISPATCH_TEST_ONLY | ID_UNIQUENESS | IV rejects: ID_UNIQUENESS |
| `iv/duplicate_driver_ids` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | ID_UNIQUENESS | IV rejects: ID_UNIQUENESS |
| `iv/duplicate_vehicle_ids` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | ID_UNIQUENESS | IV rejects: ID_UNIQUENESS |
| `iv/multiple_invariants_at_once` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | IV1, IV2, IV5, IV9 | IV rejects: IV1, IV2, IV5, IV9 |
| `iv/disjoint_shift_and_availability_is_valid_input` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC11, IV4 | unscheduled = {t}; t: no_feasible_pairing; validator valid; every trip accounted; deterministic |
| `iv/no_pairings_at_all` | A. contract fixture | 1 | 0 | DISPATCH_TEST_ONLY | EXPLANATION, IV7 | unscheduled = {t}; validator valid; every trip accounted; deterministic |
| `iv/no_trips_at_all` | A. contract fixture | 0 | 1 | DISPATCH_TEST_ONLY | SO1 | 0 <= scheduled <= 0; validator valid; every trip accounted; deterministic |
| `provider/own_leg_unavailable` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC12, PROVIDER_FAILURE | unscheduled = {t}; t: travel_estimate_unavailable; validator valid; every trip accounted; deterministic |
| `provider/one_between_leg_unavailable_other_order_works` | A. contract fixture | 2 | 1 | DISPATCH_TEST_ONLY | HC9, PROVIDER_FAILURE | scheduled = {t1, t2}; validator valid; every trip accounted; deterministic |
| `provider/depot_leg_unavailable_loser_reports_contention` | A. contract fixture | 2 | 2 | DISPATCH_TEST_ONLY | EXPLANATION, PROVIDER_FAILURE, SO1 | 1 <= scheduled <= 1; all unscheduled: global_scheduling_contention; validator valid; every trip accounted; deterministic |
| `provider/entire_provider_unavailable` | A. contract fixture | 3 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, PROVIDER_FAILURE | unscheduled = {t1, t2, t3}; t1: travel_estimate_unavailable; t2: travel_estimate_unavailable; t3: travel_estimate_unavailable; validator valid; every trip accounted; deterministic |
| `provider/asymmetric_roads_cheap_direction` | A. contract fixture | 2 | 1 | DISPATCH_TEST_ONLY | HC9, NUMERICAL, PROVIDER_FAILURE | scheduled = {t1, t2}; validator valid; every trip accounted; deterministic |
| `provider/asymmetric_roads_expensive_direction` | A. contract fixture | 2 | 1 | DISPATCH_TEST_ONLY | HC9, NUMERICAL, PROVIDER_FAILURE, SO1 | 1 <= scheduled <= 1; all unscheduled: global_scheduling_contention; validator valid; every trip accounted; deterministic |
| `provider/three_identity_trips_same_location` | A. contract fixture | 3 | 1 | DISPATCH_TEST_ONLY | HC12, HC9, PROVIDER_FAILURE, TIE_BREAK | scheduled = {t0, t1, t2}; validator valid; every trip accounted; deterministic |
| `provider/one_second_leg` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC12, NUMERICAL | scheduled = {t}; validator valid; every trip accounted; deterministic |
| `provider/two_day_leg` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC11, NUMERICAL | unscheduled = {t}; t: no_feasible_pairing; validator valid; every trip accounted; deterministic |
| `numerical/max_ride_budget_minus_one` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC12, HC13, NUMERICAL | scheduled = {t}; validator valid; every trip accounted; deterministic |
| `numerical/max_ride_budget_exact` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC12, HC13, NUMERICAL | scheduled = {t}; validator valid; every trip accounted; deterministic |
| `numerical/max_ride_budget_plus_one` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC12, HC13, NUMERICAL | unscheduled = {t}; t: max_ride_time_infeasible; validator valid; every trip accounted; deterministic |
| `numerical/max_ride_with_dwell_exact` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC12, HC13, NUMERICAL | scheduled = {t}; validator valid; every trip accounted; deterministic |
| `numerical/max_ride_with_dwell_plus_one` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC12, HC13, NUMERICAL | unscheduled = {t}; t: max_ride_time_infeasible; validator valid; every trip accounted; deterministic |
| `numerical/max_ride_one_minute_identity_fits` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC13, NUMERICAL | scheduled = {t}; validator valid; every trip accounted; deterministic |
| `numerical/max_ride_zero_minutes` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC13, NUMERICAL | unscheduled = {t}; t: max_ride_time_infeasible; validator valid; every trip accounted; deterministic |
| `numerical/pickup_window_with_microseconds` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC6, NUMERICAL | scheduled = {t}; validator valid; every trip accounted; deterministic |
| `numerical/zero_width_window_at_half_second` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC6, NUMERICAL | unscheduled = {t}; t: no_feasible_pairing; validator valid; every trip accounted; deterministic |
| `numerical/shift_with_microseconds` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | EXPLANATION, HC11, HC8, NUMERICAL | unscheduled = {t}; t: no_feasible_pairing; validator valid; every trip accounted; deterministic |
| `numerical/dropoff_window_with_microseconds` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC7, NUMERICAL | scheduled = {t}; validator valid; every trip accounted; deterministic |
| `numerical/appointment_with_microseconds` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | NUMERICAL, SO2 | scheduled = {t}; lateness = 0s; validator valid; every trip accounted; deterministic |
| `numerical/so2_appointment_nominal_minus_60` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC12, NUMERICAL, SO2 | scheduled = {t}; lateness = 0s; validator valid; every trip accounted; deterministic |
| `numerical/so2_appointment_nominal_minus_61` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC12, NUMERICAL, SO2 | scheduled = {t}; lateness = 1s; validator valid; every trip accounted; deterministic |
| `numerical/so2_appointment_nominal_minus_600` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC12, NUMERICAL, SO2 | scheduled = {t}; lateness = 540s; validator valid; every trip accounted; deterministic |
| `numerical/so2_appointment_before_pickup` | A. contract fixture | 1 | 1 | DISPATCH_TEST_ONLY | HC12, NUMERICAL, SO2 | scheduled = {t}; lateness = 1140s; validator valid; every trip accounted; deterministic |
| `adversarial/accessible_rush` | B. adversarial synthetic day | 14 | 5 | SYNTHETIC | EXPLANATION, HC2, HC3, HC5, HC8, HC9, SO1, SO2 | 6 <= scheduled <= 14; all unscheduled: global_scheduling_contention; validator valid; every trip accounted; deterministic |
| `adversarial/morning_collapse` | B. adversarial synthetic day | 20 | 3 | SYNTHETIC | EXPLANATION, HC10, HC11, HC8, HC9, RETURN_TRIP, SO1, SO2 | 6 <= scheduled <= ?; all unscheduled: global_scheduling_contention; validator valid; every trip accounted; deterministic |
| `adversarial/fragile_optimum` | B. adversarial synthetic day | 4 | 2 | SYNTHETIC | HC12, HC7, HC9, NUMERICAL, SO1 | 4 <= scheduled <= 4; validator valid; every trip accounted; deterministic |
| `adversarial/fragile_optimum_shifted_one_minute` | B. adversarial synthetic day | 4 | 2 | SYNTHETIC | HC12, HC7, HC9, NUMERICAL, SO1 | 3 <= scheduled <= 4; validator valid; every trip accounted; deterministic |
| `adversarial/accessibility_bottleneck` | B. adversarial synthetic day | 16 | 5 | SYNTHETIC | EXPLANATION, HC1, HC2, HC3, HC9, SO1 | 6 <= scheduled <= ?; all unscheduled: global_scheduling_contention; validator valid; every trip accounted; deterministic |
| `adversarial/split_shift_gap` | B. adversarial synthetic day | 6 | 2 | SYNTHETIC | EXPLANATION, HC11, HC8, SO1 | 1 <= scheduled <= 3; validator valid; every trip accounted; deterministic |
| `adversarial/end_of_day_crunch` | B. adversarial synthetic day | 9 | 3 | SYNTHETIC | EXPLANATION, HC10, HC8, HC9, SO1 | 3 <= scheduled <= 8; t8: no_feasible_pairing; validator valid; every trip accounted; deterministic |
| `adversarial/cross_compat_squeeze` | B. adversarial synthetic day | 8 | 2 | SYNTHETIC | HC2, HC3, SO1 | 8 <= scheduled <= 8; validator valid; every trip accounted; deterministic |
| `adversarial/dwell_heavy_day` | B. adversarial synthetic day | 12 | 2 | SYNTHETIC | HC12, HC13, HC9, SO1 | 10 <= scheduled <= 12; validator valid; every trip accounted; deterministic |
| `adversarial/appointment_pileup` | B. adversarial synthetic day | 12 | 3 | SYNTHETIC | HC9, SO1, SO2 | 12 <= scheduled <= 12; validator valid; every trip accounted; deterministic |
| `adversarial/provider_partial_outage_day` | B. adversarial synthetic day | 12 | 3 | SYNTHETIC | EXPLANATION, PROVIDER_FAILURE, SO1 | unscheduled = {t03, t08}; 10 <= scheduled <= 10; t03: travel_estimate_unavailable; t08: travel_estimate_unavailable; validator valid; every trip accounted; deterministic |
| `adversarial/everything_at_once` | B. adversarial synthetic day | 20 | 4 | SYNTHETIC | EXPLANATION, HC10, HC11, HC13, HC2, HC3, HC5, HC7, HC8, PROVIDER_FAILURE, RETURN_TRIP, SO1, SO2 | 8 <= scheduled <= ?; t11: travel_estimate_unavailable; validator valid; every trip accounted; deterministic |

### Generative profiles (F), seed 0 shown

| Scenario | Category | Trips | Pairings | Provenance | Challenges | Expected |
|---|---|---|---|---|---|---|
| `generative/small/seed-0` | F. generative (seeded random) | 8 | 2 | SYNTHETIC | DETERMINISM, HC1, HC10, HC11, HC12, HC13, HC2, HC3, HC4, HC5, HC6, HC7, HC8, HC9, SO1, SO2 | validator valid; every trip accounted; deterministic |
| `generative/medium/seed-0` | F. generative (seeded random) | 20 | 4 | SYNTHETIC | DETERMINISM, HC1, HC10, HC11, HC12, HC13, HC2, HC3, HC4, HC5, HC6, HC7, HC8, HC9, SO1, SO2 | validator valid; every trip accounted; deterministic |
| `generative/dense/seed-0` | F. generative (seeded random) | 24 | 3 | SYNTHETIC | DETERMINISM, HC1, HC10, HC11, HC12, HC13, HC2, HC3, HC4, HC5, HC6, HC7, HC8, HC9, SO1, SO2 | validator valid; every trip accounted; deterministic |
| `generative/accessible/seed-0` | F. generative (seeded random) | 18 | 4 | SYNTHETIC | DETERMINISM, HC1, HC10, HC11, HC12, HC13, HC2, HC3, HC4, HC5, HC6, HC7, HC8, HC9, SO1, SO2 | validator valid; every trip accounted; deterministic |
| `generative/cross-compat/seed-0` | F. generative (seeded random) | 16 | 3 | SYNTHETIC | DETERMINISM, HC1, HC10, HC11, HC12, HC13, HC2, HC3, HC4, HC5, HC6, HC7, HC8, HC9, SO1, SO2 | validator valid; every trip accounted; deterministic |
| `generative/flaky-roads/seed-0` | F. generative (seeded random) | 14 | 3 | SYNTHETIC | DETERMINISM, HC1, HC10, HC11, HC12, HC13, HC2, HC3, HC4, HC5, HC6, HC7, HC8, HC9, PROVIDER_FAILURE, SO1, SO2 | validator valid; every trip accounted; deterministic |

### Behaviour coverage (scenario counts by category)

| Behaviour | A. contract fixture | B. adversarial synthetic day | F. generative (seeded random) | Total |
|---|---|---|---|---|
| IV1 | 2 | 0 | 0 | 2 |
| IV2 | 4 | 0 | 0 | 4 |
| IV3 | 3 | 0 | 0 | 3 |
| IV4 | 5 | 0 | 0 | 5 |
| IV5 | 4 | 0 | 0 | 4 |
| IV6 | 2 | 0 | 0 | 2 |
| IV7 | 5 | 0 | 0 | 5 |
| IV8 | 1 | 0 | 0 | 1 |
| IV9 | 2 | 0 | 0 | 2 |
| ID_UNIQUENESS | 3 | 0 | 0 | 3 |
| HC1 | 6 | 1 | 6 | 13 |
| HC2 | 8 | 4 | 6 | 18 |
| HC3 | 6 | 4 | 6 | 16 |
| HC4 | 2 | 0 | 6 | 8 |
| HC5 | 2 | 2 | 6 | 10 |
| HC6 | 5 | 0 | 6 | 11 |
| HC7 | 7 | 3 | 6 | 16 |
| HC8 | 13 | 5 | 6 | 24 |
| HC9 | 14 | 8 | 6 | 28 |
| HC10 | 7 | 3 | 6 | 16 |
| HC11 | 10 | 3 | 6 | 19 |
| HC12 | 28 | 3 | 6 | 37 |
| HC13 | 7 | 2 | 6 | 15 |
| SO1 | 19 | 12 | 6 | 37 |
| SO2 | 11 | 4 | 6 | 21 |
| PROVIDER_FAILURE | 7 | 2 | 1 | 10 |
| DETERMINISM | 2 | 0 | 6 | 8 |
| TIE_BREAK | 5 | 0 | 0 | 5 |
| RETURN_TRIP | 5 | 2 | 0 | 7 |
| NUMERICAL | 38 | 2 | 0 | 40 |
| EXPLANATION | 40 | 7 | 0 | 47 |
| MUTATION | 0 | 0 | 0 | 0 **(none)** |

The `MUTATION` row counts registry scenarios only; the 63 default and 10 benchmark mutation
cases in `tests/corpus/test_mutation.py` are built at test time from the representative and
generated days (section 6) and are not registry entries.

Totals: 121 registry scenarios (109 contract, 12 adversarial), 6 generative profiles.
Field-origin tags across the registry: DISPATCH_TEST_ONLY=3052, SYNTHETIC=336
