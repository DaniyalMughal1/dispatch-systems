# Manual Overrides Stage — Typed Operator Overrides, Deterministic Revalidation, Re-simulation

## Status

**Proposed. Not approved for implementation until this document is approved.** Written for the
`manual-overrides` build-plan stage per its BUILD_PLAN scope: "Implement typed manual overrides
followed by deterministic revalidation and re-simulation."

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

Returned as a typed, stable `OVERRIDE_COMMAND_INVALID` error (section 16), never partially applied,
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
event-sourcing system, no generic audit-log framework):

```python
class ManualOverrideRow(Base):
    __tablename__ = "manual_overrides"

    override_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    baseline_proposal_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("proposals.proposal_id"), nullable=False)
    baseline_proposal_fingerprint: Mapped[str] = mapped_column(Text, nullable=False)
    resulting_simulation_proposal_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("proposals.proposal_id"), nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    correlation_id: Mapped[str] = mapped_column(Text, nullable=False)
    actor_id: Mapped[str | None] = mapped_column(Text, nullable=True)   # always NULL, no auth yet
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    override_command_json: Mapped[object] = mapped_column(JSON, nullable=False)  # canonicalize(changes)
    outcome: Mapped[str] = mapped_column(Text, nullable=False)  # "success" | "structural_error" | "simulation_failed" | "persistence_failed"
    error_code: Mapped[str | None] = mapped_column(Text, nullable=True)
```

`resulting_simulation_proposal_id` is nullable because a failed override (stale baseline, structural
error, IV1-IV9 rejection, optimizer failure) still deserves a durable trace of the *attempt* — the
row is inserted regardless of outcome, matching `audit_events`' own "one row per outcome, success or
failure" precedent. No event-sourcing, no versioned command log — one row per override attempt,
exactly like `audit_events` is one row per request outcome.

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

**Reuse the existing `Idempotency-Key` mechanism unchanged — no second idempotency system.** The
override endpoint accepts the same `Idempotency-Key` header `/generate`/`/simulate` already accept,
and calls the *existing* `claim_idempotency_key`/`settle_idempotency_key` repository functions
identically. The idempotency fingerprint is `sha256_hex(canonicalize(override_request))` (the
*existing* `canonicalize`/`sha256_hex` utilities, already fully generic — no new hashing logic).
Same key + identical override request → replay the stored response. Same key + a materially
different override request → `409 IDEMPOTENCY_KEY_CONFLICT` (the existing code, unchanged).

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
`ProposalRow` by the path's `proposal_id`; if not found, `404 PROPOSAL_NOT_FOUND` (the *existing*
error helper, unchanged). If found, the row's own `proposal_fingerprint` is compared against the
request's `baseline_proposal_fingerprint`; a mismatch is a new `409 PROPOSAL_FINGERPRINT_MISMATCH`
— the operator's UI held a stale view of the proposal (e.g. it changed identity in a way the
client's cached copy didn't reflect) and must reload before overriding. Never silently substitutes
a different proposal. This is a body-field comparison, matching this project's existing
body-centric DTO style (`/compare`'s `baseline_proposal_id`/`candidate_proposal_id` are body
fields, not headers) rather than introducing a real HTTP `If-Match`/ETag mechanism — flagged as
approval question Q4 in case the reviewer prefers a real `If-Match` header instead.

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
  pattern with the specific `OVERRIDE_COMMAND_INVALID` details (section 16), not a generic message.
- No spreadsheet-style inline editing across the whole schedule table. No drag/drop.

## 16. Error model

Reuses the existing `ErrorResponseDTO`/`ApiError` envelope (`code`/`message`/`correlation_id`/
`details`) throughout — no raw internal exception is ever exposed.

