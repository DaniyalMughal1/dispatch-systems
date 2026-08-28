# Simulation — Deterministic Proposal Comparison

## Status

**Approved.** Architecture, contract, compatibility model, metric set (with one rename),
lexicographic preference model (with a broadened comparability gate), assignment/exception change
models (with renamed codes), versioning, fingerprint handling, and scope were approved with the
modifications recorded inline below. This revision supersedes the original proposal; the prior
`OBJECTIVE_SETS_DIFFER`/`REASON_UNCHANGED`/`REASON_CHANGED`/`total_assignment_duration_seconds`
names are retired in favor of the names in this revision.

This is the `docs/BUILD_PLAN.md` `simulation` stage's actual remaining scope: "Add proposal
comparison operations using deterministic metrics and facts." Side-effect-free dry-run already
exists as `dispatch_api.services.simulate_schedule` (from the `application-services` stage) — this
spec does **not** rebuild simulation. It does not add SO3, does not change HC1-HC13,
`evaluate_pairing_sequence`, SO1/SO2, or any existing public model. It does not add HTTP routes,
persistence, approval storage, CSV import, a frontend, auth, agents, MCP, vendor connectors, or
cost/financial/deadhead/vehicle-count optimization.

## Goal

Let a future dispatcher, UI/API caller, or agent/tool adapter compare two already-produced
proposals (`GenerateScheduleResult`/`SimulationResult`) and receive typed, deterministic facts —
metric deltas, assignment/exception changes, and a lexicographic SO1/SO2 preference where
meaningful — never a persuasive natural-language judgment about which is "better," and never a
silent apples-to-oranges judgment when the two proposals are not comparable.

## 1. Inventory of current metrics/result fields

**What `GenerateScheduleResult`/`SimulationResult` actually carry** (`dispatch_api.services.types`,
`_SchedulingOutcome` base): `metadata: ScheduleMetadata` (`correlation_id`, `generated_at`,
`objective_set`, `input_fingerprint`, `proposal_fingerprint`), `schedule: SchedulingResult`
(`operating_day: date`, `assignments: list[Assignment]`, `exceptions: list[SchedulingException]`),
`validation: ValidationResult` (`valid: bool`, `violations: tuple[...]` — always `valid=True`,
`violations=()` for any object that reached this type, since `_run_pipeline` cannot construct one
otherwise), `explanation: SchedulingExplanation` (`assignment_explanations`,
`exception_explanations`).

**Critical finding: the original `SchedulingRequest` is not retained anywhere on these result
types, and this stage does not require it to be passed separately.** `compare_proposals` derives
every metric and compatibility fact from `metadata` + `schedule` + `explanation` alone. Concretely:

- `Assignment` (`dispatch_api.models`): `trip_id`, `driver_id`, `vehicle_id`,
  `scheduled_pickup_time`, `scheduled_dropoff_time`. **No distance field anywhere.**
- `SchedulingException`: `trip_id`, `violated_constraints: list[ConstraintViolation]`.
- `SchedulingResult.operating_day: date` **is directly retained** — no reconstruction needed;
  operating-day compatibility is a truthful field comparison (section 4).
- `ScheduledTripFact` (`dispatch_api.explanations`): `code: ScheduledFactCode`, `trip_id`,
  `candidate_driver_id`, `candidate_vehicle_id`, `lateness_seconds: int | None` — set only for
  `ScheduledFactCode.APPOINTMENT_LATENESS`. **This is the only place appointment lateness is
  available** — it cannot be recomputed from `schedule` alone, since that would need the original
  `Trip.appointment_time`, which isn't retained. `explanation` must be a required input.
- `UnscheduledTripReason`: `code: UnscheduledReasonCode`, `trip_id`, `candidate_driver_id`,
  `candidate_vehicle_id`, `source_violation: ConstraintViolation | None`.
- **Total trip count is truthfully derivable without the original request**: the independent
  validator's already-enforced partition invariant (`TRIP_SCHEDULED_AND_UNSCHEDULED`/
  `TRIP_MISSING_FROM_RESULT` — `docs/specs/independent-validator.md`) guarantees, for any object
  that passed the validation gate, `{t.trip_id for t in request.trips} ==
  {a.trip_id for a in assignments} | {e.trip_id for e in exceptions}` with the two sets disjoint.
  So `total_trip_count = len(assignments) + len(exceptions)` exactly.
