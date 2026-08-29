# Manual Overrides Stage — Typed Operator Overrides, Deterministic Revalidation, Re-simulation

## Status

**Approved for implementation, with the modifications recorded in "Approval decisions" below.**
Written for the `manual-overrides` build-plan stage per its BUILD_PLAN scope: "Implement typed
manual overrides followed by deterministic revalidation and re-simulation."

## Approval decisions

The proposal below (sections 1-21) was approved as drafted **except** for the following explicit
modifications, which take precedence over the corresponding section wherever they conflict:

- **Q1 (V1 override-type completeness) — confirmed.** The nine change types in section 2 are the
  complete V1 set; section 1's "deliberately excluded" list stays deferred, none pulled in.
- **Q2 (inline vs. separate comparison) — confirmed.** The override endpoint returns only the
  override result; the frontend makes the existing, separate `/compare` call (section 9/15).
- **Q3 (audit schema) — confirmed, `audit_events` unchanged**, plus one narrowing beyond the
  original draft: see "Failed-override traceability" below, which changes what section 10
  proposed.
- **Q4 (stale-baseline mechanism) — confirmed.** A required `baseline_proposal_fingerprint` body
  field (section 14), not a real HTTP `If-Match` header.
- **Q5 (persistence, confirmed necessary) — confirmed.** One new `manual_overrides` table, with
  the narrowed write condition below.
- **Q6 (Idempotency-Key requirement) — MODIFIED, not confirmed as drafted.** Section 12's original
  recommendation ("stay optional, matching `/generate`/`/simulate`") is **overridden**: the
  `Idempotency-Key` header is **required** on `POST /v1/schedules/{proposal_id}/overrides/
  simulate`. Reason: this operation creates a durable `manual_overrides` trace, a persisted
  simulation proposal, and a success audit record in one call — a client/network retry without a
  supplied key must not be allowed to silently create a second override trace and a second
  simulation proposal for what was one operator action. A missing header is rejected at the HTTP
  boundary (`422 REQUEST_SCHEMA_INVALID`, FastAPI's own required-header validation — no new error
  code needed for the missing-header case itself). The frontend generates one idempotency key per
  distinct operator submission, reuses it verbatim for a retry of that exact submission, and
  replaces it only when the operator changes the command and intentionally resubmits (section 15).

**Failed-override traceability — narrows section 10.** Section 10 as drafted proposed inserting a
`manual_overrides` row for *every* override attempt, successful or not (`resulting_simulation_
proposal_id` nullable, `outcome` recording the failure kind). That is replaced by the smallest
truthful model: a `manual_overrides` row is written **only for a successful** override (structural
pass clean, `simulate_schedule()` succeeds, persistence commits) — `resulting_simulation_
proposal_id` is therefore **NOT NULL**, and `outcome`/`error_code` are always `"success"`/`NULL`
today (the columns stay, nullable, for forward compatibility only — not fabricated data). A
rejected attempt (structural error, stale baseline, IV1-IV9 rejection, optimizer/validation/
explanation failure, or a persistence failure) is recorded only via a best-effort `audit_events`
row (`event_type="manual_override_failed"`, `outcome="failure"`, the mapped `error_code`) —
exactly the existing best-effort failure-audit pattern `/generate`/`/simulate` already use. No
durable `manual_overrides` row is required for every invalid user typo.

**Error code naming — narrows/replaces section 16.** The approved error contract uses these exact
codes (not the placeholder names section 16 originally drafted):

