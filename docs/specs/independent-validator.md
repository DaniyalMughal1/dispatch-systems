# Independent Validator — Second Line of Defense Against Optimizer Transcription Bugs

## Status

**Approved with one contract correction (D5) — see section 15.** This is the
`docs/BUILD_PLAN.md` `independent-validator` stage: "Validate solver output
independently against every hard constraint and typed invariant." It does not add SO3, does not
change HC1-HC13, `evaluate_pairing_sequence`, SO1/SO2, solver settings, or any existing public
model. It does not add application services, an API, persistence, a frontend, agents, MCP, or
routing-provider production work.

## Goal

Given the original `SchedulingRequest`, a produced `SchedulingResult`, and the deterministic
travel-time provider used to produce it, independently verify that the returned schedule is
actually legal: every hard constraint holds, every ID reference resolves, no trip is
double-assigned or partition-inconsistent, no vehicle or driver is double-booked, and every
sequence is chronologically and physically coherent. This is a second line of defense against
transcription/modeling bugs in `dispatch_api.optimizer` — the exact class of bug the recently-fixed
`end_location=None` circuit-closure gap represents (see `docs/ARCHITECTURE.md`'s 2026-08-27 decision
log entry: HC10's real semantics in `constraints.py` were always correct; the bug lived entirely in
`optimizer.py`'s CP-SAT arc construction). The validator inspects the concrete returned
assignments/exceptions as data; it never re-runs or trusts CP-SAT solver variables, objective code,
or `optimizer.py`'s internal bookkeeping.

## 1. Inventory of current validation/constraint helpers and result types

**`apps/api/src/dispatch_api/models.py`** — existing typed building blocks, no changes needed:

- `ConstraintType` (16 members) and `ConstraintViolation` (`constraint_type`, `trip_id`, `message`,
  optional `candidate_driver_id`/`candidate_vehicle_id`) — the existing "code + structured subject +
  message" shape. Reused as `ValidationViolation.source_violation` when a check is derived from a
  real `ConstraintViolation` (mirrors `explanations.py`'s `UnscheduledTripReason.source_violation`
  precedent exactly).
- `Assignment`, `SchedulingException`, `SchedulingResult` — the only artifacts this stage reads. No
  "manifest" type exists anywhere in the codebase today; `SchedulingResult.assignments` is a flat
  list across every pairing. "Manifest" in this spec means a validator-internal grouping the
  validator itself reconstructs from that flat list — not a pre-existing artifact to cross-check
  against (see section 5).

**`apps/api/src/dispatch_api/validation.py`** — `InputValidationError` (`invariant`, `message`,
optional `trip_id`/`vehicle_id`/`driver_id`) is the pre-solve boundary-rejection type (IV1-IV9). Not
reusable directly (different lifecycle: rejects a request before scheduling, not a schedule after
scheduling), but the same "typed code + structured subject + message, never raised by default" shape
is the established project convention this stage's new type follows.

**`apps/api/src/dispatch_api/constraints.py`** — the single authoritative, OR-Tools-independent
implementation of HC1-HC13:

- Category A (static): `check_hc1_seat_capacity`, `check_hc2_wheelchair_capacity`,
  `check_hc3_vehicle_type_compatibility`, `check_hc4_driver_vehicle_eligibility`,
  `check_hc5_driver_qualification`.
- Category B (per-assignment): `check_hc6_pickup_window`, `check_hc7_dropoff_window`,
  `check_hc11_resource_usable_window`, `check_hc12_travel_duration_consistency`.
- Category C (sequence-level): `check_hc8_start_of_day_reachability`,
  `check_hc9_inter_trip_reachability`, `check_hc10_end_of_day_reachability`.
- Category D (per-trip): `check_trip_max_ride_time_feasibility` (HC13).
- `resolve_travel_estimate` — the single `TravelTimeUnavailableError`-to-`ConstraintViolation`
  translation point, already reused by every HC check above and by `optimizer.py`'s own
  precomputation.
- `evaluate_pairing_sequence` — composes HC1-HC12 for **one pairing's** ordered sequence,
  non-short-circuiting, returns `list[ConstraintViolation] | SequenceOrderError`. **Critical fact
  for this stage's design**: `dispatch_api.optimizer._assemble_result` already calls this function,
  once per solved pairing, immediately before `schedule()` returns — a mismatch there already raises
  `OptimizerInternalError` and the caller never sees the bad result at all. See section 4 for why
  this stage does not simply call `evaluate_pairing_sequence` again.

**`apps/api/src/dispatch_api/optimizer.py`** — `schedule()`, `OptimizerInternalError`. Per the task's
explicit architecture rule, this stage must not call CP-SAT, must not import `_solve`,
`_build_pairing_circuits`, `_precompute_travel_arcs`, or any other optimizer-internal transcription
logic, and must not become a thin wrapper that re-invokes `schedule()`'s own verification step.

**`apps/api/src/dispatch_api/explanations.py`** — downstream, not a validator (never fails loud,
never asserts correctness — it explains an already-trusted result). Its `_explain_assignments`
helper already establishes a pattern worth reusing in spirit for this stage: it groups
`result.assignments` by `vehicle_id` (`defaultdict(list)`), sorts each group by
`(scheduled_pickup_time, scheduled_dropoff_time, str(trip_id))`, and derives first/last position purely from that
regrouping — never from any optimizer-internal state. This stage's own sequence reconstruction
(section 4) follows the same shape, coded fresh in the new module (not imported from
`explanations.py`, which has its own unrelated concerns and is not a dependency of this stage).

**`docs/ARCHITECTURE.md`'s approved target architecture** already places "independent validator"
inside the deterministic decision core, explicitly downstream of the optimizer and explicitly
built on the same `constraints` layer: `models -> validation -> constraints -> optimizer ->
independent validator -> structured explanation facts`. Reusing `constraints.py`'s HC1-HC13
functions in this stage is therefore already-approved architecture, not a fresh permission request
— section 4 identifies exactly which parts of that reuse are safe and which are not.

**No `ValidationResult`/`ValidationViolation` type exists yet.** Per this project's own established
precedent (`docs/specs/explanations.md` decision D4: `UnscheduledReasonCode` is a new, separate enum
rather than an extension of `ConstraintType`, specifically so the optimizer's own output contract
never changes for a downstream concern), this stage proposes a new, separate, additive-only
`ValidationViolationCode` enum rather than reusing `ConstraintType` by identity (section 8).

## 2. Exact validator public/internal contract

New module: `apps/api/src/dispatch_api/independent_validator.py`. Named to avoid any confusion with
the pre-existing `validation.py` (IV1-IV9, pre-solve request validation — a completely different
lifecycle stage) — see decision D1.

```python
def validate_schedule(
    request: SchedulingRequest,
    result: SchedulingResult,
    travel_time_provider: TravelTimeProvider,
) -> ValidationResult:
    """Independently verify `result` against `request` and `travel_time_provider`. Pure and
    non-raising for ordinary invalid schedules (mirrors validate_scheduling_request's own
    non-raising shape) -- callers inspect ValidationResult.valid / .violations. Never mutates
    `request` or `result`. Never imports dispatch_api.optimizer or ortools."""


def validate_schedule_or_raise(
    request: SchedulingRequest,
    result: SchedulingResult,
    travel_time_provider: TravelTimeProvider,
) -> None:
    """Fail-loud convenience wrapper. Calls validate_schedule and raises
    ScheduleValidationError (carrying every ValidationViolation) if not valid; returns None
    otherwise. The core function stays pure/non-raising so a caller that wants to inspect
    every violation (e.g. a future test harness or CLI) isn't forced to catch an exception for
    routine inspection -- this wrapper is what CLAUDE.md/BUILD_PLAN.md's "fail loudly" language
    is satisfied by for a caller that wants exactly that."""
```

Typed model (corrected per decision D5 — `ValidationViolation`'s original sketch made `message`
required and `source_violation` implicitly expected on every violation; both are wrong for an
integrity/partition finding that isn't an HC violation at all):

```python
class ValidationViolationCode(Enum):
    ...  # section 8 — a new, separate enum; does not extend ConstraintType

@dataclass(frozen=True)
class ValidationViolation:
    code: ValidationViolationCode
    trip_id: TripId | None = None
    driver_id: DriverId | None = None
    vehicle_id: VehicleId | None = None
    pairing_id: VehicleId | None = None
    source_violation: ConstraintViolation | None = None
    context: Mapping[str, str] = field(default_factory=dict)
    message: str | None = None

@dataclass(frozen=True)
class ValidationResult:
    valid: bool
    violations: tuple[ValidationViolation, ...]

class ScheduleValidationError(Exception):
    """Raised by validate_schedule_or_raise when ValidationResult.valid is False."""
```

`code` is the only required field; every other field is optional, so a violation carries exactly the
context that actually applies to it. `pairing_id: VehicleId | None` identifies the pairing a
violation concerns using its `vehicle_id` — the domain model has no separate `PairingId` type
(`DriverVehiclePairing` is keyed by `vehicle_id` throughout `optimizer.py`, per IV7's
one-pairing-per-vehicle guarantee), so introducing one here would be an out-of-scope public model
change. `context: Mapping[str, str]` (read-only interface, `dict` at runtime) carries structured
facts a violation needs beyond the standard ID fields — e.g. `VEHICLE_DOUBLE_BOOKED`'s
`overlaps_with_trip_id`. `message` is optional, downstream-convenience prose only — never the source
of truth, never parsed for meaning. `source_violation` is populated **only** when a violation is
derived from a real `ConstraintViolation` returned by a `constraints.py` check function — never
fabricated for `UNKNOWN_TRIP_ID`, `DUPLICATE_TRIP_ASSIGNMENT`, `TRIP_SCHEDULED_AND_UNSCHEDULED`, or
any other integrity/partition/exclusivity finding that isn't an HC violation.

`ValidationResult.valid` and `.violations` can never be constructed in a contradictory state (an
empty violations tuple with `valid=False`, or a non-empty tuple with `valid=True`) — `__post_init__`
raises `ValueError` if `valid != (len(violations) == 0)`, enforcing the invariant structurally at the
type level rather than only "by convention" in one function.

Unknown IDs are handled safely before any further dereferencing: an assignment referencing a
trip/driver/vehicle ID that doesn't exist in `request`, or a real driver+vehicle pair that was never
actually paired together, is flagged once and excluded from every downstream check that would need
to look up the missing domain object — no `KeyError` ever escapes `validate_schedule`.

`validate_schedule` is callable completely independently of `schedule()` — it takes a
`SchedulingResult` as plain input data, so a test can hand-construct an intentionally corrupted
`SchedulingResult` directly (frozen dataclasses, trivially constructible) without ever calling the
real optimizer (section 10).

## 3. Mapping HC1-HC13 to independent validation checks

| HC | `constraints.py` function (reused directly) | `ValidationViolationCode` |
|----|---|---|
| HC1 | `check_hc1_seat_capacity` | `HC1_SEAT_CAPACITY_EXCEEDED` |
| HC2 | `check_hc2_wheelchair_capacity` | `HC2_WHEELCHAIR_CAPACITY_EXCEEDED` |
| HC3 | `check_hc3_vehicle_type_compatibility` | `HC3_VEHICLE_TYPE_INCOMPATIBLE` |
| HC4 | `check_hc4_driver_vehicle_eligibility` | `HC4_DRIVER_VEHICLE_QUALIFICATION_MISMATCH` |
| HC5 | `check_hc5_driver_qualification` | `HC5_TRIP_DRIVER_QUALIFICATION_MISMATCH` |
| HC6 | `check_hc6_pickup_window` | `HC6_OUTSIDE_PICKUP_WINDOW` |
| HC7 | `check_hc7_dropoff_window` | `HC7_OUTSIDE_DROPOFF_WINDOW` (only if `trip.dropoff_window` set) |
| HC8 | `check_hc8_start_of_day_reachability` | `HC8_START_OF_DAY_UNREACHABLE` (first trip per pairing) |
| HC9 | `check_hc9_inter_trip_reachability` | `HC9_INTER_TRIP_UNREACHABLE` (each consecutive pair) |
| HC10 | `check_hc10_end_of_day_reachability` | `HC10_END_OF_DAY_UNREACHABLE` (last trip; no-ops when `end_location is None` — section 6) |
| HC11 | `check_hc11_resource_usable_window` | `HC11_OUTSIDE_RESOURCE_WINDOW` |
| HC12 | `check_hc12_travel_duration_consistency` | `HC12_TRAVEL_DURATION_MISMATCH` |
| HC13 | `check_trip_max_ride_time_feasibility` | `HC13_MAX_RIDE_TIME_EXCEEDED` (only if `trip.max_ride_minutes` set) |
| — | `resolve_travel_estimate` failure (any of the above) | `TRAVEL_ESTIMATE_UNAVAILABLE` |

Every scheduled trip in `result.assignments` gets every applicable HC re-checked directly against
its real `Assignment` — never skipped because the optimizer already "should have" verified it.

## 4. Which checks reuse authoritative constraint helpers vs. which must be implemented separately

**Reused directly (call the real `constraints.py` function, unmodified):** every `check_hc*`
function in the table above, plus `check_trip_max_ride_time_feasibility` and
`resolve_travel_estimate`. These are pure, OR-Tools-independent, single-formula functions —
`docs/ARCHITECTURE.md`'s approved target architecture already places the independent validator
downstream of `constraints`, and `optimizer.py`'s own pre/post-solve filters and `explanations.py`'s
static re-check both already reuse these same functions directly. Re-deriving HC1-HC13's arithmetic
a second time in a parallel implementation would introduce a **worse** failure mode than the
residual risk being accepted here: two independently-maintained copies of the same business rule
that can silently drift when one is updated and the other isn't (exactly what CLAUDE.md's general
rule — "choose the implementation that is easiest to inspect, test, explain, and audit" — argues
against). `constraints.py`'s formulas also carry their own direct unit-test coverage
(`test_constraints.py`), independent of anything this stage adds.

**Not reused: `evaluate_pairing_sequence`'s orchestration.** This stage does **not** call
`evaluate_pairing_sequence`, even though its constituent `check_hc*` calls are individually reused.
Reason: `optimizer._assemble_result` already calls `evaluate_pairing_sequence` once per solved
pairing, and a mismatch there already raises `OptimizerInternalError` before `schedule()` ever
returns — no caller can receive a `SchedulingResult` that `evaluate_pairing_sequence` itself already
rejected. If this stage called `evaluate_pairing_sequence` again, wired the same way (same sequence
construction, same iteration order, same first/last logic), a bug in that function's own
**orchestration** (as opposed to a `check_hc*` function's math) would be invisible to both the
optimizer's internal call and this validator's call, for the same reason: it's the identical code
path agreeing with itself. That defeats the entire purpose of a second, independent line of defense.

Instead, this stage writes its **own**, separately-coded orchestration:

- Independently reconstructs each pairing's ordered trip sequence purely from
  `SchedulingResult.assignments` — grouped by `assignment.vehicle_id`, sorted by
  `(scheduled_pickup_time, scheduled_dropoff_time, str(trip_id))` (the dropoff key is what
  recovers the physical order when a zero-duration trip shares its pickup instant with the
  next pickup; trip_id is only a final deterministic tie-break) — mirroring the *pattern* `explanations.py`'s
  `_explain_assignments` already uses, but coded fresh in this new module (no import from
  `explanations.py`).
- Independently determines first/last/middle position per trip from that reconstruction — a
  separate calculation from anything `optimizer.py` or `evaluate_pairing_sequence` computed.
  internally.
- Calls each applicable `check_hc*` function directly in its own loop, and walks consecutive pairs
  for HC9 with its own `itertools.pairwise` call (a stdlib primitive, not project transcription
  logic) — never through `evaluate_pairing_sequence`.

**Must be implemented separately — no existing helper anywhere covers these, so there is no
formula-drift risk (this is the first and only implementation):**

- **Assignment identity/integrity** (task item 1): duplicate-trip-across-any-assignment detection,
  unknown trip/driver/vehicle/pairing-ID detection, scheduled/unscheduled partition consistency.
  Nothing in `constraints.py` or `optimizer.py` checks this as a first-class, independently-tested
  invariant today — `_assemble_result`'s own bookkeeping is implicit and has no dedicated test
  proving it can't corrupt itself.
- **Vehicle/driver double-booking** (task item 2): a strictly more general, formula-free invariant
  than HC9 — no two assignments on the same `vehicle_id` or `driver_id` may have overlapping
  `[scheduled_pickup_time, scheduled_dropoff_time]` instant ranges, checked as plain interval
  arithmetic directly against `Assignment` fields. HC9 only fires when travel time makes a
  transition literally unreachable; a hypothetical transcription bug that double-books the same
  vehicle at the exact same instant (zero travel-time gap) is a distinct failure mode HC9's formula
  was never designed to catch, so this check shares no code with HC9 at all.
- **Manifest reconstruction/consistency** (task item 7): there is no separate "manifest" artifact
  anywhere in this codebase to cross-check against — `SchedulingResult.assignments` is the only
  source of truth. "Manifest consistency" in this stage's design *is* the vehicle/driver
  double-booking and chronological-ordering checks above, applied to the validator's own
  from-scratch grouping of `assignments` — not a separate mechanism. Documented as a finding, not
  invented complexity (CLAUDE.md §12, no unnecessary abstractions).

**Explicit, accepted residual risk** (flagged for approval, not concealed): any check that reuses a
`constraints.py` formula directly will systematically agree with that formula even if the formula
itself has a latent bug, because it is the *same* code, not an independently re-derived one. This is
accepted because (a) `constraints.py` is the ARCHITECTURE.md-approved single source of truth for
HC1-HC13, deliberately reused across every layer rather than re-implemented per layer; (b) it
already has its own direct test coverage; and (c) a full parallel reimplementation of all 13
formulas was considered and rejected as strictly worse (drift risk with no compensating benefit).
What this stage newly, independently verifies is everything **around** the formulas: which
assignment gets which check, whether the schedule's bookkeeping is internally consistent, and
whether resource exclusivity holds — exactly the class of bug the `end_location=None` incident
actually was (a wiring/transcription bug, not a formula bug). See the final response's risk section
for how this is surfaced for approval.

## 5. Assignment/manifest consistency rules

Independently, from `SchedulingResult` and `SchedulingRequest` data alone (no optimizer-internal
state):

1. Every `Assignment.trip_id` exists in `{t.trip_id for t in request.trips}` — else
   `UNKNOWN_TRIP_ID`.
2. Every `SchedulingException.trip_id` exists in `{t.trip_id for t in request.trips}` — else
   `UNKNOWN_TRIP_ID`.
3. Every `Assignment.driver_id` exists in `{d.driver_id for d in request.drivers}` — else
   `UNKNOWN_DRIVER_ID`; every `Assignment.vehicle_id` exists in
   `{v.vehicle_id for v in request.vehicles}` — else `UNKNOWN_VEHICLE_ID`.
4. Every `Assignment`'s `(driver_id, vehicle_id)` pair matches an actual entry in
   `request.pairings` — else `UNKNOWN_PAIRING` (catches an assignment whose driver/vehicle both
   individually exist but were never actually paired together).
5. No `trip_id` appears in more than one `Assignment`, across every pairing, not just within one —
   else `DUPLICATE_TRIP_ASSIGNMENT`.
6. `{a.trip_id for a in result.assignments}` and `{e.trip_id for e in result.exceptions}` are
   disjoint — else `TRIP_SCHEDULED_AND_UNSCHEDULED`.
7. Their union equals `{t.trip_id for t in request.trips}` exactly — a trip_id present in neither
   set is `TRIP_MISSING_FROM_RESULT`.
8. Per `vehicle_id`, grouping `result.assignments` independently: no two assignments' `[pickup,
   dropoff]` instant ranges overlap (touching endpoints, `dropoff_a == pickup_b`, are not an
   overlap) — else `VEHICLE_DOUBLE_BOOKED`.
9. Per `driver_id`, the same exclusivity check, independently — else `DRIVER_DOUBLE_BOOKED`. (IV7
   already guarantees exactly one pairing per driver at the request level, so in practice this
   should always agree with the vehicle-level check for a well-formed request; checking it anyway
   independently catches a corrupted `Assignment` whose `driver_id` doesn't match its `vehicle_id`'s
   real paired driver — already caught by rule 4's `UNKNOWN_PAIRING`, so this is a second,
   independent way to notice the same corruption class.)
10. Each individual `Assignment`'s own `scheduled_dropoff_time` must not precede its own
    `scheduled_pickup_time` — else `INVALID_ASSIGNMENT_TIMING`. (A separate "is the reconstructed
    sequence sorted" check was considered and dropped: once the validator sorts each pairing's route
    itself for rules 8/9 and the HC8-10 position checks, that sort is trivially always non-decreasing
    by construction — a check that can never fail is not a real check. `INVALID_ASSIGNMENT_TIMING`
    and rules 8/9's overlap detection cover every real, always-possible timing anomaly instead.)

## 6. Handling `end_location=None`

`check_hc10_end_of_day_reachability` already returns `None` (no violation) immediately when
`pairing.end_location is None` — this is the exact, already-correct formula from `constraints.py`,
reused directly per section 4. The validator's own position-detection logic determines which trip is
"last" in its independently-reconstructed sequence and calls `check_hc10` unconditionally for that
trip; `end_location=None` never needs special-casing in this stage's own code, because the reused
function already handles it. This is the same function whose *caller* (`optimizer.py`'s
`_build_pairing_circuits`) had the transcription bug fixed in the 2026-08-27 architecture decision —
the formula itself was never wrong. Reusing this formula directly means this validator, run against
that historical bug's exact symptom, would not have caught *that specific* incident (the bug was in
CP-SAT arc construction, which never reached this formula at all — the result it produced was simply
an unschedulable pairing, not a bad `Assignment`), but it **would** catch a hypothetical regression
that manages to produce an `Assignment` making an unreachable "last trip" claim, since it evaluates
the real returned assignment data directly rather than trusting the solver's internal claim that the
route closes.

## 7. Handling missing travel estimates

Every check that needs a travel estimate (HC8, HC9, HC10, HC12, the HC13 precheck) already routes
through `resolve_travel_estimate`, which translates a `TravelTimeUnavailableError` into a
`ConstraintViolation(constraint_type=TRAVEL_ESTIMATE_UNAVAILABLE, ...)` instead of letting the
exception escape. This stage reuses that exact function (section 4's "reused directly" bucket), so a
missing/unavailable estimate for any of those checks becomes a
`ValidationViolation(code=ValidationViolationCode.TRAVEL_ESTIMATE_UNAVAILABLE,
source_violation=<the real ConstraintViolation>)` — never an uncaught exception escaping
`validate_schedule`.

## 8. Exact typed violation-code model

```python
class ValidationViolationCode(Enum):
    # HC-mapped -- independently re-verified against the real HC1-HC13 formulas (section 3/4)
    HC1_SEAT_CAPACITY_EXCEEDED = "hc1_seat_capacity_exceeded"
    HC2_WHEELCHAIR_CAPACITY_EXCEEDED = "hc2_wheelchair_capacity_exceeded"
    HC3_VEHICLE_TYPE_INCOMPATIBLE = "hc3_vehicle_type_incompatible"
    HC4_DRIVER_VEHICLE_QUALIFICATION_MISMATCH = "hc4_driver_vehicle_qualification_mismatch"
    HC5_TRIP_DRIVER_QUALIFICATION_MISMATCH = "hc5_trip_driver_qualification_mismatch"
    HC6_OUTSIDE_PICKUP_WINDOW = "hc6_outside_pickup_window"
    HC7_OUTSIDE_DROPOFF_WINDOW = "hc7_outside_dropoff_window"
    HC8_START_OF_DAY_UNREACHABLE = "hc8_start_of_day_unreachable"
    HC9_INTER_TRIP_UNREACHABLE = "hc9_inter_trip_unreachable"
    HC10_END_OF_DAY_UNREACHABLE = "hc10_end_of_day_unreachable"
    HC11_OUTSIDE_RESOURCE_WINDOW = "hc11_outside_resource_window"
    HC12_TRAVEL_DURATION_MISMATCH = "hc12_travel_duration_mismatch"
    HC13_MAX_RIDE_TIME_EXCEEDED = "hc13_max_ride_time_exceeded"
    TRAVEL_ESTIMATE_UNAVAILABLE = "travel_estimate_unavailable"

    # Assignment identity/integrity -- net-new, no existing helper covers these (section 4/5)
    UNKNOWN_TRIP_ID = "unknown_trip_id"
    UNKNOWN_DRIVER_ID = "unknown_driver_id"
    UNKNOWN_VEHICLE_ID = "unknown_vehicle_id"
    UNKNOWN_PAIRING = "unknown_pairing"
    DUPLICATE_TRIP_ASSIGNMENT = "duplicate_trip_assignment"
    TRIP_SCHEDULED_AND_UNSCHEDULED = "trip_scheduled_and_unscheduled"
    TRIP_MISSING_FROM_RESULT = "trip_missing_from_result"

    # Resource exclusivity and timing sanity -- net-new, independently implemented interval
    # logic (section 4/5); no shared code with HC9, which only fires on travel-time
    # infeasibility, a different failure mode from a literal double-booking or a
    # self-inconsistent single assignment (dropoff before its own pickup).
    VEHICLE_DOUBLE_BOOKED = "vehicle_double_booked"
    DRIVER_DOUBLE_BOOKED = "driver_double_booked"
    INVALID_ASSIGNMENT_TIMING = "invalid_assignment_timing"


@dataclass(frozen=True)
class ValidationViolation:
    code: ValidationViolationCode
    trip_id: TripId | None = None
    driver_id: DriverId | None = None
    vehicle_id: VehicleId | None = None
    pairing_id: VehicleId | None = None
    source_violation: ConstraintViolation | None = None
    context: Mapping[str, str] = field(default_factory=dict)
    message: str | None = None


@dataclass(frozen=True)
class ValidationResult:
    valid: bool
    violations: tuple[ValidationViolation, ...]

    def __post_init__(self) -> None:
        if self.valid != (len(self.violations) == 0):
            raise ValueError("ValidationResult.valid must equal (len(violations) == 0)")


class ScheduleValidationError(Exception): ...
```

25 members total: 14 HC-mapped (13 HCs + the shared travel-estimate-unavailable code) + 7
identity/integrity + 3 exclusivity/timing (`SEQUENCE_NOT_CHRONOLOGICAL` from the original proposal
was replaced by `INVALID_ASSIGNMENT_TIMING` — see the implementation report's design note: once the
validator independently sorts each pairing's route itself, a separate "is it sorted" check would be
vacuous by construction; `INVALID_ASSIGNMENT_TIMING`, checking a single assignment's own dropoff
never precedes its own pickup, is a real, always-possible failure mode instead).

## 9. File-by-file implementation plan

- New: `apps/api/src/dispatch_api/independent_validator.py` — all types from section 2/8,
  `validate_schedule()`, `validate_schedule_or_raise()`, and private helpers: ID-integrity checks
  (section 5, rules 1-7), per-vehicle/per-driver reconstruction and exclusivity checks (section 5,
  rules 8-10), and the independently-orchestrated per-pairing HC1-HC13 re-verification (section 4).
- New: `apps/api/tests/test_independent_validator.py` — see section 10.
- Unchanged: `models.py`, `validation.py`, `travel.py`, `constraints.py`, `optimizer.py`,
  `explanations.py`, every file under `sample_data/`, and every existing test file.
- No `pyproject.toml` change needed — `[tool.mypy] files` already includes `"src"`, which covers any
  new module added under `apps/api/src/dispatch_api/` automatically.

## 10. Test plan

**Construction approach**: `SchedulingRequest`, `SchedulingResult`, `Assignment`, and
`SchedulingException` are plain frozen dataclasses — a test builds a valid request (new local
builder functions in `test_independent_validator.py`, not imported from `test_optimizer.py`,
matching this codebase's established per-file-private-builder convention noted in
`docs/specs/sample-datasets.md` section 1), then hand-constructs an intentionally corrupted
`SchedulingResult` directly — never through `schedule()`. This is the concrete benefit of testing a
validator in isolation: no need to coerce the real optimizer into producing bad output.

**Required intentionally-invalid-schedule tests** (one assertion per corruption, asserting the exact
expected `ValidationViolationCode`):

- Duplicate trip assignment (`DUPLICATE_TRIP_ASSIGNMENT`)
- Vehicle overlap (`VEHICLE_DOUBLE_BOOKED`)
- Driver overlap (`DRIVER_DOUBLE_BOOKED`)
- Seat-capacity violation (`HC1_SEAT_CAPACITY_EXCEEDED`)
- Wheelchair-capacity violation (`HC2_WHEELCHAIR_CAPACITY_EXCEEDED`)
- Vehicle-type mismatch (`HC3_VEHICLE_TYPE_INCOMPATIBLE`)
- Driver qualification violation (`HC4_DRIVER_VEHICLE_QUALIFICATION_MISMATCH` and, separately,
  `HC5_TRIP_DRIVER_QUALIFICATION_MISMATCH`)
- Pickup-window violation (`HC6_OUTSIDE_PICKUP_WINDOW`)
- Appointment/dropoff violation (`HC7_OUTSIDE_DROPOFF_WINDOW`)
- Impossible transition between consecutive trips (`HC9_INTER_TRIP_UNREACHABLE`)
- Shift/resource-window violation (`HC11_OUTSIDE_RESOURCE_WINDOW`)
- Max-ride-time violation (`HC13_MAX_RIDE_TIME_EXCEEDED`)
- Invalid/missing IDs: one test each for `UNKNOWN_TRIP_ID`, `UNKNOWN_DRIVER_ID`,
  `UNKNOWN_VEHICLE_ID`, `UNKNOWN_PAIRING`
- Scheduled/unscheduled partition mismatch: one test for `TRIP_SCHEDULED_AND_UNSCHEDULED` (same
  trip_id in both), one for `TRIP_MISSING_FROM_RESULT` (trip in neither)
- `end_location=None` valid route: a pairing with no fixed end location, a legally-scheduled last
  trip — asserts **no** `HC10_END_OF_DAY_UNREACHABLE` violation and an overall valid result (proves
  section 6's no-op path doesn't false-positive)
- `end_location` present but unreachable route: `HC10_END_OF_DAY_UNREACHABLE`
- Missing travel estimate: `TRAVEL_ESTIMATE_UNAVAILABLE` (via `FakeTravelTimeProvider`'s
  `unavailable_locations`, the existing test double already in `tests/fakes.py`)
- Malformed manifest/assignment mismatch: a corrupted `Assignment` whose `driver_id`/`vehicle_id`
  pair doesn't correspond to any real pairing (`UNKNOWN_PAIRING`), and a separate case where a
  single assignment's own dropoff precedes its own pickup (`INVALID_ASSIGNMENT_TIMING`)
- `HC8_START_OF_DAY_UNREACHABLE`: one test, for full HC1-HC13 coverage symmetry with the mapping
  table in section 3, even though not explicitly named in the task's required-tests list
- Happy path: a well-formed, hand-built valid schedule (small, literal, like `tiny`'s style) returns
  `ValidationResult(valid=True, violations=())`
- Determinism: `validate_schedule()` called twice on the same `(request, result,
  travel_time_provider)` produces an identical `ValidationResult`
- `validate_schedule_or_raise`: raises `ScheduleValidationError` for an invalid schedule, returns
  `None` for a valid one

**Integration coverage using the approved sample datasets** (`apps/api/sample_data/`, per
`docs/specs/sample-datasets.md`): for each of `tiny`, `normal`, `wheelchair_heavy`, `impossible`,
call the real `schedule()` to get a real `SchedulingResult`, then call `validate_schedule()` against
it, asserting `valid is True` and `violations == ()`. This proves the validator agrees the real
optimizer's real output (across four structurally different scenarios: trivial, ordinary-day,
capacity-contention, and full-explanation-coverage) is actually clean — not just that the validator
works on synthetic corrupted fixtures. All four run in the default `uv run pytest` suite, matching
their own existing fast-tier CI classification (well under a second each per
`docs/specs/sample-datasets.md` section 9).

**`stress` is excluded from default validator CI**, matching the task's instruction and D5's
established precedent (reuse the `benchmark` marker, no new marker). No real reason exists to
include it by default: `stress` is a pure performance fixture (uniform AMBULATORY, no HC diversity
by design — see `sample-data/stress/README.md`), and validating its ~18-second-to-produce result
would add ~18s to every default `uv run pytest` run for zero additional HC coverage the other four
datasets don't already provide. One **optional, opt-in** test,
`test_stress_dataset_validates_clean`, marked `pytest.mark.benchmark` (reusing the existing marker,
not a new one), may be added for parity/completeness — decision D7.

## 11. Use of the sample datasets for integration coverage

Covered in section 10 above — `tiny`/`normal`/`wheelchair_heavy`/`impossible` in default CI,
`stress` opt-in only. No sample-dataset file changes are needed; this stage only reads
`sample_data.load_dataset(name)` and calls `schedule()` + `validate_schedule()` against the result,
exactly the pattern `apps/api/tests/test_sample_data.py` already establishes for
`schedule()`-without-`OptimizerInternalError` checks.

## 12. Performance expectations

The validator's own work is a single linear pass: grouping `result.assignments` by
`vehicle_id`/`driver_id` (`O(assignments)`), independently sorting each group
(`O(assignments log assignments)`), and running a bounded number of `check_hc*` calls (at most ~13)
per assignment plus one pairwise HC9 walk per pairing (`O(assignments)` again, since it only touches
each *already-solved* adjacent pair — never the `O(trips²)` all-pairs precomputation
`optimizer.py`'s `_precompute_travel_arcs` needs before a solve exists). No CP-SAT, no combinatorial
search, no candidate generation. Validator runtime should therefore be strictly linear in the
already-produced schedule's size and negligible compared to the CP-SAT solve time that produced it
— consistent with `docs/specs/phase3d-optimization-quality.md`'s own finding that the *explanation*
layer's overhead (a structurally similar downstream, linear-pass concern) was measured at
~0.0004s-0.0014s against multi-second solve times. No performance-ceiling gate is proposed for this
stage (no need, given the linear-complexity argument holds structurally, not just empirically) — if
the user wants a recorded, non-brittle timing measurement anyway (matching this codebase's existing
anti-flakiness posture for benchmark-style assertions), that can be added as a one-line addition to
the optional `stress` integration test in section 10; see decision D7.

## 13. Allowed paths

- New: `apps/api/src/dispatch_api/independent_validator.py`
- New: `apps/api/tests/test_independent_validator.py`
- This file: `docs/specs/independent-validator.md`
- No changes to `models.py`, `validation.py`, `travel.py`, `constraints.py`, `optimizer.py`,
  `explanations.py`, any file under `sample_data/`, `pyproject.toml`, or any existing test file.

## 14. Verification commands

```bash
cd apps/api && uv run ruff format --check .
cd apps/api && uv run ruff check .
cd apps/api && uv run mypy
cd apps/api && uv run pytest                                                # fast suite, stress excluded
cd apps/api && uv run pytest tests/test_independent_validator.py -v -m benchmark  # if D7 adds an opt-in stress case
```

## 15. Decisions (approved)

- **D1 — Module name and location. APPROVED.** `apps/api/src/dispatch_api/independent_validator.py`,
  chosen specifically to avoid confusion with the pre-existing `validation.py` (a different
  lifecycle stage: pre-solve IV1-IV9 request validation, not post-solve schedule validation).
- **D2 — Reuse boundary (section 4). APPROVED.** Reuse `constraints.py`'s 13 `check_hc*`/
  `check_trip_max_ride_time_feasibility` functions directly (in practice `resolve_travel_estimate`
  needed no direct import — every reused check function already calls it internally and translates
  failures into `TRAVEL_ESTIMATE_UNAVAILABLE` itself, so the validator gets that behavior for free);
  do **not** reuse `optimizer.py`, do not import OR-Tools, do not reuse optimizer CP-SAT
  transcription logic, and do not simply call `evaluate_pairing_sequence` as the implementation. The
  validator independently reconstructs routes, groups assignments, orders them, determines
  first/previous/next/last relationships, decides which HC checks apply, and detects
  identity/partition/duplicate/overlap problems on its own. The explicitly accepted limitation: this
  validator does not independently catch a latent mathematical bug inside an authoritative
  `check_hc*` formula itself — only wiring/transcription/orchestration bugs are caught. No parallel
  reimplementation of the HC1-HC13 formulas was added merely to create artificial code independence.
- **D3 — Scope: feasibility only, not optimality. APPROVED.** This stage proves schedule integrity,
  feasibility, hard-constraint compliance, and typed result invariants. It does **not** re-prove SO1
  (maximum scheduled count) or SO2 (minimum lateness) optimality, and never invokes the optimizer
  again to determine whether a better schedule exists. No objective-metric recomputation was added
  beyond what was already in this approved spec — scope was not expanded merely to validate
  objective metrics.
- **D4 — Explanation-consistency cross-checks are out of scope. APPROVED.** `validate_schedule`'s
  public contract takes `(request, result, travel_time_provider)` only — no `SchedulingExplanation`
  input, and no dependency on `explanations.py` at all. The validator works correctly whether
  explanations have been generated or not; explanations remain presentation facts, never a source of
  scheduling truth.
- **D5 — Fail-loud mechanism, APPROVED WITH CONTRACT MODIFICATION.** Both `validate_schedule() ->
  ValidationResult` (pure, non-raising) and `validate_schedule_or_raise() -> None` (raises
  `ScheduleValidationError`) are implemented, exactly as originally proposed. The `ValidationViolation`
  contract itself was corrected: `message: str` (required) and an implicitly-expected
  `source_violation` were replaced with `message: str | None = None` (optional, downstream
  convenience only) and `source_violation: ConstraintViolation | None = None` (populated only for a
  real HC-derived violation, never fabricated for an integrity finding), plus new `pairing_id:
  VehicleId | None` and `context: Mapping[str, str]` fields — see section 2/8 for the corrected
  shape and rationale.
- **D6 — No premature coupling to `schedule()`. APPROVED.** This stage does not wire
  `optimizer.schedule()` to automatically call `validate_schedule()` after solving.
  `optimizer.py`'s existing post-solve `evaluate_pairing_sequence` verification is untouched and not
  weakened or removed. A later integration decision determines exactly where fail-loud post-solve
  independent validation belongs in the operational flow.
- **D7 — Stress-dataset integration test, APPROVED WITH LIMITED SCOPE.** `tiny`, `normal`,
  `wheelchair_heavy`, and `impossible` are the required integration datasets and are the only ones
  in default CI. One `pytest.mark.benchmark`-marked test validating the `stress` dataset's real
  result was added (trivial to add, reuses the existing marker, does not trigger a second
  long-running solve beyond the one `stress`'s own opt-in test suite already performs) — it is not
  required for stage completion and is excluded from default `uv run pytest`.
- **D8 — No new public "manifest" type. APPROVED.** Per-vehicle/per-driver manifests are
  validator-internal, private groupings reconstructed from `SchedulingResult.assignments` alone
  (section 4/5) — no new public type was added anywhere, including no manifest field on
  `ValidationResult`.

## Out of scope

- SO3 or any objective change. HC1-HC13 or `evaluate_pairing_sequence` semantic changes.
- Re-solving or re-proving SO1/SO2 optimality (decision D3).
- Application services, HTTP endpoints, persistence, frontend, connectors, or agent/MCP work.
- Any LLM involvement anywhere in this module.
- Automatic coupling of `validate_schedule`/`validate_schedule_or_raise` into `optimizer.schedule()`
  (decision D6).
- Cross-checking `explanations.py`'s output (decision D4).
- Raising `MAX_SOLVE_SECONDS` or any other optimizer-settings change — this stage never calls the
  optimizer at all.

## Human-stop conditions

Stop before implementation if the plan requires changing HC1-HC13, `evaluate_pairing_sequence`, or
`optimizer.py` semantics; changing any existing public scheduling/explanation model; adding a new
dependency; coupling `validate_schedule` into `schedule()`'s own call path without an explicit yes
(D6); or changing product/architecture scope.