- **No distance metric is truthfully computable.** `TravelEstimate.distance_meters` exists only at
  solve time, inside the travel-time provider's response — `Assignment` never retains it, and
  `SchedulingResult` discards it once `schedule()` returns. Recomputing it would require
  re-querying a live `TravelTimeProvider` this layer has no access to. **No distance metric is
  proposed.**
- **Elapsed assignment time is truthfully computable only in a form that includes any dwell/service
  time.** `Assignment.scheduled_dropoff_time - Assignment.scheduled_pickup_time` is real, retained
  data — but per HC12 it is the entire scheduled window, which may include
  `Trip.dwell_time_minutes` (not retained, so it cannot be subtracted out). Section 5 names this
  metric `total_assignment_elapsed_seconds` and states explicitly it must never be presented as
  travel time, loaded travel time, or driving time.

**Existing typed vocabularies reused, never re-derived**: `ConstraintType`, `UnscheduledReasonCode`,
`ScheduledFactCode` (all unchanged, all imported as-is).

## 2. Proposed comparison package/file structure

New files inside the **existing** `dispatch_api.services` package (this is squarely an application
capability, not a new top-level package):

```
apps/api/src/dispatch_api/services/
  comparison_types.py   # ProposalLike, ProposalCompatibility, ComparisonCompatibilityCode,
                          ProposalMetrics, ProposalMetricsDelta, AssignmentChangeCode,
                          AssignmentChange, ExceptionReasonChangeCode, ExceptionChange,
                          ProposalPreference, ObjectivePreferenceResult, ProposalComparison,
                          COMPARISON_SCHEMA_VERSION
  comparison.py          # compare_proposals() + private metric/diff-computation helpers
```

Edit: `apps/api/src/dispatch_api/services/errors.py` — one new error type,
`InvalidProposalForComparisonError` (section 4). Edit:
`apps/api/src/dispatch_api/services/__init__.py` — new exports.

## 3. Exact public typed contracts

```python
ProposalLike = GenerateScheduleResult | SimulationResult
"""Either concrete application-service result type is an acceptable comparison input --
comparing a real generated proposal against a simulated what-if is the primary intended use
case. The private _SchedulingOutcome base stays private; this is a type alias over the two
public types, not a new class. The original SchedulingRequest is not required as a separate
argument this stage -- see section 1."""

def compare_proposals(baseline: ProposalLike, candidate: ProposalLike) -> ProposalComparison: ...
```

No `travel_time_provider`, no `correlation_id` parameter for the comparison call itself, no
persistence. Pure function of its two inputs — same two proposals always produce an equal
`ProposalComparison` (section 11). Neither input is mutated.