| Failure | Status | Code | Source |
|---|---|---|---|
| Baseline proposal not found | 404 | `PROPOSAL_NOT_FOUND` | Existing `proposal_not_found()` helper, unchanged. |
| Baseline fingerprint mismatch | 409 | `PROPOSAL_FINGERPRINT_MISMATCH` | New — section 14. |
| Override target not found / conflicting changes in one command / unsupported override type | 422 | `OVERRIDE_COMMAND_INVALID` | New — `details` populated with the structured `OverrideStructuralError` list (unlike `/generate`'s `SCHEDULE_COMMAND_INVALID`, this endpoint has no fingerprint-computation-ordering constraint blocking detail population, so the specific target/conflict facts are included). |
| Malformed HTTP request body (wrong types, missing required field) | 422 | `REQUEST_SCHEMA_INVALID` | Existing `RequestValidationError` handler, unchanged. |
| Derived request fails IV1-IV9 | 422 | `SCHEDULE_COMMAND_INVALID` | Existing `map_application_service_error`, unchanged — `simulate_schedule` raises the same `InvalidScheduleCommandError` any other caller would trigger. |
| Optimizer/validation/explanation internal failure | 500 | `SCHEDULE_GENERATION_FAILED` / `SCHEDULE_VALIDATION_FAILED` / `EXPLANATION_GENERATION_FAILED` | Existing mapping, unchanged. |
| Idempotency key reused with a different request | 409 | `IDEMPOTENCY_KEY_CONFLICT` | Existing, unchanged. |
| Persistence failure after a successful simulation | 500 | `PERSISTENCE_FAILED` | Existing `persistence_failed()` helper, unchanged. |

Two new codes total (`PROPOSAL_FINGERPRINT_MISMATCH`, `OVERRIDE_COMMAND_INVALID`); every other case
reuses an existing, unmodified helper or mapping.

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
7. Baseline proposal not found → `404`.
8. Stale `baseline_proposal_fingerprint` → `409 PROPOSAL_FINGERPRINT_MISMATCH`.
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
16. `ManualOverrideRow` is inserted with the correct `outcome`/`error_code` for both a successful
    and a failed override attempt (structural error, stale baseline, and IV1-IV9 rejection cases).
17. `Idempotency-Key` replay returns the identical stored response; a reused key with a materially
    different override request returns `409 IDEMPOTENCY_KEY_CONFLICT`.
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
- Edited (additive only): `apps/api/src/dispatch_api/api/dto/scheduling_request.py` (new function),
  `apps/api/src/dispatch_api/api/persistence/models.py` (new `ManualOverrideRow` class only),
  `apps/api/src/dispatch_api/api/persistence/repository.py` (two new functions),
  `apps/api/src/dispatch_api/api/app.py` (one `include_router` line),
  `apps/api/tests/api/test_migrations.py` (extend table-count assertions to five).
- New under `apps/web/`: `src/lib/api/overrides.ts`, `src/components/workspace/OverrideForm.tsx`,
  `src/components/workspace/OverrideChangeFacts.tsx`, `tests/components/OverrideForm.test.tsx`.
- Edited under `apps/web/`: `src/components/workspace/Workspace.tsx`, `src/lib/state/
  WorkspaceContext.tsx`, `src/lib/state/useWorkspace.ts`, `src/lib/api/types.ts` (regenerated).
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

- **Q1 — V1 override-type completeness.** The nine change types in section 2 are recommended as
  the complete V1 set. Section 1's "technically expressible but deliberately excluded" list
  (`required_driver_qualifications`, `max_ride_minutes`, `dwell_time_minutes`, `return_trip_id`,
  vehicle capacities, driver qualification sets, re-pairing) is mechanically identical in kind to
  an included override — confirm exclusion, or name any that should be pulled into V1 now.
- **Q2 — Inline vs. separate comparison.** Recommend the override-simulate endpoint return only the
  override result (change facts + new proposal), with the frontend making a *separate*,
  already-existing `/compare` call — zero new comparison code (section 9). Alternative: inline a
  full `ProposalComparisonResponseDTO` in the override response, saving one round trip at the cost
  of duplicating an existing response shape.
- **Q3 — Audit schema.** Recommend reusing `audit_events` completely unchanged, joining back to the
  fuller `manual_overrides` row via `correlation_id` when needed (section 11). Alternative: add
  `baseline_proposal_id`/`override_id` nullable columns directly to `audit_events` for join-free
  querying — a small schema change this spec does not currently propose.
- **Q4 — Stale-baseline mechanism.** Recommend a required `baseline_proposal_fingerprint` body
  field (section 14), matching this project's existing body-centric DTO style. Alternative: a real
  HTTP `If-Match` header — more idiomatic REST, but a new pattern not used anywhere else in this
  API today.
- **Q5 — Persistence, confirmed necessary.** Recommend adding the one new `manual_overrides` table
  (section 10/18) rather than treating "traceable" as satisfied by the response body alone — the
  frontend's own workspace state is explicitly ephemeral (`docs/PROJECT_DECISIONS.md`'s
  `frontend-state-is-ephemeral` decision), so nothing else would durably record that an override
  ever happened. Confirm, or state a different traceability bar this stage should meet instead.
- **Q6 — Idempotency-Key requirement.** Recommend the header stay optional, exactly matching
  `/generate`/`/simulate`'s existing (not required) treatment — confirm, or require it for this
  endpoint specifically given it's a lower-frequency, higher-intent action.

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
