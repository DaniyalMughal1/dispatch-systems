# Dispatch Systems — Stress Test Matrix

The validation corpus exists to break the scheduler before a customer does. This document is
the authoritative record of what has been challenged, how, with what data, and what was found.
Section 10 records the dense-demand solver scalability stage (2026-09-06). It is regenerated in part (`cd apps/api && uv run python -m sample_data.corpus.matrix` prints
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
cited again.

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