```python
COMPARISON_SCHEMA_VERSION = "v1"


class ComparisonCompatibilityCode(Enum):
    """Structured reasons a comparison is not fully apples-to-apples. Populated whenever the
    matching `same_*` flag on ProposalCompatibility is False -- never inferred, never silent."""

    INPUT_FINGERPRINT_DIFFERS = "input_fingerprint_differs"
    OBJECTIVE_SET_DIFFERS = "objective_set_differs"
    OPERATING_DAY_DIFFERS = "operating_day_differs"
    FINGERPRINT_SCHEMA_VERSION_DIFFERS = "fingerprint_schema_version_differs"


@dataclass(frozen=True)
class ProposalCompatibility:
    """Every flag is a truthful field comparison; comparable_for_objective_preference is the
    single AND of all four -- see section 4 and section 6 for exactly how it gates preference."""

    comparable_for_objective_preference: bool
    same_input_fingerprint: bool
    same_objective_set: bool
    same_operating_day: bool
    same_fingerprint_schema_version: bool
    reasons: tuple[ComparisonCompatibilityCode, ...]  # empty iff comparable_for_objective_preference


@dataclass(frozen=True)
class ProposalMetrics:
    scheduled_count: int
    unscheduled_count: int
    total_trip_count: int
    coverage_percent: float | None            # None when total_trip_count == 0
    total_appointment_lateness_seconds: int
    max_appointment_lateness_seconds: int
    late_trip_count: int                      # trips with lateness_seconds > 0
    vehicles_used_count: int
    drivers_used_count: int
    total_assignment_elapsed_seconds: int
    """sum(dropoff - pickup) across assignments. MAY include passenger/service/dwell time.
    MUST NOT be presented as travel time, loaded travel time, or driving time."""


@dataclass(frozen=True)
class ProposalMetricsDelta:
    baseline: ProposalMetrics
    candidate: ProposalMetrics
    scheduled_count_delta: int
    unscheduled_count_delta: int
    coverage_percent_delta: float | None
    total_appointment_lateness_seconds_delta: int
    max_appointment_lateness_seconds_delta: int
    late_trip_count_delta: int
    vehicles_used_count_delta: int
    drivers_used_count_delta: int
    total_assignment_elapsed_seconds_delta: int
    # every delta is candidate - baseline; no delta is labelled good/bad here (section 6)


class ProposalPreference(Enum):
    CANDIDATE_PREFERRED = "candidate_preferred"
    BASELINE_PREFERRED = "baseline_preferred"
    OBJECTIVE_TIE = "objective_tie"
    NOT_COMPARABLE = "not_comparable"  # withheld -- section 6


@dataclass(frozen=True)
class ObjectivePreferenceResult:
    preference: ProposalPreference
    decided_by: str | None
    """"SO1" | "SO2" | None. None for OBJECTIVE_TIE and for NOT_COMPARABLE."""
    reasons: tuple[ComparisonCompatibilityCode, ...]
    """Populated (equal to compatibility.reasons) only when preference is NOT_COMPARABLE;
    empty otherwise. Never free-text -- the same typed codes as ProposalCompatibility.reasons,
    so a caller never has to parse prose to find out why preference was withheld."""


class AssignmentChangeCode(Enum):
    UNCHANGED = "unchanged"
    VEHICLE_CHANGED = "vehicle_changed"
    DRIVER_CHANGED = "driver_changed"
    PICKUP_TIME_CHANGED = "pickup_time_changed"
    DROPOFF_TIME_CHANGED = "dropoff_time_changed"
    SCHEDULED_TO_UNSCHEDULED = "scheduled_to_unscheduled"
    UNSCHEDULED_TO_SCHEDULED = "unscheduled_to_scheduled"
    STILL_UNSCHEDULED = "still_unscheduled"
    """Necessary addition beyond the approved list: represents a trip unscheduled in both
    proposals, so every trip in the union gets exactly one AssignmentChange with a
    well-defined code set -- without it there would be no code at all for that case."""


@dataclass(frozen=True)
class AssignmentChange:
    trip_id: TripId
    codes: tuple[AssignmentChangeCode, ...]
    """Sorted by AssignmentChangeCode's fixed declaration order (section 7) -- a tuple, not a
    frozenset, specifically so code ordering is a spec-guaranteed property, never an incidental
    property of set/frozenset iteration."""
    baseline_assignment: Assignment | None   # None if unscheduled in baseline
    candidate_assignment: Assignment | None  # None if unscheduled in candidate


class ExceptionReasonChangeCode(Enum):
    UNCHANGED_REASON = "unchanged_reason"
    REASON_ADDED = "reason_added"
    REASON_REMOVED = "reason_removed"
    REASON_SET_CHANGED = "reason_set_changed"


@dataclass(frozen=True)
class ExceptionChange:
    """Only for trips unscheduled in BOTH proposals -- a trip that transitioned between
    scheduled/unscheduled is already fully captured by AssignmentChange's own transition
    codes; this type is not a second place that tracks the same transition."""

    trip_id: TripId
    code: ExceptionReasonChangeCode
    baseline_reason_codes: frozenset[UnscheduledReasonCode]
    candidate_reason_codes: frozenset[UnscheduledReasonCode]


@dataclass(frozen=True)
class ProposalComparison:
    comparison_schema_version: str
    compatibility: ProposalCompatibility
    metrics: ProposalMetricsDelta
    preference: ObjectivePreferenceResult
    assignment_changes: tuple[AssignmentChange, ...]   # sorted by trip_id, section 11
    exception_changes: tuple[ExceptionChange, ...]     # sorted by trip_id, section 11
    baseline_input_fingerprint: str
    candidate_input_fingerprint: str
    baseline_proposal_fingerprint: str
    candidate_proposal_fingerprint: str
    baseline_objective_set: str
    candidate_objective_set: str
    baseline_correlation_id: CorrelationId
    candidate_correlation_id: CorrelationId
    """Copied verbatim from each input's own metadata.correlation_id -- NOT a new correlation
    identity minted for the comparison call itself (section 9/D9)."""
```

