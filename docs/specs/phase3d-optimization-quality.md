# Phase 3D — Optimization Quality & Closeout Slice

## Status

**Proposed. Not approved. Nothing in this file authorizes implementation.**

This is the `docs/BUILD_PLAN.md` `optimization-quality` checklist item: benchmark the solver
and close out Phase 3D without changing feasibility semantics. It does **not** add SO3 or any
other objective. It does not touch HC1-HC13, `evaluate_pairing_sequence`, fixed pairings, or
public domain models.

## 1. Inventory — implemented SO1/SO2 behavior

From `apps/api/src/dispatch_api/optimizer.py` as committed:

- `schedule(request, travel_time_provider)` is the sole public entry point. Input is trusted
  pre-validated (`validate_scheduling_request` already ran).
- Pre-solve pruning: `check_trip_max_ride_time_feasibility` (HC13) once per trip, then
  HC1/HC2/HC3/HC4/HC5 once per surviving (trip, pairing) pair — both call the real
  `dispatch_api.constraints` functions directly, no duplicated logic.
- Travel-time precomputation (`_precompute_travel_arcs`) resolves each candidate's own
  pickup→dropoff leg, depot-out/depot-in legs, and all-pairs between-trip legs via
  `resolve_travel_estimate`, caching the own-leg per trip and translating
  `TravelTimeUnavailableError` into `TRAVEL_ESTIMATE_UNAVAILABLE` per arc.
- CP-SAT model (`_solve`): continuous integer time (epoch seconds); one `AddCircuit` per pairing
  with a `pairing_used` boolean tied to the depot self-loop so an unused pairing is representable;
  `dropoff_time` bounded to `[nominal-HC12_TOLERANCE_SECONDS, nominal+HC12_TOLERANCE_SECONDS]`
  rather than fixed, so a legal HC12 drift can satisfy a narrow HC7 window; HC7/HC11 reified per
  (trip, pairing) candidate.
- Two-phase lexicographic solve: phase A maximizes `sum(assign)` (SO1); phase B adds
  `sum(assign) == max_scheduled_count` as a hard constraint, then minimizes total
  `max(0, dropoff_time - appointment_time)` (SO2) via `_build_lateness_terms`. Trips without
  `appointment_time` never enter the SO2 objective.
- `num_search_workers=1`, fixed `random_seed=OPTIMIZER_RANDOM_SEED`,
  `max_time_in_seconds=MAX_SOLVE_SECONDS` (30.0, module constant, undocumented as
  operator-configurable). A non-`OPTIMAL` status on **either** phase raises
  `OptimizerInternalError` — never a partial/best-effort result.
- Every solved sequence is rebuilt into real `Trip`/`Assignment` pairs and re-verified by the real
  `evaluate_pairing_sequence` before being trusted; a verification mismatch also raises
  `OptimizerInternalError`.
- Result assembly iterates `request.pairings` then `request.trips` order (never dict/set order)
  for determinism; unscheduled trips become `SchedulingException` with the real collected
  violation, or `RESOURCE_CONTENTION` as a free-text fallback when a trip was statically eligible
  but lost in the optimal solution.

## 2. Inventory — current test coverage

`apps/api/tests/test_optimizer.py`, 30 tests, all passing (149 total in the suite):

- **Spec-required (Slice 1), 13 tests**: single-trip scheduled/unscheduled (both the HC13-precheck
  and HC1-5-static-exclusion paths), all-feasible-scheduled, max-count-under-contention, no
  double-assignment across pairings, an eligible-but-unused pairing, no driver/vehicle overlap,
  determinism.
- **HC-specific exclusion cases, 11 tests**: HC1-HC5 (one each, asserting the real violation
  reason propagates into `NO_STATICALLY_ELIGIBLE_PAIRING`'s message), HC7/HC8/HC9/HC10/HC11 (one
  each, asserting `RESOURCE_CONTENTION`).
- **Empty/unused-pairing correction cases, 3 tests**: empty trip list, all trips infeasible,
  multiple pairings with some left unused.
- **Verification-finding cases, 3 tests**: `TRAVEL_ESTIMATE_UNAVAILABLE`, the
  `RESOURCE_CONTENTION` vs. `NO_STATICALLY_ELIGIBLE_PAIRING` distinction, the bounded HC12
  drift-tolerance fix.