| Failure | Status | Code |
|---|---|---|
| Baseline proposal not found | 404 | `BASELINE_PROPOSAL_NOT_FOUND` |
| Baseline fingerprint mismatch | 409 | `BASELINE_PROPOSAL_MISMATCH` |
| Idempotency key reused with a materially different request | 409 | `IDEMPOTENCY_KEY_CONFLICT` (existing, unchanged) |
| Override target does not exist | 422 | `OVERRIDE_TARGET_NOT_FOUND` |
| Conflicting/otherwise structurally invalid override command | 422 | `OVERRIDE_INVALID` |
| Unsupported override type (unrecognized `change_type` discriminator) | 422 | `OVERRIDE_UNSUPPORTED` |
| Malformed HTTP body (including a missing required `Idempotency-Key` header) | 422 | `REQUEST_SCHEMA_INVALID` (existing, unchanged) |
| Derived request fails IV1-IV9 | 422 | `DERIVED_SCHEDULE_COMMAND_INVALID` (distinct from `/generate`'s `SCHEDULE_COMMAND_INVALID`, so a caller can tell "your override produced an invalid request" apart from "you submitted an invalid request directly") |
| Optimizer/validation/explanation internal failure | 500 | `SCHEDULE_GENERATION_FAILED` / `SCHEDULE_VALIDATION_FAILED` / `EXPLANATION_GENERATION_FAILED` (existing, unchanged) |
| Persistence failure after a successful simulation | 500 | `PERSISTENCE_FAILED` (existing, unchanged) |
| Anything else unexpected | 500 | `INTERNAL_ERROR` (existing, unchanged) |

`OVERRIDE_TARGET_NOT_FOUND`/`OVERRIDE_INVALID`/`DERIVED_SCHEDULE_COMMAND_INVALID` all populate the
existing `ErrorDetailDTO.details` field (previously unused by every other endpoint) with the
specific structural-error/IV-violation list — additive: `ApiError` gained an optional `details`
field, threaded through the existing error envelope unchanged in shape.

## Goal

Let an operator make a small, explicit, typed, traceable change to an existing scheduling proposal
without bypassing the deterministic scheduling/validation pipeline and without mutating the
original persisted proposal. The flow is exactly:

```text
baseline proposal (persisted, immutable)
      |
typed ManualOverrideRequest (baseline_proposal_id + baseline_proposal_fingerprint + changes)
      |
apply_manual_overrides()  -- pure, deterministic, structural only, no I/O, no optimizer call
      |
derived SchedulingRequest
      |
dispatch_api.services.simulate_schedule()  -- existing, unmodified: IV1-IV9 -> optimizer ->
      |                                        independent_validator -> explanations
new SimulationResult
      |
persisted as a new "simulated" proposal (existing scheduling_requests/proposals tables, unchanged
      |  schema, existing repository functions)
      |
frontend calls the existing POST /v1/schedules/compare(baseline_proposal_id, new_proposal_id)
```

No direct patching of `SchedulingResult`. No new hard constraint, solver objective, or forced-
assignment mechanism. No approval/execution semantics — the result is a `SimulationResult`,
identical in kind to any other simulation.

## 1. Inventory of currently editable `SchedulingRequest` fields

Read directly from `dispatch_api/models.py` (unmodified) and cross-checked against
`dispatch_api/validation.py`'s IV1-IV9 and `dispatch_api/constraints.py`'s HC1-HC13 — nothing
assumed.

**Category A — already expressible as a deterministic modification to an existing field, no new
canonical concept needed:**

| Requested override | Field | Notes |
|---|---|---|
| Trip pickup window | `Trip.pickup_window: TimeWindow` | Required field; a new window replaces it wholesale. |
| Trip dropoff window | `Trip.dropoff_window: TimeWindow \| None` | Optional; override can set or clear it. |
| Trip appointment time | `Trip.appointment_time: datetime \| None` | Optional; override can set or clear it. |
| Trip required vehicle type | `Trip.required_vehicle_type: VehicleType` | Changing it may make the trip newly (in)compatible with vehicles — that is exactly what re-validation/re-simulation is for, not the override's job to pre-judge. |
| Trip passenger count | `Trip.passenger_count: int` | IV1 (`>= 1`) is canonical, not structural — not duplicated here. |
| Trip wheelchair passenger count | `Trip.wheelchair_passenger_count: int` | IV2 (`0 <= n <= passenger_count`) is canonical, not structural. |
| Trip inclusion/exclusion | Removing an entry from `SchedulingRequest.trips` | See section 21 discussion — no domain-model "inactive" field is added; the domain model has no such concept and none is invented. |
| Vehicle availability window | `Vehicle.availability_window: TimeWindow` | |
| Driver shift | `Driver.shift: TimeWindow` | |

**Category B — would require a new canonical/solver concept (a new hard constraint or solver
variable), not just a `SchedulingRequest` field change:**

| Requested override | Why it's Category B |
|---|---|
| Force trip onto a specific driver/vehicle (locked assignment) | `Trip` has no field referencing a pairing; `DriverVehiclePairing` values are today's fixed, pre-approved *candidate* pairings the optimizer chooses among per `docs/PROJECT_DECISIONS.md`'s `fixed-driver-vehicle-pairings` decision — there is no "this trip must resolve to this pairing" input concept anywhere in the model or `optimizer.py`. Adding one means a new pre-solve constraint (effectively an "HC14"). |
| Force an exact pickup time (not just a window) | HC6 (`constraints.py`) only ever checks a *window*; `optimizer.py` treats pickup time as a solver decision variable within that window. Pinning it to one exact value needs new solver-side fixing logic. |
| Lock an assignment across re-simulation | No such concept exists; the optimizer re-decides every assignment on every solve. Locking one would need new solver-side variable-fixing logic, symmetric to the point above. |

**Category C — not currently representable, and not a real field at all (distinct from Category
B, which is "real but needs new solver logic"):**

| Requested override | Why it's Category C |
|---|---|
| "Fixed driver/vehicle pairing availability" | `DriverVehiclePairing` has no availability/time-window field of its own — only `start_location`/`end_location` (routing facts). The two real levers that *do* express "this pairing is unavailable for a period" are `Driver.shift` and `Vehicle.availability_window` individually (both Category A) — an operator wanting to express "this pairing is out for this window" should narrow the driver's shift or the vehicle's availability window, not a nonexistent pairing-level field. |
| Add a brand-new trip | Not an "override" of existing data — it requires supplying every required `Trip` field (id, both locations, pickup window, passenger counts, required vehicle type, ...), which is materially a new-data-entry capability the existing CSV re-import flow (`docs/specs/frontend.md` section 11) already covers honestly. Inventing a second way to add trips here would duplicate that capability with a different, smaller-fidelity form. |

**Technically expressible but deliberately excluded from V1 for minimality** (see section 2):
`Trip.required_driver_qualifications`, `Trip.max_ride_minutes`, `Trip.dwell_time_minutes`,
`Trip.return_trip_id`, `Vehicle.seat_capacity`/`wheelchair_capacity`, `Driver.qualifications`/
`qualified_vehicle_types`, and re-pairing (changing a `DriverVehiclePairing`'s `driver_id`/
`vehicle_id`). Each is mechanically identical in kind to an already-included V1 override (a field
replacement) — omitted only to keep the V1 change-type union small, not because they are harder.
Flagged as approval question Q1 in case any should be pulled into V1 now instead of deferred.

## 2. Proposed V1 override types

Nine change types, matching Category A exactly and closely tracking the examples already named in
the originating request:

1. `TripPickupWindowOverride`
2. `TripDropoffWindowOverride` (nullable — may clear an existing dropoff window)
3. `TripAppointmentTimeOverride` (nullable — may clear an existing appointment time)
4. `TripRequiredVehicleTypeOverride`
5. `TripPassengerCountOverride`
6. `TripWheelchairPassengerCountOverride`
7. `TripExclusionOverride` (remove the trip from the derived request)
8. `VehicleAvailabilityWindowOverride`
9. `DriverShiftOverride`

No forced assignment, no locked pickup time, no locked assignment (Category B — see section 22).
No pairing "availability" (Category C). No new trip creation (Category C).

## 3. Explicit unsupported override types

Returned as a typed, stable `OVERRIDE_UNSUPPORTED` error (section 16), never partially applied,
never silently ignored:

- Forced driver/vehicle assignment, forced exact pickup time, locked assignment (Category B —
  require new solver logic; explicitly analyzed, not implemented, per the originating request's
  instruction).
- Pairing-level "availability" (Category C — not a real field; the error message directs the
  operator to the driver-shift/vehicle-availability overrides that already express the same
  practical intent).
- Adding a new trip (Category C — use CSV re-import instead).
- Any field not in the nine-type V1 list above (e.g. `max_ride_minutes`, re-pairing) — not
  representable in V1, deferred per section 1's "deliberately excluded" list, not silently
  accepted.

## 4. Exact typed override command/result contracts

New module `dispatch_api/overrides.py` (a single file, matching the granularity of sibling modules
like `validation.py`/`explanations.py` — not a package, since this stage's scope does not need
one). Domain-layer types only; no I/O, no Pydantic here (mirrors `dispatch_api.models`' own
plain-dataclass convention).

```python
@dataclass(frozen=True)
class TripPickupWindowOverride:
    trip_id: TripId
    new_pickup_window: TimeWindow

@dataclass(frozen=True)
class TripDropoffWindowOverride:
    trip_id: TripId
    new_dropoff_window: TimeWindow | None  # None clears it

@dataclass(frozen=True)
class TripAppointmentTimeOverride:
    trip_id: TripId
    new_appointment_time: datetime | None  # None clears it

@dataclass(frozen=True)
class TripRequiredVehicleTypeOverride:
    trip_id: TripId
    new_required_vehicle_type: VehicleType

@dataclass(frozen=True)
class TripPassengerCountOverride:
    trip_id: TripId
    new_passenger_count: int

@dataclass(frozen=True)
class TripWheelchairPassengerCountOverride:
    trip_id: TripId
    new_wheelchair_passenger_count: int

@dataclass(frozen=True)
class TripExclusionOverride:
    trip_id: TripId

@dataclass(frozen=True)
class VehicleAvailabilityWindowOverride:
    vehicle_id: VehicleId
    new_availability_window: TimeWindow

@dataclass(frozen=True)
class DriverShiftOverride:
    driver_id: DriverId
    new_shift: TimeWindow

OverrideChange = (
    TripPickupWindowOverride | TripDropoffWindowOverride | TripAppointmentTimeOverride
    | TripRequiredVehicleTypeOverride | TripPassengerCountOverride
    | TripWheelchairPassengerCountOverride | TripExclusionOverride
    | VehicleAvailabilityWindowOverride | DriverShiftOverride
)

@dataclass(frozen=True)
class OverrideChangeFact:
    """Factual before/after data only -- never a causal claim (section 12)."""
    change_code: str        # e.g. "TRIP_PICKUP_WINDOW_CHANGED", "TRIP_EXCLUDED"
    entity_type: str        # "trip" | "vehicle" | "driver"
    entity_id: str
    old_value: str          # safe, deterministic string form (ISO window, enum .value, int, ...)
    new_value: str | None   # None only for TRIP_EXCLUDED

@dataclass(frozen=True)
class OverrideStructuralError:
    code: str                # "OVERRIDE_TARGET_NOT_FOUND" | "OVERRIDE_CONFLICTING_CHANGE"
    entity_type: str
    entity_id: str
    message: str

@dataclass(frozen=True)
class OverrideApplicationResult:
    derived_request: SchedulingRequest | None   # None iff structural_errors is non-empty
    change_facts: tuple[OverrideChangeFact, ...]
    structural_errors: tuple[OverrideStructuralError, ...]
```

`ManualOverrideRequest`/response *envelope* types (correlation id, reason, baseline identity) live
at the API DTO layer (section 13), not in this domain module — mirrors how `ScheduleCommand`
carries `correlation_id` but the domain `SchedulingRequest` itself does not.

## 5. Immutable apply-overrides algorithm

`apply_manual_overrides(baseline: SchedulingRequest, changes: tuple[OverrideChange, ...]) ->
OverrideApplicationResult` — pure, deterministic, **never calls the optimizer or any
`dispatch_api.services` function**, **never mutates `baseline` or any of its nested dataclasses in
place** (every `Trip`/`Vehicle`/`Driver`/`SchedulingRequest` is frozen already; a changed entity is
produced via `dataclasses.replace(...)`, and `SchedulingRequest.trips`/`vehicles`/`drivers` are
rebuilt as new lists with the replaced entries substituted by id).

Two internal passes, mirroring the two-pass structural/canonical split already established and
approved for the CSV connector (`docs/specs/csv-import.md` section 10):

1. **Structural pass** (this function's own responsibility):
   - Every change's target id (`trip_id`/`vehicle_id`/`driver_id`) must exist in `baseline` —
     otherwise `OVERRIDE_TARGET_NOT_FOUND`.
   - No two changes may target the same `(entity_type, entity_id)` when either of them is a
     `TripExclusionOverride` (excluding and simultaneously editing the same trip is contradictory).
     Two *different* non-exclusion changes to the *same* entity (e.g. pickup-window **and**
     dropoff-window changes to the same trip) are **not** a conflict — a legitimate combined edit.
     Two changes of the **identical** change type targeting the same entity **are** a conflict
     (e.g. two `TripPickupWindowOverride` for the same `trip_id`) — otherwise which one "wins"
     would be arbitrary. Either case reported as `OVERRIDE_CONFLICTING_CHANGE`.
   - Accumulate every structural error found (do not stop at the first) — the whole command is
     atomic: if `structural_errors` is non-empty, `derived_request` is `None` and **no partial
     application occurs** (matching the originating request's explicit atomicity instruction).
2. **No canonical pass inside this function.** IV1-IV9 (`passenger_count >= 1`, window ordering,
   reference integrity, pairing cardinality, etc.) are **not** re-checked here — they are checked
   exactly once, by the existing, unmodified `validate_scheduling_request()`, which
   `simulate_schedule()` already calls internally as its own first pipeline step (section 7).
   Duplicating IV1-IV9 inside `apply_manual_overrides` would be exactly the kind of business-rule
   duplication CLAUDE.md and every prior stage's spec have consistently avoided.

`OverrideChangeFact`s are captured during the structural pass, one per successfully-applied change,
using the pre-change value read directly off `baseline` (never inferred, never re-derived).

## 6. Baseline input reconstruction

**The full canonical `SchedulingRequest` can already be losslessly reconstructed from persisted
data — confirmed by reading the actual persistence code, not assumed:**

- `SchedulingRequestRow.canonical_request_json` (`dispatch_api/api/persistence/models.py`) is
  populated by `canonicalize(request)` (`dispatch_api/services/canonical.py`), a fully generic
  recursive dataclass serializer (every field of every nested dataclass, enums to `.value`, sets to
  a sorted list, datetimes to ISO strings) — **not** a partial/summary projection. Nothing about
  the original `SchedulingRequest` is lost.
- `ProposalRow.input_fingerprint` is a foreign key into `scheduling_requests.input_fingerprint`, so
  any persisted proposal's exact input row is reachable in one lookup.

**The gap is code, not data**: no `scheduling_request_from_json()` function exists yet (confirmed
by grep — zero results). `dto/schedule_result.py` already established the exact pattern needed
(`schedule_result_from_json`, `explanation_from_json` — hand-written canonical-JSON-to-domain
reconstructors, used today by `/compare`'s own trust boundary). This spec adds one more function of
the same shape, to the same file, for the same reason:

```python
def scheduling_request_from_json(payload: dict[str, object]) -> SchedulingRequest: ...
```

A second small gap: `dispatch_api/api/persistence/repository.py` has `get_proposal(session,
proposal_id)` but no equivalent `get_scheduling_request(session, input_fingerprint)`. One new,
trivial repository function (a `session.get(SchedulingRequestRow, input_fingerprint)` one-liner,
mirroring `get_proposal`'s own shape) closes it.

**Trust boundary, matching `/compare`'s existing, already-approved design exactly**: the override
endpoint accepts a `baseline_proposal_id` (+ `baseline_proposal_fingerprint`, section 14) — **never**
a client-submitted `SchedulingRequest`. The baseline is always reconstructed from the server's own
canonical storage. This is not a new trust rule; it is the same one `/compare` already enforces,
applied to a second reconstruction need (input, not just result).

Both baseline reconstructions needed by this flow are then fully covered:
- **Baseline input** (to apply overrides against): new `scheduling_request_from_json()` +
  `get_scheduling_request()` (above).
- **Baseline result** (to pass into `compare_proposals`, if inline comparison is approved — section
  9): the *existing*, unmodified `proposal_row_to_domain_result()` (`dto/schedule_result.py`)
  already does exactly this from a `ProposalRow`'s own stored columns — no new code needed for this
  half.

**No schema change is required for reconstruction** — see section 18 for the (separate, smaller)
schema question around traceability persistence.

## 7. Structural/canonical validation boundary

Exactly as established in section 5: `apply_manual_overrides()` performs structural checks only
(target existence, intra-command conflicts). It never re-implements IV1-IV9. The derived
`SchedulingRequest` — once structurally valid — flows into `simulate_schedule(ScheduleCommand(
request=derived_request, correlation_id=...), travel_time_provider)` completely unchanged from how
every other caller already uses it; `simulate_schedule`'s existing internal pipeline (IV1-IV9 ->
optimizer -> independent validator -> explanations) is not touched, not duplicated, and not
bypassed. If IV1-IV9 rejects the derived request (e.g. an operator's `TripPassengerCountOverride`
sets `passenger_count` to `0`), the existing `InvalidScheduleCommandError` surfaces exactly as it
does for any other `/simulate` caller today (section 16).

## 8. Simulation orchestration

**No new function is added to `dispatch_api.services`.** The override endpoint's router calls,
in order: (1) load and validate the baseline (section 6/14), (2) `apply_manual_overrides()`
(section 5, pure, no I/O), (3) on structural success, `simulate_schedule()` (existing, unmodified),
(4) persist the resulting `SimulationResult` as a new `proposals` row using the *existing*
`upsert_scheduling_request`/`insert_proposal` repository functions, exactly the same call shape
`routers/schedules.py`'s `_service_call` already uses for `/simulate` — no new persistence function
is needed for this part. `generate_schedule()` is never called from this flow — an override is
always exploratory (section 10), matching the already-approved architecture (`ScheduleCommand`
shared, `GenerateScheduleResult`/`SimulationResult` stay distinct types by construction, so a
simulation can never be mistaken for a generated proposal).

## 9. Comparison semantics

**No new comparison concept is needed — the existing one already does the job.** An override, by
construction, always changes at least one field, so the derived request's canonical JSON differs
from the baseline's, so `input_fingerprint` always differs, so
`compatibility.same_input_fingerprint` is always `false`, so `comparable_for_objective_preference`
is always `false`, so `preference.preference` is always `"not_comparable"` — exactly the outcome
the originating request anticipated. This is not a gap: `compare_proposals` was explicitly designed
(`docs/PROJECT_DECISIONS.md`'s "Proposal comparison" section) to always return factual metric
deltas and assignment/exception changes regardless of comparability, withholding only the SO1/SO2
preference. That is precisely "the changed-input impact comparison" the originating request asks
whether a new concept is needed for — it already exists, unmodified, and needs no widening of the
comparability rule.

**Recommendation (approval question Q2): the override endpoint does *not* inline a comparison in
its own response.** It returns the override result (change facts + new simulation proposal, both
already carrying real, persisted `proposal_id`s). The frontend then calls the *already-existing*
`POST /v1/schedules/compare` with `(baseline_proposal_id, new_proposal_id)` — precisely the same
call it already makes for any other two held proposals (`docs/specs/frontend.md` section 12) — and
renders the result with the *already-existing* `ComparisonView` component, unmodified. Zero new
comparison code, zero new response-shape duplication. The alternative (inlining a full
`ProposalComparisonResponseDTO` inside the override response) is flagged as the explicit
alternative in Q2, not dismissed — it would save one HTTP round trip at the cost of duplicating an
already-well-tested response shape.

## 10. Traceability/persistence decision

**Yes — add one minimal `manual_overrides` table.** BUILD_PLAN's own words are "typed, **traceable**
operator changes"; traceability across sessions/support requests genuinely requires durable,
structured storage, not just an in-memory response the operator's browser tab happens to hold
(the frontend stage's own workspace state is explicitly ephemeral — `docs/PROJECT_DECISIONS.md`'s
`frontend-state-is-ephemeral` decision — so nothing else preserves this fact once the tab closes).
This mirrors the existing four-table schema's own portable-column-types discipline exactly (no
event-sourcing system, no generic audit-log framework).

**Approved schema (narrowed from the original draft — see "Approval decisions" above,
"Failed-override traceability"): a row is written only for a successful override**, so
`resulting_simulation_proposal_id` is `NOT NULL`, not nullable as first drafted:

```python
class ManualOverrideRow(Base):
    __tablename__ = "manual_overrides"

    override_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    baseline_proposal_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("proposals.proposal_id"), nullable=False)
    baseline_proposal_fingerprint: Mapped[str] = mapped_column(Text, nullable=False)
    resulting_simulation_proposal_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("proposals.proposal_id"), nullable=False)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    correlation_id: Mapped[str] = mapped_column(Text, nullable=False)
    actor_id: Mapped[str | None] = mapped_column(Text, nullable=True)   # always NULL, no auth yet
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    override_command_json: Mapped[object] = mapped_column(JSON, nullable=False)  # canonicalize(changes)
    outcome: Mapped[str] = mapped_column(Text, nullable=False)  # always "success" today -- see below
    error_code: Mapped[str | None] = mapped_column(Text, nullable=True)  # always NULL today -- see below
```

A rejected attempt (stale baseline, structural error, IV1-IV9 rejection, optimizer/validation/
explanation failure, or a persistence failure) does **not** get a `manual_overrides` row — only a
best-effort `audit_events` row (section 11), matching how `/generate`/`/simulate` already record a
failed *attempt* without a `proposals` row for it. `outcome`/`error_code` stay on this table only
for forward compatibility (a future stage recording rejected attempts here would not need a schema
migration to add them) — populating them with anything but `"success"`/`NULL` today would be
fabricated data, so they never are. No event-sourcing, no versioned command log — at most one row
per successful override.

## 11. Audit decision

**Reuse the existing `audit_events` table unchanged — no new column.** One new `event_type` value
per outcome (`"manual_override_simulated"` on success, `"manual_override_failed"` on any failure),
using the *existing* `insert_audit_event()` repository function and the *existing* columns exactly
as `/generate`/`/simulate`/`/compare` already populate them: `proposal_id` = the resulting
simulation proposal (`NULL` on failure), `correlation_id` = the same correlation id recorded on the
`manual_overrides` row (the join key back to the fuller override record when needed), `actor_id`
remains `NULL` (no auth exists). This is the "no schema change for audit" option; see approval
question Q3 for the alternative (adding `baseline_proposal_id`/`override_id` columns directly to
`audit_events` for join-free querying) if a reviewer prefers more directly-queryable audit rows.

## 12. Idempotency decision

**Reuse the existing `Idempotency-Key` mechanism unchanged — no second idempotency system —
but require the header on this endpoint (Q6, MODIFIED, see "Approval decisions" above).** The
override endpoint accepts the same `Idempotency-Key` header `/generate`/`/simulate` already accept
(they leave it optional; this endpoint requires it), and calls the *existing* `claim_idempotency_
key`/`settle_idempotency_key` repository functions identically. The idempotency fingerprint is
`sha256_hex(...)` over a payload of the baseline proposal id, baseline proposal fingerprint,
canonical override changes, and reason (the *existing* `canonicalize`/`sha256_hex` utilities,
already fully generic — no new hashing logic). Same key + identical override request → replay the
stored response. Same key + a materially different override request → `409
IDEMPOTENCY_KEY_CONFLICT` (the existing code, unchanged). A missing header is rejected structurally
(`422 REQUEST_SCHEMA_INVALID`) before any of this runs.

## 13. API endpoint decision

**`POST /v1/schedules/{proposal_id}/overrides/simulate`**, `operation_id="simulateManualOverrideV1"`
— matching the existing `/v1/schedules/*` prefix and the existing `<verb>ScheduleV1`-style
operation-id convention (`generateScheduleV1`/`simulateScheduleV1`/`compareSchedulesV1`).
`{proposal_id}` in the path *is* `baseline_proposal_id` — not duplicated in the body.

```python
class ManualOverrideRequestDTO(BaseModel):
    model_config = {"extra": "forbid"}
    baseline_proposal_fingerprint: str
    changes: list[OverrideChangeDTO]  # non-empty; discriminated union, section 4's 9 DTOs
    reason: str | None = None

class OverrideChangeFactDTO(BaseModel):
    change_code: str
    entity_type: str
    entity_id: str
    old_value: str
    new_value: str | None

class ManualOverrideResponseDTO(BaseModel):
    override_id: uuid.UUID
    baseline_proposal_id: uuid.UUID
    simulation_proposal: ScheduleProposalResponseDTO  # the existing DTO, unmodified
    change_facts: list[OverrideChangeFactDTO]
```

**`Idempotency-Key` is a required header on this endpoint** (Q6, MODIFIED — section 12/"Approval
decisions"), unlike `/generate`/`/simulate` where it stays optional.

`OverrideChangeDTO` is a Pydantic discriminated union over the 9 V1 change types (a `change_type:
Literal[...]` tag per variant, e.g. `"trip_pickup_window"`, `"trip_exclusion"`), each with a
`to_domain()` mirroring the existing `TripDTO.to_domain()` pattern exactly — not a generic JSON
Patch shape (per the originating request's explicit prohibition).

The router calls exactly: `get_proposal` → fingerprint check (section 14) → `get_scheduling_request`
+ `scheduling_request_from_json` (section 6) → `apply_manual_overrides` (section 5) →
`simulate_schedule` (section 8) → `upsert_scheduling_request`/`insert_proposal` (existing) →
`insert_audit_event`/insert `ManualOverrideRow` (sections 10-11). No CRUD endpoints for overrides —
no `GET`/`PATCH`/`DELETE` on `manual_overrides`, matching the originating request's explicit
instruction.

## 14. Stale-baseline protection

`baseline_proposal_fingerprint` is **required** in the request body. The router loads the
`ProposalRow` by the path's `proposal_id`; if not found, `404 BASELINE_PROPOSAL_NOT_FOUND` (a
new, endpoint-specific error helper alongside the existing generic `proposal_not_found()` helper
`/compare` uses — see "Approval decisions" above for the approved code naming). If found, the
row's own `proposal_fingerprint` is compared against the request's `baseline_proposal_fingerprint`;
a mismatch is `409 BASELINE_PROPOSAL_MISMATCH` — the operator's UI held a stale view of the
proposal (e.g. it changed identity in a way the client's cached copy didn't reflect) and must
reload before overriding. Never silently substitutes a different proposal. This is a body-field
comparison, matching this project's existing body-centric DTO style (`/compare`'s `baseline_
proposal_id`/`candidate_proposal_id` are body fields, not headers) rather than a real HTTP
`If-Match`/ETag mechanism (Q4, confirmed as drafted).

## 15. Frontend UX

Minimal additions to the existing `apps/web` workspace (`docs/specs/frontend.md`), not implemented
this turn:

- A "Simulate change" action next to each held proposal's inspect view (`ProposalActions.tsx` area).
- A small `OverridePanel`/`OverrideForm`: pick one of the 9 supported change types, pick the target
  entity from the currently-inspected proposal's own baseline data (trip/vehicle/driver ids shown,
  never free-typed against an unknown id), enter the new value, an optional reason field, submit.
- On submit: call the new endpoint with the currently-inspected proposal's `proposal_id` +
  `proposal_fingerprint` (already held in workspace state, per `docs/PROJECT_DECISIONS.md`'s
  `frontend-state-is-ephemeral`/proposal-identity decisions) as the baseline.
- On success: show the returned `change_facts` (old → new, per change), add the new simulation
  proposal to the workspace's held-proposals list (exactly like a normal `/simulate` result — same
  `ProposalBadge` "Simulation — not executed" treatment, section 10 no execution language), then
  call the *existing* `compareSchedules()` against `(baseline_proposal_id, new proposal_id)` and
  render with the *existing* `ComparisonView` — no new comparison UI.
- On an unsupported-override or structural error: render the existing typed-`ApiError` `Alert`
  pattern with the specific `OVERRIDE_UNSUPPORTED`/`OVERRIDE_TARGET_NOT_FOUND`/`OVERRIDE_INVALID`
  details (section 16, "Error code naming" in "Approval decisions"), not a generic message.
- The operator's browser generates the required `Idempotency-Key` (Q6, MODIFIED) — one key per
  distinct submitted command, reused verbatim across a retry of that same command, replaced when
  the operator changes a field and resubmits.
- No spreadsheet-style inline editing across the whole schedule table. No drag/drop.

## 16. Error model

Reuses the existing `ErrorResponseDTO`/`ApiError` envelope (`code`/`message`/`correlation_id`/
`details`) throughout — no raw internal exception is ever exposed. `ApiError` gained an optional
`details: dict[str, object] | None` field (additive; every pre-existing caller still omits it) so
this endpoint can populate structured detail the way `/generate`/`/simulate` never needed to.

**Table below reflects the approved codes ("Error code naming" in "Approval decisions" above) —
not the placeholder names originally drafted in this section.**

| Failure | Status | Code | Source |
|---|---|---|---|
| Baseline proposal not found | 404 | `BASELINE_PROPOSAL_NOT_FOUND` | New helper, alongside (not replacing) the existing `proposal_not_found()`/`PROPOSAL_NOT_FOUND` `/compare` uses. |
| Baseline fingerprint mismatch | 409 | `BASELINE_PROPOSAL_MISMATCH` | New — section 14. |
| Override target does not exist | 422 | `OVERRIDE_TARGET_NOT_FOUND` | New — `details` populated with the structured `OverrideStructuralError` list. |
| Conflicting changes (or any other structural error mixed with a target-not-found error) | 422 | `OVERRIDE_INVALID` | New — same `details` shape. |
| Unrecognized `change_type` discriminator (a Category B/C override, or any value outside the 9 supported types) | 422 | `OVERRIDE_UNSUPPORTED` | New — detected via the Pydantic discriminated union's own `union_tag_invalid`/`union_tag_not_found` validation-error type. |
| Malformed HTTP request body (wrong types, missing required field, **or a missing required `Idempotency-Key` header**) | 422 | `REQUEST_SCHEMA_INVALID` | Existing `RequestValidationError` handler, unchanged. |
| Derived request fails IV1-IV9 | 422 | `DERIVED_SCHEDULE_COMMAND_INVALID` | New — deliberately distinct from `/generate`'s `SCHEDULE_COMMAND_INVALID`, since this endpoint (unlike `/generate`) has no fingerprint-ordering constraint blocking detail population, so the specific `InputValidationError` list is included in `details`. |
| Optimizer/validation/explanation internal failure | 500 | `SCHEDULE_GENERATION_FAILED` / `SCHEDULE_VALIDATION_FAILED` / `EXPLANATION_GENERATION_FAILED` | Existing mapping, unchanged. |
| Idempotency key reused with a different request | 409 | `IDEMPOTENCY_KEY_CONFLICT` | Existing, unchanged. |
| Persistence failure after a successful simulation | 500 | `PERSISTENCE_FAILED` | Existing `persistence_failed()` helper, unchanged. |

Six new codes total (`BASELINE_PROPOSAL_NOT_FOUND`, `BASELINE_PROPOSAL_MISMATCH`,
`OVERRIDE_TARGET_NOT_FOUND`, `OVERRIDE_INVALID`, `OVERRIDE_UNSUPPORTED`,
`DERIVED_SCHEDULE_COMMAND_INVALID`); every other case reuses an existing, unmodified helper or
mapping.

## 17. Testing plan

New backend test modules: `apps/api/tests/test_overrides.py` (pure `apply_manual_overrides` unit
tests, no HTTP/DB), `apps/api/tests/api/test_overrides_router.py` (HTTP integration, mirrors
`test_generate_endpoint.py`'s fixture style). New frontend tests alongside the existing `apps/web`
suite. All synthetic data only.

1. Each of the 9 supported override types individually, applied to a `tiny`-style baseline,
   producing the expected `OverrideChangeFact` (correct `old_value`/`new_value`) and derived
   request.
2. Multiple changes in one command applied atomically (e.g. pickup-window + passenger-count on
   different trips).
3. Unknown target id → `OVERRIDE_TARGET_NOT_FOUND`, no partial application (`derived_request is
   None`).
4. Two conflicting changes in one command (same change type, same entity) → `OVERRIDE_CONFLICTING_
   CHANGE`, no partial application.
5. `TripExclusionOverride` combined with another change to the same trip → conflict, per section 5.
6. Malformed values (e.g. a negative `passenger_count`) — accepted structurally (structural pass
   does not duplicate IV1), rejected canonically by `simulate_schedule`'s existing IV1 check.
7. Baseline proposal not found → `404 BASELINE_PROPOSAL_NOT_FOUND`.
8. Stale `baseline_proposal_fingerprint` → `409 BASELINE_PROPOSAL_MISMATCH`.
9. Baseline request correctly reconstructed: a round-trip test proves
   `scheduling_request_from_json(canonicalize(original)) == original` field-for-field, for a
   request exercising every field type (sets, optional fields, nested `Location`/`TimeWindow`).
10. The original proposal/request rows are never mutated — assert the pre-override
    `ProposalRow`/`SchedulingRequestRow` are byte-identical before and after a successful override.
11. Derived `input_fingerprint` differs from the baseline's whenever a change was actually applied
    (and is identical only in the degenerate case of... there is none — every change type changes
    at least one field).
12. A new `"simulated"` proposal row is created, distinct from the baseline `proposal_id`.
13. The new proposal's `kind` is `"simulated"`, never `"generated"` — no execution semantics.
14. `compare_proposals(baseline, new_simulation)` (called by the frontend via the existing
    `/compare` endpoint, or directly in a service-level test) returns
    `preference.preference == "not_comparable"` with populated, factual `metrics` deltas — proving
    section 9's analysis empirically, not just asserting it in prose.
15. `OverrideChangeFact` old/new values are exactly correct for each change type (explicit
    assertions, not just "some fact exists").
16. `ManualOverrideRow` is inserted (`outcome="success"`, `error_code=NULL`) for a successful
    override; a failed attempt (structural error, stale baseline, IV1-IV9 rejection) inserts **no**
    `manual_overrides` row at all, only a best-effort `audit_events` row with the mapped
    `error_code` (the approved "smallest truthful model" — see "Approval decisions" above).
17. `Idempotency-Key` replay returns the identical stored response; a reused key with a materially
    different override request returns `409 IDEMPOTENCY_KEY_CONFLICT`; a request with the header
    omitted entirely returns `422` (Q6, MODIFIED — the header is required on this endpoint).
18. Frontend: `OverrideForm` renders the 9 supported change types, submits the correct DTO shape,
    and renders `change_facts` and the resulting comparison via the existing `ComparisonView`.
19. Frontend: an unsupported-override/structural-error response renders the existing typed-error
    `Alert`, not a generic message.
20. Static tripwire: no file under the new override router/module imports `dispatch_api.optimizer`
    directly (mirrors the existing controller-boundary tripwire's exact pattern).
21. Static/code-review check: no new `ConstraintType`/hard-constraint value, no new optimizer
    objective, and no modification to `optimizer.py`/`constraints.py` anywhere in the diff.

## 18. Schema changes if any

One new table only, additive, no migration touches an existing table:

```python
class ManualOverrideRow(Base):  # section 10, full column list there
    __tablename__ = "manual_overrides"
    ...
```

One new Alembic revision (`apps/api/migrations/versions/`), `down_revision` pointing at the current
head — mirrors exactly how the original four-table migration and this project's every subsequent
schema change have been introduced. No column is added to any existing table (`audit_events` stays
untouched per section 11's recommendation).

## 19. File-by-file implementation plan

Not built this turn — listed for the eventual approved implementation pass:

```text
apps/api/
  src/dispatch_api/overrides.py                                    (new — section 4/5)
  src/dispatch_api/api/dto/overrides.py                             (new — section 13)
  src/dispatch_api/api/dto/scheduling_request.py                     (add scheduling_request_from_json(), section 6)
  src/dispatch_api/api/persistence/models.py                          (add ManualOverrideRow, section 10/18)
  src/dispatch_api/api/persistence/repository.py                       (add get_scheduling_request(),
                                                                         insert_manual_override(), section 6/10)
  src/dispatch_api/api/routers/overrides.py                            (new — section 13)
  src/dispatch_api/api/app.py                                           (add one include_router line)
  migrations/versions/<new>_add_manual_overrides.py                     (new — section 18)
  tests/test_overrides.py                                               (new — apply_manual_overrides unit tests)
  tests/api/test_overrides_router.py                                    (new — HTTP integration)
  tests/api/test_migrations.py                                          (extend: 5-table up/down/up, not just 4)

apps/web/
  src/lib/api/overrides.ts                                          (new — simulateManualOverride())
  src/lib/api/types.ts                                               (regenerated — pnpm gen:api-types)
  src/components/workspace/OverrideForm.tsx                          (new — section 15)
  src/components/workspace/OverrideChangeFacts.tsx                    (new — section 15)
  src/components/workspace/Workspace.tsx                               (add the "Simulate change" action + panel wiring)
  src/lib/state/WorkspaceContext.tsx / useWorkspace.ts                  (extend for override request lifecycle)
  tests/components/OverrideForm.test.tsx                                (new)
```

## 20. Allowed paths

- New: `apps/api/src/dispatch_api/overrides.py`,
  `apps/api/src/dispatch_api/api/dto/overrides.py`,
  `apps/api/src/dispatch_api/api/routers/overrides.py`,
  `apps/api/migrations/versions/<new>_add_manual_overrides.py`,
  `apps/api/tests/test_overrides.py`, `apps/api/tests/api/test_overrides_router.py`.
- Edited (additive only): `apps/api/src/dispatch_api/api/dto/scheduling_request.py` (new
  `scheduling_request_from_json()` reconstructor, section 6),
  `apps/api/src/dispatch_api/api/persistence/models.py` (new `ManualOverrideRow` class only),
  `apps/api/src/dispatch_api/api/persistence/repository.py` (two new functions:
  `get_scheduling_request()`, `insert_manual_override()`),
  `apps/api/src/dispatch_api/api/errors.py` (additive: `ApiError.details` field, six new error
  helpers — "Error code naming" in "Approval decisions"),
  `apps/api/src/dispatch_api/api/app.py` (the new `include_router` line, `_error_response()`
  threading `details` through, and the `OVERRIDE_UNSUPPORTED` discriminated-union special case in
  the existing `RequestValidationError` handler),
  `apps/api/tests/api/test_migrations.py` (extend table-count assertions to five).
- New under `apps/web/`: `src/lib/api/overrides.ts`, `src/components/workspace/OverrideForm.tsx`,
  `src/components/workspace/OverrideChangeFacts.tsx`, `tests/components/OverrideForm.test.tsx`.
- Edited under `apps/web/`: `src/components/workspace/Workspace.tsx`, `src/lib/state/
  WorkspaceContext.tsx`, `src/lib/state/useWorkspace.ts`, `src/lib/api/types.ts` (regenerated),
  `src/types/workspace.ts` (additive: `lastOverrideResult`, `requestStatus.override`),
  `tests/components/Workspace.test.tsx` (additive: one new integration test for the override →
  automatic-comparison flow).
- This file: `docs/specs/manual-overrides.md`.
- **No changes** to `dispatch_api/models.py`, `validation.py`, `optimizer.py`, `constraints.py`,
  `independent_validator.py`, `explanations.py`, `services/scheduling.py`, `services/comparison.py`,
  `services/types.py`, `connectors/csv/*`, any existing route/DTO beyond the one additive function
  named above, `audit_events`' schema, or `sample_data/*`.

## 21. Verification commands

```bash
cd apps/api && uv run ruff format --check .
cd apps/api && uv run ruff check .
cd apps/api && uv run mypy
cd apps/api && uv run pytest
cd apps/api && uv run alembic upgrade head && uv run alembic downgrade -1 && uv run alembic upgrade head

cd apps/api && uv run --no-sync python scripts/export_openapi.py
cd apps/web && pnpm gen:api-types
cd apps/web && pnpm lint
cd apps/web && pnpm typecheck
cd apps/web && pnpm test
cd apps/web && pnpm build
```

## 22. Every architecture/product/schema decision requiring approval

**All six resolved — see "Approval decisions" at the top of this document for the authoritative
outcome of each. Summary:**

- **Q1 — V1 override-type completeness — RESOLVED: confirmed as drafted.** The nine change types
  in section 2 are the complete V1 set; section 1's "deliberately excluded" list stays deferred.
- **Q2 — Inline vs. separate comparison — RESOLVED: confirmed as drafted.** The override-simulate
  endpoint returns only the override result; the frontend makes a *separate*, already-existing
  `/compare` call — zero new comparison code (section 9).
- **Q3 — Audit schema — RESOLVED: confirmed as drafted** (`audit_events` completely unchanged,
  section 11), **with one additional narrowing beyond the original Q3 scope**: see
  "Failed-override traceability" in "Approval decisions" — a `manual_overrides` row is now written
  only on success, not for every attempt as section 10 originally proposed.
- **Q4 — Stale-baseline mechanism — RESOLVED: confirmed as drafted.** A required `baseline_
  proposal_fingerprint` body field (section 14), not a real HTTP `If-Match` header.
- **Q5 — Persistence, confirmed necessary — RESOLVED: confirmed as drafted**, with the same
  narrowing as Q3 above (write on success only).
- **Q6 — Idempotency-Key requirement — RESOLVED: MODIFIED, not confirmed as drafted.** The header
  is **required** on this endpoint (not optional as `/generate`/`/simulate` leave it) — see
  "Approval decisions" for the full reasoning and the frontend/idempotency-fingerprint
  consequences.

## 23. What would over-engineer this stage (explicitly not built)

Forced assignment/locked pairing/locked pickup time (Category B — needs new solver logic, not
approved here); a generic JSON Patch API; a new "changed-input comparison" concept (the existing
one already covers it, section 9); inline full comparison in the override response (Q2's
alternative, not the default); a `GET`/`PATCH`/`DELETE` CRUD surface for `manual_overrides`; an
event-sourced/versioned override history; new `audit_events` columns (Q3's alternative, not the
default); a real HTTP `If-Match` mechanism (Q4's alternative, not the default); approval/execution
language or semantics of any kind; a second idempotency system; spreadsheet-style inline table
editing or drag/drop in the frontend; adding a brand-new trip via override; any change to
`optimizer.py`, `constraints.py`, or any HC/SO definition; authentication/actor identity (still
`NULL`); vendor connectors, exports, agent/MCP, live GPS, or dynamic re-optimization.