## 4. Compatibility rules

**One hard-failure gate** (`InvalidProposalForComparisonError`, new in `errors.py`): either
`baseline.validation.valid` or `candidate.validation.valid` is `False`. This should be structurally
unreachable through normal typed usage — `_run_pipeline` cannot construct a `GenerateScheduleResult`/
`SimulationResult` for a schedule that failed independent validation — so this is cheap defensive
insurance against a caller manually constructing a malformed object, **not** a re-run of
`independent_validator.validate_schedule` (which would duplicate real validation logic for no
benefit; the type boundary already proves it, per the approved decision).

**Everything else proceeds and never raises.** `ProposalCompatibility` records four truthful,
independent field comparisons:

| Flag | Comparison | Code on mismatch |
|---|---|---|
| `same_input_fingerprint` | `baseline.metadata.input_fingerprint == candidate.metadata.input_fingerprint` | `INPUT_FINGERPRINT_DIFFERS` |
| `same_objective_set` | `baseline.metadata.objective_set == candidate.metadata.objective_set` | `OBJECTIVE_SET_DIFFERS` |
| `same_operating_day` | `baseline.schedule.operating_day == candidate.schedule.operating_day` | `OPERATING_DAY_DIFFERS` |
| `same_fingerprint_schema_version` | derived from each `input_fingerprint`'s recorded schema version (see note) | `FINGERPRINT_SCHEMA_VERSION_DIFFERS` |

`comparable_for_objective_preference = same_input_fingerprint and same_objective_set and
same_operating_day and same_fingerprint_schema_version` — the AND of all four. `reasons` collects
every `ComparisonCompatibilityCode` whose flag is `False`, in the fixed declaration order above —
empty exactly when `comparable_for_objective_preference` is `True`.

*Fingerprint-schema-version note*: today only `FINGERPRINT_SCHEMA_VERSION = "v1"` has ever existed,
so `same_fingerprint_schema_version` is always `True` in practice; the flag and code exist so a
future schema-version bump is caught automatically rather than requiring a new comparability
concept later. `compare_proposals` does not parse or store the version out of the fingerprint
string — see implementation note in section 9.