- **SO2 (Slice 2), 4 tests**: lateness minimized among SO1-tied schedules, SO1 never traded away
  for lower lateness, a trip without `appointment_time` doesn't distort scheduling, determinism
  with SO2 active.

**Not exercised by any current test**: the `status != cp_model.OPTIMAL` branch in either phase,
and the post-solve `evaluate_pairing_sequence` mismatch branch. Both are structurally
type-checked and reviewed but never actually triggered at runtime — see gap 2 below. All fixtures
so far are 1-3 trips on 1-3 pairings; nothing exercises a problem size close to a representative
operator day.

## 3. Concrete Phase 3 completion gaps

1. **No benchmark suite exists.** Nothing measures solve time as trip/pairing count grows. The
   `_precompute_travel_arcs`/`_build_pairing_circuits` all-pairs between-arc construction is
   O(trips²) per pairing, and `_solve` runs CP-SAT twice per `schedule()` call — neither cost has
   ever been measured beyond toy fixtures.
2. **The `OptimizerInternalError` invariant-failure paths are untested at runtime.** A non-OPTIMAL
   solve status and a post-solve verification mismatch are both `raise`d but never actually
   triggered by any existing test — `docs/BUILD_PLAN.md`'s Phase 3D closeout criterion
   ("invariant-failure handling ... accepted") isn't yet demonstrated, only reviewed.
3. **No documented solve-time/optimality acceptance criteria.** `MAX_SOLVE_SECONDS=30.0` is an
   undocumented hang-guard constant, not a measured, approved ceiling tied to a representative
   problem size.
4. **No representative-scale test scenario.** Every existing fixture is small enough to be
   solved instantly; nothing currently proves the two-phase, all-pairs-arc design scales to a
   real single-day operator problem.

This spec addresses gaps 1, 3, and 4 directly, and gap 2 via decision D4 below.

## 4. Scope

- Add a benchmark suite that builds representative synthetic `SchedulingRequest` fixtures at
  defined size tiers (section 5), runs `schedule()` against each, and asserts the acceptance
  criteria in section 6.
- Document the measured acceptance criteria (numbers filled in from the first real run).
- Close the invariant-failure test gap per decision D4.
- No change to SO1/SO2 objective logic, HC1-HC13, `evaluate_pairing_sequence`, fixed pairings, or
  any public domain model.

## 5. Representative benchmark tiers (proposed — approve or replace)

All tiers use synthetic, clearly-labelled development data (`FakeTravelTimeProvider`, reused
unmodified, already documented "NOT for production use") and a fixed seed for reproducible
generation — never presented as real operator data, per CLAUDE.md §13.

| Tier | Trips | Pairings | Rationale |
|------|-------|----------|-----------|
| small | 5 | 2 | Sanity/regression floor — must be near-instant. |
| medium | 20 | 4 | A plausible small operator's single-shift volume. |
| large | 60 | 10 | A busier single-day load across a modest fleet. |

These counts are a proposal, not a measured target from a pilot operator — `docs/PRODUCT.md` does
not yet define real fleet-size numbers. **Approval needed if these tiers are wrong for the actual
target customer scale (D2).**

## 6. Solve-time / optimality acceptance criteria (proposed framing)

- **Optimality (hard gate, every tier):** both phase A and phase B must report `OPTIMAL`. If any
  tier ever raises `OptimizerInternalError`, that is a benchmark failure, not an accepted result.
- **Solve time (ceiling with headroom, every tier):** total wall-clock time for one `schedule()`
  call must stay under a documented per-tier ceiling set with margin below `MAX_SOLVE_SECONDS`
  (30s), so a real slowdown is caught before it ever approaches the hang guard. Exact per-tier
  ceiling numbers are filled in from the first real measurement post-implementation and recorded
  in `docs/ARCHITECTURE.md`'s decision log in a small follow-up documentation commit — not
  invented ahead of time. **Approval needed on this framing (D3).**
