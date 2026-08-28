# Explanations — Deterministic Scheduling Explanation Facts

## Status

**Approved with corrections (D1, D2, D5) — see section 12.** This is the `docs/BUILD_PLAN.md`
`explanations` stage: "Produce typed explanation facts for every assignment, unscheduled trip, and
constraint exception." It does not add SO3, does not change HC1-HC13, `evaluate_pairing_sequence`,
SO1/SO2, solver settings, or any existing public model. It does not add application services, an
API, persistence, a frontend, agents, or MCP.

Two fact names were corrected from the original proposal before approval, both to avoid claiming
more than the deterministic model actually proves:

- The SO1 per-assignment fact is `ASSIGNMENT_IN_MAX_COVERAGE_SCHEDULE`, not
  `SCHEDULED_WITHIN_MAX_TRIP_COUNT` — SO1 proves the *returned schedule's* trip count is the
  global maximum; it does not prove any one trip is necessary, unique, or preferred over another
  in every optimal schedule.
- The confirmed-contention reason is `GLOBAL_SCHEDULING_CONTENTION`, not
  `SCHEDULE_CAPACITY_CONFLICT` — a trip can be individually feasible yet absent from the selected
  optimal schedule for reasons broader than seat/wheelchair capacity: time-window interaction,
  driver/vehicle competition, sequence/travel feasibility, or SO1/SO2 tradeoffs. Neither fact names
  *which* specific trip or resource caused the outcome unless that causality is separately proven
  (it currently is not — see section 5).

## Goal

Every optimizer result should be explainable via typed, machine-readable facts — never prose-only
— derivable purely from data the deterministic core (validator, constraint evaluator, optimizer)
already produced. No LLM generates or modifies a fact. The explanation layer sits strictly
**downstream** of `schedule()`: it consumes an already-produced `SchedulingResult`, never
influences it, and is called after scheduling finishes.

## 1. Inventory — current result/violation/explanation-related types and behavior

From `apps/api/src/dispatch_api/models.py`:

- `ConstraintType` (16 members): the violation vocabulary — `SEAT_CAPACITY_EXCEEDED`,
  `WHEELCHAIR_CAPACITY_EXCEEDED`, `VEHICLE_TYPE_INCOMPATIBLE`,
  `DRIVER_VEHICLE_QUALIFICATION_MISMATCH`, `TRIP_DRIVER_QUALIFICATION_MISMATCH`,
  `OUTSIDE_PICKUP_WINDOW`, `OUTSIDE_DROPOFF_WINDOW`, `OUTSIDE_RESOURCE_WINDOW`,
  `START_OF_DAY_UNREACHABLE`, `INTER_TRIP_UNREACHABLE`, `END_OF_DAY_UNREACHABLE`,
  `TRAVEL_DURATION_MISMATCH`, `MAX_RIDE_TIME_EXCEEDED`, `NO_STATICALLY_ELIGIBLE_PAIRING`,
  `RESOURCE_CONTENTION`, `TRAVEL_ESTIMATE_UNAVAILABLE`. All violation-shaped (no "satisfied" member
  exists, by design — see decision D4).
- `ConstraintViolation`: `constraint_type`, `trip_id`, `message` (free text), optional
  `candidate_driver_id`/`candidate_vehicle_id`. Already "code + context," already typed — this is
  the existing building block, not something to replace.
- `Assignment`: `trip_id`, `driver_id`, `vehicle_id`, `scheduled_pickup_time`,
  `scheduled_dropoff_time`. Carries **no** explanation data today — nothing records *why* an
  assignment is valid, only *that* it exists.
- `SchedulingException`: `trip_id`, `violated_constraints: list[ConstraintViolation]`.
- `SchedulingResult`: `operating_day`, `assignments: list[Assignment]`,
  `exceptions: list[SchedulingException]`.

From `apps/api/src/dispatch_api/validation.py`: `InputValidationError` (`invariant`: the IV1-IV9
code, `message`, optional `trip_id`/`vehicle_id`/`driver_id`) is **already** a typed fact — code +
structured subject reference + message. No new type is needed for validation failures (see
section 3).