Metric deltas and assignment/exception changes are **always** computed and are always factual
regardless of compatibility — comparing genuinely different inputs (e.g. "simulate adding trip X,
compare against the current real proposal") is a legitimate, intended use case. Only **preference**
(section 6) is withheld on any compatibility mismatch — never silently computed across
non-equivalent proposals.

## 5. Metric definitions

All derived from `schedule` (`Assignment`/`SchedulingException` lists) and `explanation`
(`ScheduledTripFact`/`UnscheduledTripReason`) alone.

| Metric | Formula |
|---|---|
| `scheduled_count` | `len(schedule.assignments)` |
| `unscheduled_count` | `len(schedule.exceptions)` |
| `total_trip_count` | `scheduled_count + unscheduled_count` (provably exact, section 1) |
| `coverage_percent` | `scheduled_count / total_trip_count * 100`, `None` if `total_trip_count == 0` |
| `total_appointment_lateness_seconds` | sum of every `APPOINTMENT_LATENESS` fact's `lateness_seconds` across `explanation.assignment_explanations` |
| `max_appointment_lateness_seconds` | max of the same set, `0` if none |
| `late_trip_count` | count of `APPOINTMENT_LATENESS` facts with `lateness_seconds > 0` |
| `vehicles_used_count` | `len({a.vehicle_id for a in schedule.assignments})` |
| `drivers_used_count` | `len({a.driver_id for a in schedule.assignments})` |
| `total_assignment_elapsed_seconds` | `sum((a.scheduled_dropoff_time - a.scheduled_pickup_time).total_seconds() for a in schedule.assignments)` — **may include dwell/service time; must never be presented as travel time** (section 1) |

Retained (renamed per approval): the elapsed-time metric is kept, since it has a plausible current
product use (understanding total vehicle-committed time), with the explicit, unambiguous name
`total_assignment_elapsed_seconds` and a docstring/field comment stating what it is not.

**"Assignment count" and "exception count" are not separate fields** — mathematically identical to
`scheduled_count`/`unscheduled_count` in this domain model; duplicate fields with different names
for the same numbers would be pointless duplication.

**Declined, with reasons**: deadhead distance, fleet utilization, overtime, cost savings, emissions
savings, and distance — none of the underlying data exists anywhere in the current domain model
(section 1).

## 6. Lexicographic SO1/SO2 preference semantics

```python
def _compute_preference(
    baseline: ProposalMetrics,
    candidate: ProposalMetrics,
    compatibility: ProposalCompatibility,
) -> ObjectivePreferenceResult:
    if not compatibility.comparable_for_objective_preference:
        return ObjectivePreferenceResult(
            ProposalPreference.NOT_COMPARABLE, decided_by=None, reasons=compatibility.reasons
        )
    if candidate.scheduled_count != baseline.scheduled_count:  # SO1
        winner = (
            ProposalPreference.CANDIDATE_PREFERRED
            if candidate.scheduled_count > baseline.scheduled_count
            else ProposalPreference.BASELINE_PREFERRED
        )
        return ObjectivePreferenceResult(winner, decided_by="SO1", reasons=())
    if candidate.total_appointment_lateness_seconds != baseline.total_appointment_lateness_seconds:
        # SO2 -- only reached when SO1 is exactly tied
        winner = (
            ProposalPreference.CANDIDATE_PREFERRED
            if candidate.total_appointment_lateness_seconds < baseline.total_appointment_lateness_seconds
            else ProposalPreference.BASELINE_PREFERRED
        )
        return ObjectivePreferenceResult(winner, decided_by="SO2", reasons=())
    return ObjectivePreferenceResult(ProposalPreference.OBJECTIVE_TIE, decided_by=None, reasons=())
```

**Comparability gate (broadened per approval, D5).** Preference is computed only when
`compatibility.comparable_for_objective_preference` is `True` — i.e. same `input_fingerprint`,
same `objective_set`, same `operating_day`, and same `fingerprint_schema_version`, all four. Any
one mismatch forces `NOT_COMPARABLE` with `reasons` populated from the same typed codes as
`ProposalCompatibility.reasons` — the specific case of two proposals built from different
underlying `SchedulingRequest` content (`INPUT_FINGERPRINT_DIFFERS`) is exactly one of the
conditions this gate catches; it must never silently produce `CANDIDATE_PREFERRED`/
`BASELINE_PREFERRED`/`OBJECTIVE_TIE`.

**When comparable**: exactly two comparisons, in this fixed order — **SO1** (`scheduled_count`,
higher wins) decides first; **SO2** (`total_appointment_lateness_seconds`, lower wins) is consulted
*only* when SO1 is exactly tied; otherwise `OBJECTIVE_TIE`. No SO3. No other metric (vehicle count,
driver count, elapsed time, exception count) ever participates in `preference` — they remain pure,
unranked facts in `ProposalMetricsDelta` regardless of the preference outcome.

## 7. Assignment-change model

One `AssignmentChange` per trip_id present in either proposal's `assignments` or `exceptions` (the
union). For each:

- Both unscheduled → `(STILL_UNSCHEDULED,)` (detail comparison lives in the exception-change model,
  section 8 — not duplicated here).
- Scheduled in baseline only → `(SCHEDULED_TO_UNSCHEDULED,)`.
- Scheduled in candidate only → `(UNSCHEDULED_TO_SCHEDULED,)`.
- Scheduled in both → compare `Assignment.vehicle_id`, `.driver_id`, `.scheduled_pickup_time`,
  `.scheduled_dropoff_time` field-by-field; every difference adds its matching code — **not
  mutually exclusive**, a trip can carry multiple codes at once; no differences at all →
  `(UNCHANGED,)`.

**Stable code ordering (per approval)**: `codes` is a `tuple[AssignmentChangeCode, ...]`, populated
in `AssignmentChangeCode`'s fixed declaration order (`VEHICLE_CHANGED`, `DRIVER_CHANGED`,
`PICKUP_TIME_CHANGED`, `DROPOFF_TIME_CHANGED` — the four that can co-occur, in that order — before
falling back to the mutually-exclusive `UNCHANGED`/`SCHEDULED_TO_UNSCHEDULED`/
`UNSCHEDULED_TO_SCHEDULED`/`STILL_UNSCHEDULED` singletons), never a `frozenset` whose iteration
order is an implementation detail.