- **If the large tier cannot meet `OPTIMAL` within a safe margin of `MAX_SOLVE_SECONDS`:** that is
  a feasibility-semantics finding, not something this spec pre-authorizes fixing. It gets reported
  back for a separate decision (raise the guard, shrink the tier, or revisit the O(trips²) arc
  construction) — out of scope here (D5).

## 7. Preserved invariants (non-negotiable, unchanged by this slice)

- HC1-HC13 and `evaluate_pairing_sequence` semantics are untouched.
- `DriverVehiclePairing` values remain fixed input; the solver never creates or scores pairings.
- Determinism is preserved: single worker, fixed seed, canonical request-list iteration order.
- Post-solve `evaluate_pairing_sequence` verification remains the authority; nothing in this slice
  weakens or bypasses it.
- No SO3 or other new objective is added. No public domain model changes. No application
  service, API, connector, or agent/MCP surface is touched.

## 8. Decisions requiring approval

- **D1 — Scope confirmation:** this slice is benchmarking + acceptance-criteria documentation +
  closing the invariant-failure test gap only. It closes the `optimization-quality` build-plan
  item's benchmarking bullet, but does **not** add SO3 and does not itself close all of Phase 3D
  (explanations/independent-validator/sample-datasets remain separate later stages).
- **D2 — Benchmark tiers:** approve the small/medium/large trip-and-pairing counts in section 5,
  or supply different ones reflecting real target operator scale.
- **D3 — Acceptance-criteria framing:** approve "always OPTIMAL, plus a documented per-tier
  solve-time ceiling with headroom below `MAX_SOLVE_SECONDS`, numbers filled in after the first
  real measurement" as described in section 6.
- **D4 — Invariant-failure test seam:** to deterministically exercise the untested
  `OptimizerInternalError` (non-OPTIMAL) branch, `_solve` needs an injectable solver time limit
  (e.g., a private, non-public keyword argument on an internal helper, never added to `schedule`'s
  public signature) so a test can force an artificially tiny time budget against a problem sized
  to not resolve within it. This touches code adjacent to the public entry point and needs an
  explicit yes/no rather than being added silently. If declined, that branch stays
  reviewed-but-unexercised and gap 2 stays open.
- **D5 — Guard-ceiling follow-up:** confirm that if benchmarking shows `MAX_SOLVE_SECONDS=30.0` is
  insufficient headroom for the approved large tier, changing that constant is a separate
  feasibility-semantics decision requiring its own approval, not something this spec pre-approves.

## 9. Allowed paths

- New: `apps/api/tests/test_optimizer_benchmark.py` — benchmark suite (tiered fixture generators,
  timing assertions per section 6, marked so default `uv run pytest` stays fast — see verification
  below).
- Conditional on D4: a small, private addition to `apps/api/src/dispatch_api/optimizer.py`
  (an internal test-only seam for the solver time limit — not a change to `schedule`'s public
  signature, not a change to SO1/SO2 logic).
- This file: `docs/specs/phase3d-optimization-quality.md`.
- Follow-up only (separate commit, after real numbers exist): a `docs/ARCHITECTURE.md` decision
  log entry recording the measured acceptance numbers.
- No changes to `models.py`, `validation.py`, `travel.py`, `constraints.py`, or SO1/SO2 objective
  logic in `optimizer.py`.

## 10. Verification commands

```bash
cd apps/api && uv run ruff format --check .
cd apps/api && uv run ruff check .
cd apps/api && uv run mypy
cd apps/api && uv run pytest                                   # fast suite, benchmark tests excluded by marker
cd apps/api && uv run pytest tests/test_optimizer_benchmark.py -v   # benchmark suite, run explicitly
```

## Out of scope

- SO3 or any other new/changed objective.
- Any change to HC1-HC13, `evaluate_pairing_sequence`, or public domain models.
- Application services, API, database, connectors, frontend, or agent/MCP work.
- Raising `MAX_SOLVE_SECONDS` or otherwise changing feasibility semantics (see D5).

## Human-stop conditions

Stop before implementation if the plan requires changing HC1-HC13 or `evaluate_pairing_sequence`
semantics, changing the approved objective hierarchy (adding SO3 or anything else), changing
public scheduling domain models, adding a new dependency, changing driver-vehicle pairing
assumptions, or changing product/architecture scope.