From `apps/api/src/dispatch_api/constraints.py`: 13 `check_hc*`/`check_trip_max_ride_time_feasibility`
functions, each `Trip`/`Assignment`/etc. → `ConstraintViolation | None`, and
`evaluate_pairing_sequence`, which composes HC1-HC12 for one pairing's ordered sequence and
returns **only violations** (empty list = fully satisfied). There is no existing mechanism to
surface *positive* "this HC was checked and passed" facts — satisfaction is currently implicit
(absence of a violation), never recorded.

From `apps/api/src/dispatch_api/optimizer.py`:

- Pre-solve, `_filter_trip_feasibility` (HC13) and `_filter_static_eligibility` (HC1-5) already
  compute real, structured per-(trip, pairing) violations. `_filter_static_eligibility` collects
  every real violation into `per_trip_violations` **but only keeps the joined string** in one
  aggregate `NO_STATICALLY_ELIGIBLE_PAIRING` violation — the structured per-HC, per-pairing
  breakdown is computed once, then discarded. This is the concrete gap behind requirement 2's
  "do not falsely reduce" concern for the *locally infeasible* case.
- Post-solve, `_assemble_result` labels every unscheduled trip either with the real accumulated
  violation (HC13 precheck failure, static HC1-5 failure, or `TRAVEL_ESTIMATE_UNAVAILABLE`) or,
  when the trip *was* statically eligible but lost in the optimal solution, a synthesized
  `RESOURCE_CONTENTION` violation with a free-text, honest-but-unconfirmed message ("was not
  selected... due to resource contention"). This is already a real static-vs-global distinction at
  the top level, but `RESOURCE_CONTENTION` today is asserted, never verified — see section 5.
- Scheduled trips get **zero** explanation data — `evaluate_pairing_sequence` already re-verified
  every HC1-HC12 for them and found zero violations (or `_assemble_result` would have raised
  `OptimizerInternalError`), but that clean-verification fact is never captured or exposed.

## 2. Explanation data model proposal

New module `apps/api/src/dispatch_api/explanations.py`. All new types; zero changes to existing
ones (see section 9).

```python
class ScheduledFactCode(Enum):
    SEAT_CAPACITY_SATISFIED = "seat_capacity_satisfied"                # HC1
    WHEELCHAIR_CAPACITY_SATISFIED = "wheelchair_capacity_satisfied"     # HC2
    VEHICLE_TYPE_COMPATIBLE = "vehicle_type_compatible"                 # HC3
    DRIVER_VEHICLE_QUALIFIED = "driver_vehicle_qualified"               # HC4
    TRIP_DRIVER_QUALIFIED = "trip_driver_qualified"                     # HC5
    PICKUP_WINDOW_SATISFIED = "pickup_window_satisfied"                 # HC6
    DROPOFF_WINDOW_SATISFIED = "dropoff_window_satisfied"               # HC7 (conditional)
    START_OF_DAY_REACHABLE = "start_of_day_reachable"                   # HC8 (conditional)
    INTER_TRIP_REACHABLE = "inter_trip_reachable"                       # HC9 (conditional)
    END_OF_DAY_REACHABLE = "end_of_day_reachable"                       # HC10 (conditional)
    RESOURCE_WINDOW_SATISFIED = "resource_window_satisfied"             # HC11
    TRAVEL_DURATION_CONSISTENT = "travel_duration_consistent"           # HC12
    MAX_RIDE_TIME_SATISFIED = "max_ride_time_satisfied"                 # HC13 (conditional)
    ASSIGNMENT_IN_MAX_COVERAGE_SCHEDULE = "assignment_in_max_coverage_schedule"  # SO1 (always, if scheduled)
    APPOINTMENT_LATENESS = "appointment_lateness"                       # SO2 (conditional)

class UnscheduledReasonCode(Enum):
    INSUFFICIENT_SEAT_CAPACITY = "insufficient_seat_capacity"                 # HC1
    INSUFFICIENT_WHEELCHAIR_CAPACITY = "insufficient_wheelchair_capacity"     # HC2
    NO_COMPATIBLE_VEHICLE = "no_compatible_vehicle"                           # HC3
    NO_QUALIFIED_DRIVER_FOR_VEHICLE = "no_qualified_driver_for_vehicle"       # HC4
    TRIP_QUALIFICATION_UNMET = "trip_qualification_unmet"                    # HC5
    MAX_RIDE_TIME_INFEASIBLE = "max_ride_time_infeasible"                    # HC13
    TRAVEL_ESTIMATE_UNAVAILABLE = "travel_estimate_unavailable"
    NO_FEASIBLE_PAIRING = "no_feasible_pairing"                    # confirmed infeasible even alone
    GLOBAL_SCHEDULING_CONTENTION = "global_scheduling_contention"  # confirmed feasible alone, absent from the optimal full schedule

@dataclass(frozen=True)
class ScheduledTripFact:
    code: ScheduledFactCode
    trip_id: TripId
    candidate_driver_id: DriverId | None
    candidate_vehicle_id: VehicleId | None
    lateness_seconds: int | None = None  # only set for APPOINTMENT_LATENESS

@dataclass(frozen=True)
class UnscheduledTripReason:
    code: UnscheduledReasonCode
    trip_id: TripId
    candidate_driver_id: DriverId | None
    candidate_vehicle_id: VehicleId | None
    source_violation: ConstraintViolation | None  # the real violation this was derived from, if any

@dataclass(frozen=True)
class AssignmentExplanation:
    trip_id: TripId
    facts: list[ScheduledTripFact]

@dataclass(frozen=True)
class ExceptionExplanation:
    trip_id: TripId
    reasons: list[UnscheduledTripReason]

@dataclass(frozen=True)
class SchedulingExplanation:
    operating_day: date
    assignment_explanations: list[AssignmentExplanation]
    exception_explanations: list[ExceptionExplanation]

def explain_result(
    request: SchedulingRequest,
    result: SchedulingResult,
    travel_time_provider: TravelTimeProvider,
) -> SchedulingExplanation: ...
```

`source_violation` and `message`/`lateness_seconds` are the only prose-or-numeric payload; every
other signal is the `code`. No fact is ever synthesized without a concrete underlying deterministic
computation — see section 4/5 for exactly what each code is derived from.

## 3. Exact mapping from HC1-HC13 / existing violation types to explanation fact codes

| HC | `ConstraintType` (violation) | `ScheduledFactCode` (satisfied) | Applicability for a scheduled trip |
|----|---|---|---|
| HC1 | `SEAT_CAPACITY_EXCEEDED` | `SEAT_CAPACITY_SATISFIED` | always |
| HC2 | `WHEELCHAIR_CAPACITY_EXCEEDED` | `WHEELCHAIR_CAPACITY_SATISFIED` | always |
| HC3 | `VEHICLE_TYPE_INCOMPATIBLE` | `VEHICLE_TYPE_COMPATIBLE` | always |
| HC4 | `DRIVER_VEHICLE_QUALIFICATION_MISMATCH` | `DRIVER_VEHICLE_QUALIFIED` | always |
| HC5 | `TRIP_DRIVER_QUALIFICATION_MISMATCH` | `TRIP_DRIVER_QUALIFIED` | always |
| HC6 | `OUTSIDE_PICKUP_WINDOW` | `PICKUP_WINDOW_SATISFIED` | always |
| HC7 | `OUTSIDE_DROPOFF_WINDOW` | `DROPOFF_WINDOW_SATISFIED` | only if `trip.dropoff_window is not None` |
| HC8 | `START_OF_DAY_UNREACHABLE` | `START_OF_DAY_REACHABLE` | only if trip is first in its pairing's sequence |
| HC9 | `INTER_TRIP_UNREACHABLE` | `INTER_TRIP_REACHABLE` | only if trip is not first |
| HC10 | `END_OF_DAY_UNREACHABLE` | `END_OF_DAY_REACHABLE` | only if `pairing.end_location is not None` and trip is last |
| HC11 | `OUTSIDE_RESOURCE_WINDOW` | `RESOURCE_WINDOW_SATISFIED` | always |
| HC12 | `TRAVEL_DURATION_MISMATCH` | `TRAVEL_DURATION_CONSISTENT` | always |
| HC13 | `MAX_RIDE_TIME_EXCEEDED` | `MAX_RIDE_TIME_SATISFIED` | only if `trip.max_ride_minutes is not None` |

Unscheduled-trip mapping — `UnscheduledReasonCode.INSUFFICIENT_SEAT_CAPACITY` etc. are produced
from a **fresh call** to the same `check_hc1_seat_capacity`/etc. functions (never a re-parse of the
existing joined message string) against every pairing the trip was checked against, preserving one
`UnscheduledTripReason` per (pairing, failed HC) — never collapsed to first-failure-only, mirroring
`evaluate_pairing_sequence`'s own "never short-circuit" convention. `MAX_RIDE_TIME_INFEASIBLE` and
`TRAVEL_ESTIMATE_UNAVAILABLE` are direct passthroughs of the real violation `optimizer.py` already
recorded pre-solve. `NO_FEASIBLE_PAIRING`/`GLOBAL_SCHEDULING_CONTENTION` replace `RESOURCE_CONTENTION`
— see section 5. Per the additional approved decision to preserve existing distinctions, HC4
(`NO_QUALIFIED_DRIVER_FOR_VEHICLE`) and HC5 (`TRIP_QUALIFICATION_UNMET`) stay two separate codes,
not merged into one "no qualified driver" bucket — the deterministic system already distinguishes
them and collapsing them would discard real information for UI convenience alone.

`UnscheduledReasonCode`'s 5 static members deliberately do **not** reuse `ConstraintType` object
identity (they're a new, separate enum with matching string values) — see decision D4.

## 4. Scheduled-trip facts without unprovable optimization claims

A scheduled trip already passed `evaluate_pairing_sequence` with **zero** violations before
`_assemble_result` would ever add it to `result.assignments` — that's the exact condition under
which `OptimizerInternalError` is *not* raised. So satisfaction of every applicable HC does not
need to be re-derived by re-running the check functions: it follows from applicability alone.
`explain_result` determines, per trip, which of HC7/HC8/HC9/HC10/HC13 apply (via `trip.dropoff_window`,
`trip.max_ride_minutes`, and position within the trip's pairing — first/last/middle, computed the
same way `_assemble_result` already orders `sequence` by `scheduled_pickup_time`), and emits the
corresponding `ScheduledFactCode` for every applicable HC. This is pure applicability logic, not a
second implementation of any HC's formula — zero duplicated arithmetic.

Two provable, non-HC facts:

- `ASSIGNMENT_IN_MAX_COVERAGE_SCHEDULE` (SO1): the assignment is part of a returned schedule whose
  scheduled-trip count is globally optimal under SO1 — that is the *entire* claim. It is
  deliberately **not** named or worded to imply that this specific trip was necessary to reach that
  count, that this was the only optimal assignment, or that this trip was preferred over some other
  trip that lost out. SO1's phase-A solve proves `max_scheduled_count` is the true maximum and that
  the returned set achieves it; it says nothing about whether a *different* set of the same size
  was equally optimal and would have excluded this trip. Only the schedule-level claim is made.
- `APPOINTMENT_LATENESS` (SO2), only when `trip.appointment_time` is set: `lateness_seconds =
  max(0, (assignment.scheduled_dropoff_time - trip.appointment_time).total_seconds())`, computed
  directly from the real assignment and the real appointment time — the exact quantity SO2 already
  minimized in aggregate. **Never** phrased as "lowest," "best," or "optimal" — the objective proves
  the *total* lateness across the accepted schedule is minimal; it proves nothing about any one
  trip's lateness being individually minimal versus a hypothetical alternative. The fact is
  reported as a plain number, not a superlative claim — this is the exact boundary the task asked
  to respect (see decision D5).

## 5. Distinguishing static infeasibility from global resource competition

Today, any statically-eligible trip that loses in the optimal solve gets the same
`RESOURCE_CONTENTION` violation, asserted but never verified — it could be genuinely lost to
another trip's competing claim on the same vehicle/time, or it could be that HC7/HC8/HC9/HC10/HC11/
HC12 (the reified, per-pairing CP-SAT constraints — never pre-solve-checked, so never individually
known before the solve) made it truly unschedulable **even alone**, with no competing trips at all.

**Proposed mechanism**: for each trip that lands on `RESOURCE_CONTENTION` today, `explain_result`
calls the existing, unmodified `dispatch_api.optimizer.schedule()` **again** — downstream, after
the real result already exists — with a reduced `SchedulingRequest` containing only that one trip
and the *same* pairings/drivers/vehicles/compatibility from the original request.

- If the mini single-trip solve schedules it → the trip **is** individually feasible in the reduced
  real optimizer model, but is unscheduled in the full returned solution → confirmed
  `UnscheduledReasonCode.GLOBAL_SCHEDULING_CONTENTION`. This deliberately does **not** claim which
  specific trip or resource caused the outcome — it does not say "trip X took your slot" or "driver
  Y was the bottleneck" — only that some combination of time-window interaction, driver/vehicle
  competition, sequence/travel feasibility, or the SO1/SO2 tradeoff is responsible, none of which
  this mechanism isolates or proves individually.
- If the mini single-trip solve also leaves it unscheduled → the trip is confirmed infeasible even
  with zero competition → `UnscheduledReasonCode.NO_FEASIBLE_PAIRING`.

This is sound (not a heuristic) because it reuses the *exact* CP-SAT model and HC transcription
that decided the real result, over the trip's whole legal pickup window rather than one sampled
instant — a cheaper "try the earliest/latest allowed pickup time" heuristic was considered and
rejected because it can produce a false "infeasible" for a trip that's actually feasible only at
some other instant inside its window (the same soundness concern the Slice 1 zero-slack HC12 fix
addressed). It adds zero new hard-constraint code — it is a second, ordinary call to the same
public `schedule()` function. It does not pinpoint *which* HC (7/8/9/10/11/12) caused a
`NO_FEASIBLE_PAIRING` result — see decision D3 — pinpointing that would require conflict-set/IIS
analysis, materially larger scope than this slice.

Cost: one extra small `schedule()` call per contention-candidate trip, downstream of and
independent from the real solve. Measured at implementation time (single- and
multiple-unscheduled-feasible-trip cases) and reported separately from primary optimizer solve
time — see sections 8 and 12 (D2). No caching or batching of these mini-resolves is added unless
measurement shows a real need.

## 6. Human-readable rendering boundary

**Now (this slice)**: `ScheduledFactCode`/`UnscheduledReasonCode` plus the typed dataclasses above.
Nothing renders to operator-facing prose. `ConstraintViolation.message` (already-existing prose,
already produced deterministically by the real HC functions) is carried through unmodified as
`source_violation.message` — available for debugging/traceability, never the primary signal, never
parsed for meaning.

**Later (a future stage, not started here)**: a presentation/rendering layer — most naturally
living in the future `application-services` or `frontend` stage — that maps
`code: ScheduledFactCode | UnscheduledReasonCode` to an operator-facing sentence, handles
localization/formatting, and assembles CSV columns or UI copy. That layer is pure presentation over
already-decided facts; it never re-derives feasibility and never talks to an LLM to invent an
operational fact. No stub, interface, or placeholder for it is added now (CLAUDE.md §12).

## 7. File-by-file implementation plan

- New: `apps/api/src/dispatch_api/explanations.py` — all types from section 2, `explain_result()`,
  and private helpers: applicability-based scheduled-fact derivation, the static-HC1-5 re-check for
  `NO_STATICALLY_ELIGIBLE_PAIRING` trips, and the mini single-trip resolve for
  `RESOURCE_CONTENTION` trips.
- New: `apps/api/tests/test_explanations.py` — see section 8.
- Unchanged: `models.py`, `validation.py`, `travel.py`, `constraints.py`, `optimizer.py`, and every
  existing test file.

## 8. Required unit/integration tests

- Scheduled facts, applicability: a trip that is the only one on its pairing (first *and* last —
  HC8 and HC10 both apply, HC9 doesn't); the first of two trips (HC8 applies, HC9 doesn't); the
  second/last of two (HC9 and HC10 apply, HC8 doesn't); a trip with no `dropoff_window` (HC7 fact
  absent) vs. one with it set (HC7 fact present); a trip with no `max_ride_minutes` (HC13 fact
  absent) vs. set (present); a pairing with no `end_location` (HC10 fact never present regardless
  of position).
- `ASSIGNMENT_IN_MAX_COVERAGE_SCHEDULE` present for every scheduled trip.
- `APPOINTMENT_LATENESS`: absent when `appointment_time` is `None`; `lateness_seconds == 0` when
  on-time or early; `lateness_seconds > 0` and matches the real computed drift when late.
- `NO_STATICALLY_ELIGIBLE_PAIRING` breakdown: a trip checked against 2+ pairings, each failing a
  *different* HC, asserting one `UnscheduledTripReason` per (pairing, HC) — not collapsed to one.
- `MAX_RIDE_TIME_INFEASIBLE` and `TRAVEL_ESTIMATE_UNAVAILABLE` passthrough (reuse the equivalent
  `test_optimizer.py` fixtures).
- `NO_FEASIBLE_PAIRING` vs `GLOBAL_SCHEDULING_CONTENTION`: one fixture reusing
  `test_hc8_start_of_day_unreachable_prevents_assignment`-style infeasibility-even-alone, one
  reusing `test_more_trips_than_jointly_feasible_max_count_selected`-style genuine contention;
  assert the correct code on each.
- Determinism: `explain_result()` called twice on the same `(request, result)` produces an
  identical `SchedulingExplanation`.
- Full existing suite (`test_optimizer.py`, all 30 tests, plus the rest) stays green — proof this
  slice touched no production scheduling code.

**Explanation-classification performance coverage** (D2 requirement), measured with
`time.perf_counter()` around `explain_result()` alone (never bundled with the primary
`schedule()` timing, so the two costs are never conflated in a report):

- One unscheduled, individually-feasible trip (one `GLOBAL_SCHEDULING_CONTENTION` classification,
  one mini single-trip `schedule()` re-solve) — record the wall-clock cost.
- Several (at least 3) unscheduled, individually-feasible trips in one result (multiple mini
  single-trip re-solves in one `explain_result()` call) — record the wall-clock cost and confirm it
  scales roughly linearly with the count, not superlinearly, as evidence against needing caching or
  batching yet. This is a recorded measurement, not a brittle timing assertion (mirrors the
  optimization-quality benchmark suite's anti-flakiness posture) — no premature caching or batching
  is added unless this measurement shows a real problem.

## 9. Public-contract changes

None to any existing type (`SchedulingResult`, `SchedulingException`, `ConstraintViolation`,
`Assignment`, `ConstraintType`, `InputValidationError` all unchanged). This slice **adds** a new
public contract: `dispatch_api.explanations` and everything in section 2 (with the corrected
`ASSIGNMENT_IN_MAX_COVERAGE_SCHEDULE`/`GLOBAL_SCHEDULING_CONTENTION` naming). Purely additive, and
approved as decision D1.

## 10. Allowed paths

- New: `apps/api/src/dispatch_api/explanations.py`
- New: `apps/api/tests/test_explanations.py`
- This file: `docs/specs/explanations.md`
- No changes anywhere else.

## 11. Verification commands

```bash
cd apps/api && uv run ruff format --check .
cd apps/api && uv run ruff check .
cd apps/api && uv run mypy
cd apps/api && uv run pytest
```

## 12. Decisions (approved)

- **D1 — New public contract. APPROVED WITH MODIFICATION.** `dispatch_api.explanations` (types in
  section 2) is a new, additive-only public module. No existing type changes. The SO1 fact is
  named `ASSIGNMENT_IN_MAX_COVERAGE_SCHEDULE`, not the originally proposed
  `SCHEDULED_WITHIN_MAX_TRIP_COUNT` — see the Status section and section 4 for the exact semantic
  correction (the fact proves schedule-level optimality, never that this particular trip was
  necessary, unique, or preferred).
- **D2 — Mini single-trip resolve. APPROVED WITH MODIFICATION.** Calling the existing, unmodified
  `optimizer.schedule()` a second time (downstream, per contention-candidate trip) to confirm
  `NO_FEASIBLE_PAIRING` vs the confirmed-contention reason is approved. That reason is named
  `GLOBAL_SCHEDULING_CONTENTION`, not the originally proposed `SCHEDULE_CAPACITY_CONFLICT` — the
  broader name reflects that the cause can be time-window interaction, driver/vehicle competition,
  sequence/travel feasibility, or an SO1/SO2 tradeoff, not only capacity, and the fact never claims
  which specific trip/resource caused it unless separately proven (it is not, by this mechanism).
  Explanation-classification overhead must be measured (single- and multiple-unscheduled-feasible-
  trip cases, section 8) and reported separately from primary optimizer solve time. No caching or
  batching is added preemptively — only if measurement shows a real need.
- **D3 — No HC-level attribution for `NO_FEASIBLE_PAIRING`. APPROVED.** Pinpointing *which*
  specific HC (7-12) caused a confirmed-infeasible-alone result is out of scope for this slice
  (would need conflict-set/IIS-style analysis) — the fact stops at "no feasible pairing was found,"
  not "found and here's exactly why." A truthful broader reason is preferable to fabricated
  precision.
- **D4 — `UnscheduledReasonCode` is a separate enum, not a `ConstraintType` extension. APPROVED.**
  The 5 static-failure members duplicate `ConstraintType`'s value strings rather than adding new
  members to `ConstraintType` itself, so the optimizer's own output contract never changes for
  explanation-layer concerns alone.
- **D5 — Truthfulness boundary for `APPOINTMENT_LATENESS`. APPROVED WITH THE D1 CORRECTION.**
  Reporting only the plain computed `lateness_seconds` value (never "best"/"lowest"/"optimal"/
  "fastest"/"optimal vehicle" framing) matches what SO2 actually proves (minimal *total* lateness
  across the accepted schedule, not minimal *per-trip* lateness against a hypothetical
  alternative). The SO1 fact uses the corrected schedule-level-optimality semantics from D1.
- **D6 — Scope confirmation. APPROVED.** No human-readable rendering, HTTP/API work, persistence,
  frontend, application services, agents, MCP, datasets, validator-stage work, or new optimizer
  objectives. `explain_result()` and its types are the entire deliverable.

**Additional approved decisions:**

- Preserve separate qualification-related reason codes (`NO_QUALIFIED_DRIVER_FOR_VEHICLE` for HC4,
  `TRIP_QUALIFICATION_UNMET` for HC5) since the deterministic system already distinguishes the
  underlying cases — never merged for UI simplicity.
- Explanations remain strictly downstream of `schedule()`. `explain_result()` never changes
  optimizer inputs, objectives, feasibility, or results — it only reads an already-produced
  `SchedulingResult` (plus calling the unmodified `schedule()` again, itself downstream, for the
  mini single-trip resolve).
- Reuse existing HC/evaluator functions; never duplicate hard-constraint logic.
- No string parsing of existing human-readable `ConstraintViolation.message` values.
- No LLM involvement anywhere in this module.

## Out of scope

- SO3 or any objective change. HC1-HC13 or `evaluate_pairing_sequence` semantic changes.
- Application services, HTTP endpoints, persistence, frontend, connectors, or agent/MCP work.
- Any LLM-based explanation generation.
- Rendering explanation facts into operator-facing prose (section 6).
- Pinpointing the specific HC behind a `NO_FEASIBLE_PAIRING` result (decision D3).

## Human-stop conditions

Stop before implementation if the plan requires changing HC1-HC13 or `evaluate_pairing_sequence`
semantics, changing SO1/SO2 or solver settings, changing any existing public scheduling domain
model, adding a new dependency, or changing product/architecture scope.