`baseline_assignment`/`candidate_assignment` carry the real, unmodified `Assignment` objects
(`None` when unscheduled in that proposal). **No causality is claimed** — `VEHICLE_CHANGED` states
a fact about what differs, never why.

## 8. Exception-change model

Scoped **only** to trips unscheduled in both proposals (a strict subset — transitions are already
fully covered by section 7). For each such trip, collect
`{reason.code for reason in explanation.exception_explanations[trip].reasons}` (a
`frozenset[UnscheduledReasonCode]`) from **both** proposals' `SchedulingExplanation` — the
already-computed, already-refined explanation-layer vocabulary, not a re-derivation from raw
`SchedulingException.violated_constraints`.

Set-difference-based classification (renamed per approval, D7):

- `baseline_reason_codes == candidate_reason_codes` → `UNCHANGED_REASON`.
- `baseline_reason_codes` a proper subset of `candidate_reason_codes` (codes only added, none
  removed) → `REASON_ADDED`.
- `candidate_reason_codes` a proper subset of `baseline_reason_codes` (codes only removed, none
  added) → `REASON_REMOVED`.
- Otherwise (both added and removed, or fully disjoint non-empty sets) → `REASON_SET_CHANGED`.

Human-readable prose (`ConstraintViolation.message`) is never the comparison source of truth — only
the typed `code` sets are compared. Scheduled↔unscheduled transitions remain exclusively
`AssignmentChange` facts (section 7) and are never duplicated here.

## 9. Fingerprint handling

`ProposalComparison` carries `baseline_input_fingerprint`, `candidate_input_fingerprint`,
`baseline_proposal_fingerprint`, `candidate_proposal_fingerprint`, `baseline_objective_set`,
`candidate_objective_set`, `baseline_correlation_id`, `candidate_correlation_id` — every one copied
verbatim from each proposal's own `metadata` fields. **`compare_proposals` never calls
`compute_input_fingerprint`/`compute_proposal_fingerprint`, and never mutates either input.**

Implementation note on `same_fingerprint_schema_version` (section 4): `compute_input_fingerprint`
embeds `fingerprint_schema_version` inside the hashed preimage, not as a separately retrievable
field on `ScheduleMetadata` or the fingerprint string itself — there is no truthful way to recover
which schema version produced a given opaque SHA-256 hex digest after the fact without re-hashing
(which this stage does not do, per the no-recomputation rule). `compare_proposals` therefore treats
`same_fingerprint_schema_version` as `True` whenever both fingerprints were produced by the same
running codebase's `FINGERPRINT_SCHEMA_VERSION` constant (i.e. always `True` in the current single-
version world), and the flag exists so the moment `fingerprint.py` ever adds a second schema
version alongside a way to distinguish them, this comparison can honor it without a contract
change. This is stated explicitly as a known, current limitation, not silently glossed over.

## 10. Combined simulate-and-compare service

**Not added**, confirmed. `simulate_schedule`/`generate_schedule` already exist and are trivially
composable by any caller:

```python
candidate = simulate_schedule(command, provider)
comparison = compare_proposals(baseline, candidate)
```

## 11. Determinism

- **Metrics**: pure arithmetic over already-fixed data.
- **Assignment codes**: fixed declaration-order tuple, never frozenset iteration order (section 7).
- **Assignment/exception changes**: both tuples sorted by `trip_id` (string sort) before return.
- **Preference**: pure comparison over already-computed metric values plus the compatibility gate.
- **Overall**: `compare_proposals(a, b)` called twice with the same two proposal objects always
  returns an equal `ProposalComparison`.

## 12. Human/agent interpretation boundary

`ProposalComparison` exposes only typed facts and typed codes — never a sentence like "candidate is
better." No LLM is added anywhere in this module. A future UI or agent layer, not this stage, is
responsible for turning these facts into a sentence a human reads.

## 13. Versioning

`COMPARISON_SCHEMA_VERSION = "v1"`, included as a field directly on `ProposalComparison` — mirrors
the `FINGERPRINT_SCHEMA_VERSION` precedent: if comparison semantics evolve later (a metric or code
added/removed/redefined), a persisted or rendered comparison must never silently claim the same
semantics as a differently-shaped one. No general API version is created from this — scoped
strictly to `ProposalComparison`'s own shape.

## 14. Testing plan

New file: `apps/api/tests/test_comparison.py`, local builder-function convention matching every
other test file in this project. Covers, at minimum, every scenario the approval specified:

1. Identical proposals: all deltas zero, `OBJECTIVE_TIE`, no non-`UNCHANGED`/`STILL_UNSCHEDULED`
   assignment changes.
2. Same input, SO1 candidate win.
3. Same input, SO1 baseline win.
4. Same input, equal SO1, SO2 candidate win.
5. Same input, equal SO1, SO2 baseline win.
6. True SO1/SO2 objective tie (including with differing vehicle/driver/elapsed metrics, to prove
   they never act as unapproved tie-breakers).
7. Different `input_fingerprint`: metrics/changes still computed; `preference == NOT_COMPARABLE`
   with `INPUT_FINGERPRINT_DIFFERS` in `reasons`.
8. Different `objective_set`: `preference == NOT_COMPARABLE` with `OBJECTIVE_SET_DIFFERS`.
9. Different `operating_day` (an applicable incompatible-semantics case): `preference ==
   NOT_COMPARABLE` with `OPERATING_DAY_DIFFERS`; confirms preference is withheld, not just flagged.
10. Vehicle change.
11. Driver change.
12. Pickup time change.
13. Dropoff time change.
14. Scheduled → unscheduled.
15. Unscheduled → scheduled.
16. Multiple simultaneous assignment-change codes on one trip (e.g. vehicle + pickup time),
    asserting the fixed declaration-order tuple.
17. Exception reason unchanged (`UNCHANGED_REASON`).
18. Exception reason changed — covering `REASON_ADDED`, `REASON_REMOVED`, and
    `REASON_SET_CHANGED` as distinct cases.
19. Deterministic trip/change ordering: `compare_proposals(a, b)` called twice yields equal tuples.
20. Baseline/candidate fingerprints (`input_fingerprint`, `proposal_fingerprint`), `objective_set`,
    and `correlation_id` all copied correctly — proven with a spy/patch on
    `compute_input_fingerprint`/`compute_proposal_fingerprint` asserting zero calls.
21. Neither proposal is mutated (`baseline == baseline_before`, `candidate == candidate_before`
    after the call).
22. Invalid retained `validation.valid is False` on either input raises
    `InvalidProposalForComparisonError` loudly.
23. `total_assignment_elapsed_seconds` naming/semantics: a fixture with a nonzero implied
    dwell-like gap asserts the metric equals the full dropoff-minus-pickup span (proving it is
    never silently narrowed to a "travel time" interpretation) and the field's docstring is
    checked for the required disclaimer language via a static string-presence test.

`tiny`/`normal`/`wheelchair_heavy`/`impossible` sample datasets used for integration coverage only
where they add confidence beyond the hand-built unit fixtures above (e.g. `impossible`'s real
multi-reason exceptions for case 18). `stress` is **not** run in default CI.

## 15. File-by-file implementation plan

- New: `apps/api/src/dispatch_api/services/comparison_types.py`, `comparison.py` (sections 2-9).
- Edit: `apps/api/src/dispatch_api/services/errors.py` — add
  `InvalidProposalForComparisonError(ApplicationServiceError)`.
- Edit: `apps/api/src/dispatch_api/services/__init__.py` — export the new public names.
- New: `apps/api/tests/test_comparison.py` (section 14).
- No changes to `models.py`, `validation.py`, `travel.py`, `constraints.py`, `optimizer.py`,
  `independent_validator.py`, `explanations.py`, `sample_data/`, `production_travel/`,
  `dispatch_api/services/types.py`, `fingerprint.py`, `scheduling.py`, or any existing test file.

## 16. Allowed paths

- New: `apps/api/src/dispatch_api/services/comparison_types.py`,
  `apps/api/src/dispatch_api/services/comparison.py`
- New: `apps/api/tests/test_comparison.py`
- Edit: `apps/api/src/dispatch_api/services/errors.py` (one new error type only)
- Edit: `apps/api/src/dispatch_api/services/__init__.py` (new exports only)
- This file: `docs/specs/simulation-comparison.md`
- No changes to `models.py`, `validation.py`, `travel.py`, `constraints.py`, `optimizer.py`,
  `independent_validator.py`, `explanations.py`, `sample_data/`, `production_travel/`,
  `dispatch_api/services/types.py`, `fingerprint.py`, `scheduling.py`, `pyproject.toml`, or any
  existing test file.

## 17. Verification commands

```bash
cd apps/api && uv run ruff format --check .
cd apps/api && uv run ruff check .
cd apps/api && uv run mypy
cd apps/api && uv run pytest   # fast suite, stress excluded
```

## Approved decisions (record)

- **D1**: `ProposalLike = GenerateScheduleResult | SimulationResult`; `compare_proposals(baseline,
  candidate) -> ProposalComparison`; the original `SchedulingRequest` is not required this stage.
- **D2**: Only `validation.valid is False` hard-fails. Every other mismatch produces a typed
  `ProposalCompatibility` fact and comparison still proceeds. A mismatch is never silently treated
  as apples-to-apples.
- **D3**: Metric set approved with `total_assignment_duration_seconds` renamed to
  `total_assignment_elapsed_seconds`, explicitly documented as possibly including dwell/service
  time and never presentable as travel/driving time. No deadhead/utilization/overtime/financial/
  emissions/cost metrics.
- **D4**: Every metric exposes baseline/candidate/delta; deltas are never labelled good/bad.
- **D5**: Objective preference requires `comparable_for_objective_preference` (same
  `input_fingerprint`, `objective_set`, `operating_day`, `fingerprint_schema_version`) — broadened
  beyond `same_objective_set` alone. Any mismatch yields `NOT_COMPARABLE` with typed `reasons`,
  never a computed preference across non-equivalent proposals. Lexicographic order when comparable:
  SO1 first, SO2 only on an SO1 tie, `OBJECTIVE_TIE` if both tie. Nothing else breaks the tie.
- **D6**: Assignment-change codes as approved (`unchanged`, `vehicle_changed`, `driver_changed`,
  `pickup_time_changed`, `dropoff_time_changed`, `scheduled_to_unscheduled`,
  `unscheduled_to_scheduled`), plus a necessary `still_unscheduled` addition for completeness.
  Multiple codes may co-occur; sorted by fixed declaration order, then by `trip_id`. No causality
  inferred.
- **D7**: Exception-change codes renamed to `unchanged_reason`, `reason_added`, `reason_removed`,
  `reason_set_changed`, computed from `UnscheduledReasonCode` sets, never prose. Scheduled↔
  unscheduled transitions stay exclusively in the assignment-change model.
- **D8**: `COMPARISON_SCHEMA_VERSION = "v1"` added, included on `ProposalComparison`. No general API
  version created from it.
- **D9**: No new correlation ID minted for `compare_proposals`. Both proposals' own
  `metadata.correlation_id` values are preserved on `ProposalComparison` alongside their
  fingerprints and objective sets.
- **D10**: No combined `simulate_and_compare` service. Callers compose
  `simulate_schedule`/`generate_schedule` with `compare_proposals` directly.
- **Operating-day compatibility**: `SchedulingResult.operating_day` is directly retained on both
  result types, so `same_operating_day` is a truthful field comparison — no reconstruction or
  fabrication needed.
- **Validation**: `compare_proposals` does not re-run independent validation; it defensively checks
  only the retained `validation.valid` flag, since the result types are only constructible after
  passing that gate through the application-service pipeline.

## Out of scope

- SO3 or any objective change. HC1-HC13 or `evaluate_pairing_sequence` semantic changes.
- Rebuilding simulation/dry-run (`simulate_schedule` already exists and is unmodified by this spec).
- HTTP/FastAPI routes, database/persistence, approval storage, CSV import, frontend, auth,
  agents/MCP, vendor connectors, billing, or new optimizer objectives.
- Cost/financial optimization, deadhead/vehicle-count optimization, emissions/utilization metrics.
- Natural-language comparison summaries or any LLM involvement.
- A combined `simulate_and_compare` convenience function (D10).
- Persisting or approving a `ProposalComparison` (future stages, once persistence/approval exist).

## Human-stop conditions

Stop before implementation if the plan requires changing HC1-HC13, `evaluate_pairing_sequence`,
SO1/SO2, or solver settings; changing any existing public scheduling/explanation/application-service
model; adding a new dependency; introducing an LLM-based judgment of proposal quality; or changing
product/architecture scope.
