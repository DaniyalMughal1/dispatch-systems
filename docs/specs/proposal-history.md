# Proposal History — Routing Snapshot, Historical Replay, and Proposal Retrieval

## Status

**Implemented (2026-09-07). Approved the same day with the decisions recorded under "Approved
decisions (record)" below and delivered as the bounded `proposal-history` stage; verification
counts are recorded in `docs/PROJECT_DECISIONS.md`'s "Proposal history" section.** The approval explicitly
supersedes, for this stage only, the `docs/specs/scheduling-api.md` §7/D7 and `docs/BUILD_PLAN.md`
"Explicitly not in scope" exclusions of a persisted routing snapshot and a `GET` proposal
endpoint — those exclusions were the previous stage boundary, not a permanent rule, and they are
preserved in their original documents as history. This approval is not permission for general
CRUD, frontend expansion, access control, or broader persistence work. Written after the
2026-09-07 live Google Routes baseline v2 (`docs/PILOT_READINESS.md`) showed that the `pilot`
dataset's proposal fingerprint moved from `65051327…` (2026-09-04) to `507eaf90…` (2026-09-07)
with byte-identical product code, dataset, provider implementation, and scheduling semantics —
attributed, by a control run of the old tree, to Google's routing estimates changing between the
two days. Nothing persisted today lets the 2026-09-04 proposal be reconstructed or re-validated.

This spec defines the new build-plan stage `proposal-history`, inserted after `pilot` and before
`access-control` (approved decision D1 — a build-stage-order decision under `AGENTS.md`'s
mandatory stops, taken explicitly by a human).

## Goal

1. **Routing snapshot.** Every proposal persisted from now on also durably persists the exact
   resolved travel facts the deterministic core consumed to produce it — exactly one immutable
   snapshot per proposal, owned by that proposal, written in the same transaction. A proposal is
   never reported as persisted unless its snapshot is.
2. **Historical replay.** A persisted proposal can be re-run and independently re-validated
   later from its stored `SchedulingRequest` and stored travel snapshot — never by calling the
   routing vendor again, never by silently substituting current estimates.
3. **Three separable identities.** `input_fingerprint` (operator inputs), a new
   `routing_snapshot_fingerprint` (resolved routing inputs, stored on the snapshot row), and
   `proposal_fingerprint` (the resulting schedule) are each persisted so "same operator inputs + different
   routing" is distinguishable from "same complete inputs + different implementation". No
   existing fingerprint's preimage or value changes.
4. **Minimum retrieval surface.** `GET /v1/schedules/{proposal_id}` and a bounded
   `GET /v1/schedules` list, exposing already-persisted facts only. No recomputation, no vendor
   call, no write on read.

Not in this stage: access control, organisation isolation, frontend history UI (deferred —
section 12 records the slice to be proposed separately after this stage is validated), solver
work, marketing site, any new product scope.

## 1. Architecture finding (read from HEAD `dcd0d69`, not assumed)

- **The routing gap is real and already documented as open three times over.**
  `services/fingerprint.py`'s docstring, `docs/specs/approval-workflow.md` §2, and the
  still-unchecked `docs/BUILD_PLAN.md` checklist item "bind every persisted/approved operational
  proposal to … routing-snapshot versions" all state that no `TravelEstimate`, provider identity,
  or routing provenance is persisted anywhere. `grep` confirms `PROVIDER_VERSION`/`ROUTING_MODE`
  appear only under `dispatch_api/production_travel/` and `shadow_pilot/runner.py`.
- **Two approved contracts explicitly forbid what this stage needs**, so this cannot proceed as
  an implementation detail: `docs/specs/scheduling-api.md` §7 ("no routing-snapshot table is
  added") and D7 ("no GET-by-id endpoint"); `docs/BUILD_PLAN.md` "Explicitly not in scope"
  lists both "a persisted routing/external-data snapshot of any kind" and "proposal
  history/retrieval UI or a `GET` proposal endpoint". The active `pilot` stage is
  verification-only. Hence the stop.
- **The `TravelTimeProvider` contract needs no change to capture what the core consumed.** The
  core only ever obtains travel facts through `get_travel_estimate(origin, destination)`; the
  `prefetch()` path only warms a cache and returns nothing. A recording wrapper placed around the
  injected provider at the HTTP boundary observes exactly the values the optimizer, the
  independent validator, and the explanations layer consumed — including the explanations
  layer's single-trip contention re-solves and every `TravelTimeUnavailableError`. This is the
  same additive, `isinstance`-gated precedent as `BatchTravelTimeProvider` (travel-provider D5).
- **Provider identity is not discoverable through the Protocol.** `TravelTimeProvider` has one
  method; nothing on it names the provider. A snapshot that says "provider unknown" would be
  fabricated provenance. This stage therefore adds one additive, optional Protocol
  (`DescribedTravelTimeProvider`, section 3.2) and fails closed when the injected provider does
  not implement it.
- **Persistence already has the right shapes to extend.** `scheduling_requests` is
  content-keyed by `input_fingerprint` with race-safe dedup-upsert; `proposals` carries the
  fingerprints; the success path is one atomic transaction with `500 PERSISTENCE_FAILED` on any
  write failure. The snapshot table mirrors `approvals`' one-per-proposal shape
  (`UNIQUE(proposal_id)`, immutable) and joins the same transaction.
- **Two write paths create proposals, not one.** `routers/schedules.py` (`/generate`,
  `/simulate`) and `routers/overrides.py` (`/overrides/simulate`). Both must record and persist a
  snapshot; a tripwire test guards against a third path forgetting to.
- **Retrieval reuses the existing trust boundary.** `dto/schedule_result.py`'s
  `proposal_row_to_domain_result()` (used by `/compare`), `scheduling_request_from_json()` (used
  by `/overrides` and `/exports`), and `services.comparison._compute_metrics()` already turn
  canonical persisted JSON back into typed facts without recomputing scheduling. `GET` composes
  these; it calls no `dispatch_api.services` orchestration function.
- **Legacy rows.** Proposals persisted before this migration have no snapshot. Retrieval must
  say so (`routing_snapshot: null`) and replay must refuse them with a typed error — never fall
  back to the live provider.

## 2. Live routing data lifecycle — traced, and why 2026-09-04 cannot be reconstructed

```text
normalized SchedulingRequest (canonical JSON persisted in scheduling_requests)
  -> optimizer._enumerate_travel_pairs()          own legs, depot legs, R3'-surviving between arcs
  -> GoogleRoutesTravelTimeProvider.prefetch()     Compute Route Matrix, TRAFFIC_UNAWARE, chunks ≤625
       -> TravelEstimateCache (in-process, 24h positive / 5min negative TTL, per instance)
  -> optimizer._precompute_travel_arcs() -> _resolve_duration() -> get_travel_estimate()
       reads TravelEstimate.duration_seconds only (distance_meters never read by any HC/solver)
       TravelTimeUnavailableError -> ConstraintViolation(TRAVEL_ESTIMATE_UNAVAILABLE) on the trip
  -> CP-SAT solve (SO1 then SO2) -> SchedulingResult (assignments carry timestamps only)
  -> independent_validator.validate_schedule_or_raise()  re-requests own/depot/between legs (HC8-13)
  -> explanations.explain_result()                       re-requests legs; contention re-solves
  -> ScheduleMetadata(input_fingerprint, proposal_fingerprint)
  -> proposals row: canonical_schedule_json + canonical_explanation_json
```

**Persisted today from that chain:** the canonical request, the resulting assignments'
timestamps, the exception/explanation content, `input_fingerprint`, `proposal_fingerprint`,
`objective_set`, `fingerprint_schema_version`, `correlation_id`, `created_at`.

**Not persisted anywhere:** any `duration_seconds`/`distance_meters` value; which
(origin, destination) pairs were requested; which pairs were unavailable and why; provider name,
version, routing mode; when the values were obtained. The 24h in-process cache is the only place
those facts ever live, and it dies with the process.

**Why 2026-09-04 cannot be reconstructed:** the timestamps inside `canonical_schedule_json` are
*consequences* of ~888 duration values that were discarded. Re-running the stored request today
asks Google again and receives 2026-09-07 answers (about 19 minutes less loaded travel over the
same 21 pairs), so the SO2 optimum — and therefore the fingerprint — differs. The stored
assignments cannot even be independently re-validated against their original travel facts,
because HC8-HC13 would be checked against today's durations. The `pilot` dataset's 2026-09-04
`proposal.json` was also not retained, so which individual assignments moved is unknowable.
This stage makes both problems structurally impossible for every proposal persisted after it.

## 3. Travel snapshot design

### 3.1 Typed model (`dispatch_api/services/routing_snapshot.py`, new)

```python
@dataclass(frozen=True)
class TravelProviderIdentity:
    provider_name: str        # "google-routes" | "fake-haversine" | "sample-haversine"
    provider_version: str     # "google-routes-v1" | "fake-v1" | "sample-v1"
    routing_mode: str         # "TRAFFIC_UNAWARE" | "STRAIGHT_LINE"

@dataclass(frozen=True)
class RoutingLegSnapshot:
    origin_latitude: float
    origin_longitude: float
    destination_latitude: float
    destination_longitude: float
    available: bool
    duration_seconds: int | None      # None iff not available
    distance_meters: int | None       # None iff not available
    unavailable_reason: str | None    # None iff available; excluded from the fingerprint

@dataclass(frozen=True)
class RoutingSnapshot:
    routing_snapshot_schema_version: str   # ROUTING_SNAPSHOT_SCHEMA_VERSION = "v1"
    provider: TravelProviderIdentity
    legs: tuple[RoutingLegSnapshot, ...]   # sorted by (o_lat, o_lon, d_lat, d_lon); no duplicates
```

- **Leg identity is canonical coordinates only.** `Location.label` is excluded, matching the
  provider cache key (`production_travel/cache.py`). Coordinates are what the vendor routes.
- **Only consumed legs are recorded** — pairs actually passed through `get_travel_estimate`.
  `prefetch()` warming is not a consumption. A leg requested many times within one generation
  (optimizer, validator, explanations) is one entry.
- **Unavailable legs are recorded as facts**, not dropped: they shaped the schedule (the trip
  became an exception). `unavailable_reason` is kept for inspection but excluded from the
  fingerprint because transient-failure text is not stable.
- **`distance_meters` is recorded** because it is already part of the `TravelEstimate` contract
  and the pilot baseline attribution relied on distance movement. Nothing else from any vendor
  response is captured. No API key, header, request body, raw response, or cache metadata.
- **One snapshot-level resolution timestamp, `resolved_at`** — the moment the recorder's
  observations were finalized into the snapshot, immediately after the pipeline returned. Not a
  per-leg vendor retrieval time: the provider's in-process cache means a value may have been
  fetched up to 24h earlier by a previous request in the same process, so a per-leg "now" would
  be false precision (D6). `resolved_at` truthfully bounds when these facts were supplied to the
  deterministic core.

### 3.2 Provider identity (additive Protocol, `dispatch_api/travel.py`)

```python
@runtime_checkable
class DescribedTravelTimeProvider(Protocol):
    def describe(self) -> TravelProviderIdentity: ...
```

Implemented by `GoogleRoutesTravelTimeProvider` (from its existing `PROVIDER_VERSION`/
`ROUTING_MODE` constants plus `provider_name="google-routes"`), by `tests/fakes.py`'s
`FakeTravelTimeProvider`, and by `sample_data/travel.py`'s `SampleTravelTimeProvider` — each
truthfully. `TravelTimeProvider` and `TravelEstimate` themselves are unchanged (travel-provider
D1 stays intact; this is the D5 additive-capability pattern). A provider without `describe()`
cannot produce a persistable proposal: the router fails closed with
`500 TRAVEL_PROVIDER_UNIDENTIFIED` **before** calling the service (no scheduling work, no
writes). `TravelProviderIdentity` lives in `dispatch_api/travel.py` alongside the Protocol so
`production_travel` does not import `services`.

### 3.3 Recorder (`RecordingTravelTimeProvider`)

Wraps the injected provider at the HTTP boundary (in the router, before the single
`dispatch_api.services` call). Delegates `get_travel_estimate` and records the outcome keyed by
canonical coordinates; delegates `prefetch` iff the inner provider is a `BatchTravelTimeProvider`
(so Google batching is preserved unchanged — the recorder itself satisfies
`BatchTravelTimeProvider` only when the inner one does, via a small `isinstance`-gated subclass,
so `optimizer.py`'s existing gate keeps working with no change). `snapshot()` builds the sorted,
deduplicated `RoutingSnapshot`.

**Consistency invariant:** if the same leg is observed with two different outcomes within one
generation (possible only if a negative-cache entry expires mid-run and a later fetch succeeds),
the core consumed inconsistent inputs and no single snapshot can reproduce it. `snapshot()`
raises `RoutingSnapshotInconsistentError`; the router discards the computed result and returns
`500 ROUTING_SNAPSHOT_INCONSISTENT` with nothing persisted. This is fail-closed by design, tested.

### 3.4 Replay provider (`SnapshotTravelTimeProvider`)

Serves `get_travel_estimate` from a `RoutingSnapshot` only. Available leg → the stored
`TravelEstimate`. Recorded-unavailable leg → `TravelTimeUnavailableError` with the stored reason.
**Leg absent from the snapshot** → `TravelTimeUnavailableError(reason="leg not in historical
travel snapshot")` **and** the miss is recorded on the provider (`missing_legs`), so replay can
report that the current implementation requested a leg the original generation never did (an
implementation drift signal, not a routing one). Never implements `prefetch`. Never touches the
network, by construction: it holds no client, no config, no key.

### 3.5 Travel snapshot fingerprint

```python
compute_routing_snapshot_fingerprint(snapshot) = sha256_hex({
    "routing_snapshot_schema_version": "v1",
    "provider": {provider_name, provider_version, routing_mode},
    "legs": [ {origin_latitude, origin_longitude, destination_latitude, destination_longitude,
               available, duration_seconds, distance_meters}, ... ]   # sorted, no reason text
})
```

Uses `services.canonical` — one canonicalization definition, not two. Two generations that
consumed identical routing facts from the same provider get the same fingerprint regardless of
process, request order, or cache state.

## 4. Replay semantics

**Historical replay** (`dispatch_api.services.replay.replay_proposal`, new, pure):

```python
class ReplayStatus(Enum):
    REPRODUCED = "reproduced"
    DIVERGED = "diverged"

@dataclass(frozen=True)
class ReplayRecord:                        # assembled by the API-layer loader from persisted rows
    proposal_id: UUID
    kind: str
    request: SchedulingRequest
    snapshot: RoutingSnapshot
    input_fingerprint: str
    proposal_fingerprint: str
    routing_snapshot_fingerprint: str
    stored_schedule: SchedulingResult
    stored_explanation: SchedulingExplanation

@dataclass(frozen=True)
class ReplayOutcome:
    status: ReplayStatus
    stored_proposal_fingerprint: str
    replayed_proposal_fingerprint: str
    fingerprint_match: bool
    replayed_validation: ValidationResult         # the replayed pipeline's own gate (always valid)
    stored_schedule_validation: ValidationResult  # the STORED schedule re-validated against the snapshot
    stored_metrics: ProposalMetrics
    replayed_metrics: ProposalMetrics
    missing_legs: tuple[RoutingLegKey, ...]       # legs the replay requested that the snapshot lacks
    replayed_schedule: SchedulingResult           # for diffing when fingerprint_match is False

def replay_proposal(record: ReplayRecord) -> ReplayOutcome
```

- Runs the existing, unmodified `simulate_schedule(ScheduleCommand(request),
  SnapshotTravelTimeProvider(snapshot))`. Same pipeline, same validator gate, same explanations.
  The only difference from generation is the provider.
- **Answers exactly:** "given the exact inputs Dispatch Systems used at generation time, does the
  current implementation reproduce what it produced, and does the stored schedule independently
  validate against those inputs?"
- **Never persists anything.** The replayed result is not a proposal, gets no `proposal_id`, no
  row, no audit event, no idempotency record. It is a read-only audit computation.
- **Never calls a live provider.** Structural: the function signature accepts a `RoutingSnapshot`,
  not a `TravelTimeProvider`. A tripwire test asserts `services/replay.py` imports nothing from
  `production_travel` and constructs no provider other than `SnapshotTravelTimeProvider`.
- **A proposal with no snapshot (legacy row) cannot be replayed:** the API-layer loader
  (`dispatch_api.api.replay.load_replay_record`) raises `RoutingSnapshotUnavailableError`, which
  the CLI reports as the explicit outcome `ROUTING_SNAPSHOT_UNAVAILABLE`; there is no fallback.
  A snapshot row whose legs JSON is malformed, or whose stored `routing_snapshot_fingerprint`
  does not equal the fingerprint recomputed from its own legs, is `ROUTING_SNAPSHOT_CORRUPT` —
  replay fails closed rather than replaying a snapshot that is not what was recorded. A stored
  request whose recomputed `input_fingerprint` differs from the proposal's own is likewise
  refused (`PERSISTED_RECORD_INCONSISTENT`).
- **Replay also re-validates the stored schedule** against the snapshot with the independent
  validator (`stored_schedule_validation`) — answering "does what we persisted still validate
  against the exact travel facts it was built from" separately from "does the current
  implementation reproduce it" — and compares stored vs replayed `ProposalMetrics` (SO1 count,
  SO2 lateness) so an objective-level divergence is visible even when a fingerprint differs.
  `status` is `REPRODUCED` only when the fingerprints match, the stored schedule validates, and
  no leg was missing from the snapshot; otherwise `DIVERGED`.
- **Surface this stage:** service function + `scripts/replay_proposal.py` (developer CLI: loads
  request + snapshot + stored fingerprint from the configured database by `proposal_id`, prints
  the `ReplayOutcome` as JSON, exit 0 on match / 1 on mismatch, no network). **No HTTP replay
  endpoint** — replay is an audit/engineering capability, not an operator-workflow step; adding an
  endpoint that runs the solver on demand widens the API for no current operator need (D7).

**Fresh simulation is not replay.** `/generate`, `/simulate`, and `/overrides/simulate` keep
their existing contract: they use the injected live provider, obtain current estimates, and mint
a brand-new `proposal_id` with its own newly recorded snapshot. If the vendor's estimates changed,
the new proposal carries a different `routing_snapshot_fingerprint` — that difference *is* the
record of the drift. Nothing ever overwrites, upgrades, or "refreshes" a stored snapshot.

## 5. Persistence

### 5.1 Schema (migration `0005_add_routing_snapshots`, revises `0004`)

```sql
routing_snapshots (
  routing_snapshot_id              uuid PRIMARY KEY,
  proposal_id                      uuid NOT NULL UNIQUE REFERENCES proposals(proposal_id),
  routing_snapshot_fingerprint     text NOT NULL,        -- content identity, section 3.5 (not unique)
  routing_snapshot_schema_version  text NOT NULL,        -- 'v1'
  provider_name                    text NOT NULL,
  provider_version                 text NOT NULL,
  routing_mode                     text NOT NULL,
  leg_count                        integer NOT NULL,
  unavailable_leg_count            integer NOT NULL,
  canonical_legs_json              json NOT NULL,        -- sorted RoutingLegSnapshot list, portable JSON
  resolved_at                      timestamp NOT NULL
)
```

- **Exactly one immutable snapshot per proposal, owned by that proposal** (approved decision 2:
  `proposals 1 —— 1 routing_snapshots`, enforced by `UNIQUE(proposal_id)`). No content
  deduplication, no shared/cached snapshot subsystem: two generations that consumed identical
  routing facts get two rows with the same `routing_snapshot_fingerprint` — the fingerprint
  equality *is* the "same routing snapshot" fact; the rows stay separately owned for audit
  clarity. Mirrors the `approvals` table's own one-per-proposal shape (`UNIQUE(proposal_id)`).
- **No column is added to `proposals`.** The FK points from the snapshot to the proposal, the
  same direction as `approvals`, `exports`, and `manual_overrides`. A proposal row that predates
  this migration therefore simply has no `routing_snapshots` row.
- Portable types only (json/text/uuid/integer/timestamp), same as every existing table (D9).
  Never updated or deleted once written.
- **No backfill.** Snapshots for pre-migration proposals cannot be reconstructed truthfully and
  are never fabricated from current vendor data (approved decision 5). Downgrade drops the table
  (the migration cycle test covers `upgrade → downgrade → upgrade`).
- Size: the `pilot` dataset consumes ~700–900 distinct legs ≈ 80–120 KB of JSON per proposal.
  Acceptable; no compression or blob storage.
- No change to `scheduling_requests`, `proposals`, `approvals`, `exports`, `manual_overrides`,
  `idempotency_records`, or `audit_events`. **No change to any existing fingerprint preimage.**

### 5.2 Ownership relationships

```text
scheduling_requests (input_fingerprint) 1 ──< proposals
                                                 │ 1
                                                 ├── 1    routing_snapshots (UNIQUE proposal_id; 0 only for pre-migration rows)
                                                 ├── 0..1 approvals
                                                 ├── 0..n exports
                                                 ├── 0..1 manual_overrides (as resulting_simulation_proposal_id)
                                                 └── 0..n audit_events (by proposal_id)
```

A proposal references one immutable input version and owns one immutable routing snapshot.
Approval and export rows are untouched: they still bind to `(proposal_id, proposal_version,
proposal_fingerprint, input_fingerprint)` — but because every new proposal owns a snapshot,
"what routing did the approved schedule assume" becomes answerable by a join. Approval identity
is deliberately **not** redefined (approved decision 9).

### 5.3 Write transaction (both proposal-writing routers)

Success-path ordering inside the existing single transaction:

1. `upsert_scheduling_request` (unchanged)
2. `insert_proposal` (unchanged signature)
3. **`insert_routing_snapshot`** (new; FK to the proposal just inserted, `UNIQUE(proposal_id)`)
4. `insert_manual_override` (overrides path only, unchanged)
5. `insert_audit_event(success)` (unchanged; row gains nothing — the proposal row is the
   join point)
6. idempotency settlement (unchanged; the settled response body is unchanged, see D8)
7. `commit`

Any failure in 1–7 → `session.rollback()` → `500 PERSISTENCE_FAILED` (or the overrides router's
existing equivalent), no `proposals` row, no `routing_snapshots` row from this attempt, no audit
row, idempotency placeholder left unsettled so a retry re-runs from scratch. This is the existing
section-11 rule of `scheduling-api.md` with one more write inside it — not a new rule.

### 5.4 Failure semantics (complete list)

| Condition | When detected | Outcome | Persisted |
|---|---|---|---|
| Injected provider lacks `describe()` | before service call | `500 TRAVEL_PROVIDER_UNIDENTIFIED` | nothing (best-effort failure audit row only) |
| Recorder saw inconsistent outcomes for one leg | after service success, before writes | `500 ROUTING_SNAPSHOT_INCONSISTENT`; result discarded | nothing (best-effort failure audit row only) |
| `insert_routing_snapshot` / `insert_proposal` / audit / settlement fails | inside transaction | `500 PERSISTENCE_FAILED`, rollback | nothing |
| Idempotent replay of a settled key | before service call | stored response replayed verbatim (unchanged) | nothing new |
| `GET` on unknown id | read | `404 PROPOSAL_NOT_FOUND` | nothing |
| `GET` on legacy proposal without snapshot | read | `200` with `routing_snapshot: null` | nothing |
| Replay of legacy proposal | loader | explicit `ROUTING_SNAPSHOT_UNAVAILABLE` outcome (`RoutingSnapshotUnavailableError`; CLI exit 2); never queries a live provider | nothing |
| Replay of a proposal whose snapshot row is malformed or whose stored fingerprint does not match its own legs | loader | explicit `ROUTING_SNAPSHOT_CORRUPT` outcome (`RoutingSnapshotCorruptError`; CLI exit 2), fail closed | nothing |
| Replay requests a leg absent from snapshot | replay | outcome reported with `missing_legs`, `fingerprint_match` likely false | nothing |

Best-effort failure auditing keeps its existing semantics (a failed audit write never changes the
client's status code).

## 6. Fingerprint model — three identities, none redefined

| Identity | Preimage | Answers | Change this stage |
|---|---|---|---|
| `input_fingerprint` | schema version + canonical `SchedulingRequest` | "same operator inputs?" | **none** |
| `routing_snapshot_fingerprint` (new) | routing-snapshot schema version + provider identity + sorted consumed legs | "same resolved routing inputs from the same provider?" | new; persisted on `routing_snapshots`; exposed only on the new `GET` DTOs defined by this spec (approved decision 8) — never added to any existing `POST` response DTO |
| `proposal_fingerprint` | schema version + `input_fingerprint` + objective set + canonical `SchedulingResult` | "same resulting schedule?" | **none** |

Decision table this enables, for two proposals with the same `input_fingerprint`:

| `routing_snapshot_fingerprint` | `proposal_fingerprint` | Meaning |
|---|---|---|
| same | same | reproduced |
| different | different | provider drift (the 2026-09-04 → 2026-09-07 case) |
| different | same | provider drift that did not change the optimum |
| same | different | **implementation change** (regression or intended solver change) — replay pinpoints it |

The `proposal_fingerprint` preimage is deliberately **not** extended with the routing snapshot fingerprint:
that would change an approved public contract, invalidate the pilot baseline records, and add
nothing — the travel identity already lives beside it on the row. The 2026-09-04/07 baselines
stay citable exactly as written. The `bundle_fingerprint` (CSV connector) is unrelated and
unchanged.

## 7. Retrieval endpoints (exact contract)

Both are read-only: no `dispatch_api.services` orchestration call, no provider access, no write.
Enforced by extending `test_controller_boundary_tripwire.py` and by a spy test asserting zero
provider calls and zero session flushes during `GET`.

### 7.1 `GET /v1/schedules/{proposal_id}` — `operation_id="getScheduleProposalV1"`

`200 ProposalDetailResponseDTO`:

```python
class RoutingSnapshotSummaryDTO(BaseModel):
    routing_snapshot_fingerprint: str
    routing_snapshot_schema_version: str
    provider_name: str
    provider_version: str
    routing_mode: str
    leg_count: int
    unavailable_leg_count: int
    resolved_at: datetime

class ProposalMetricsDTO(BaseModel):          # ProposalMetrics from services.comparison_types,
    scheduled_count: int                       # derived from persisted schedule + explanation JSON
    unscheduled_count: int                     # (the same pure derivation /compare already uses),
    total_trip_count: int                      # not a recomputation of any scheduling decision
    coverage_percent: float | None
    total_appointment_lateness_seconds: int
    max_appointment_lateness_seconds: int
    late_trip_count: int
    vehicles_used_count: int
    drivers_used_count: int
    total_assignment_elapsed_seconds: int

class ProposalLineageDTO(BaseModel):          # from manual_overrides where this proposal is the result
    override_id: uuid.UUID
    baseline_proposal_id: uuid.UUID

class ProposalExportSummaryDTO(BaseModel):
    export_id: uuid.UUID
    export_type: str
    generated_at: datetime
    content_sha256: str

class ProposalAuditEventDTO(BaseModel):
    event_id: uuid.UUID
    event_type: str
    occurred_at: datetime
    outcome: str

class ProposalDetailResponseDTO(BaseModel):
    proposal_id: uuid.UUID
    proposal_version: int
    kind: Literal["generated", "simulated"]
    created_at: datetime
    api_version: str
    fingerprint_schema_version: str
    metadata: ScheduleMetadataDTO             # unchanged shape: correlation_id, generated_at,
                                              # objective_set, input_fingerprint, proposal_fingerprint
    schedule: SchedulingResultDTO             # persisted assignments + exceptions, unchanged shape
    explanation: SchedulingExplanationDTO     # unchanged shape
    validation: ValidationStateDTO            # {"valid": true, "violations": []} -- stated as the
                                              # persistence invariant it is (every persisted proposal
                                              # passed validate_schedule_or_raise), not a stored column
    metrics: ProposalMetricsDTO
    approval: ApprovalResponseDTO | None      # existing DTO, from approvals
    exports: list[ProposalExportSummaryDTO]
    lineage: ProposalLineageDTO | None
    routing_snapshot: RoutingSnapshotSummaryDTO | None   # None only for pre-migration rows (legacy)
    audit_events: list[ProposalAuditEventDTO]          # rows whose proposal_id matches, by occurred_at
```

Errors: `404 PROPOSAL_NOT_FOUND` (existing factory), `422 REQUEST_SCHEMA_INVALID` for a
non-UUID path segment (FastAPI's default 422 is mapped through the existing envelope).
`Correlation-ID` header echoed as on every other route. **No audit row is written for a read**
(D10).

The full leg list is **not** in the detail response (hundreds of rows, engineering-facing). It
is available through the replay CLI and directly from the table; an
`GET /v1/schedules/{proposal_id}/routing-snapshot` endpoint is not built unless a real caller
appears.

### 7.2 `GET /v1/schedules` — `operation_id="listScheduleProposalsV1"`

Query parameters: `operating_day: date | None`, `limit: int = 50` (1..200). Nothing else — no
cursor, no free-text search, no sort options. Ordered by `created_at DESC, proposal_id DESC`.

`200 ProposalListResponseDTO`:

```python
class ProposalSummaryDTO(BaseModel):
    proposal_id: uuid.UUID
    proposal_version: int
    kind: Literal["generated", "simulated"]
    created_at: datetime
    operating_day: date
    objective_set: str
    input_fingerprint: str
    proposal_fingerprint: str
    routing_snapshot_fingerprint: str | None
    provider_name: str | None            # None only for pre-migration rows
    provider_version: str | None
    routing_mode: str | None
    scheduled_count: int                 # derived from canonical_schedule_json
    unscheduled_count: int
    total_trip_count: int
    approval_status: Literal["approved", "not_approved"]
    approval_id: uuid.UUID | None

class ProposalListResponseDTO(BaseModel):
    proposals: list[ProposalSummaryDTO]
    limit: int
    truncated: bool                      # true iff more rows existed than `limit`
```

`truncated` plus the `operating_day` filter is the whole "pagination": an operator narrows by
day; a bounded page is enough for the reopen workflow. A cursor is added only if the pilot shows
a real need (D10).

### 7.3 Not added

No `PATCH`/`DELETE`; no `GET` for `manual_overrides`/`approvals`/`exports` as standalone
resources (their facts are surfaced inside the proposal detail); no replay endpoint; no
`Location` header on `POST` (D8); no change to `POST` response bodies (D8).

## 8. Explicitly not built

- Access control, actor identity, organisation isolation (next stage; `actor_id` stays `NULL`).
- Frontend history/reopen UI (section 12, separate decision).
- Any change to `TravelTimeProvider.get_travel_estimate`, `TravelEstimate`, HC1-HC13, SO1/SO2,
  the optimizer, validator, explanations, `compute_input_fingerprint`,
  `compute_proposal_fingerprint`, or approval/export binding semantics.
- Traffic-aware routing, departure-time snapshots, per-leg vendor timestamps, cache provenance.
- Persisting raw Google responses, request bodies, headers, or keys.
- Snapshot expiry, staleness policy, "refresh routing" actions, or execution readiness claims.
  A snapshot proves what was consumed, never that conditions are still current — `exports`
  manifests keep `routing_snapshot_bound: false` until a later stage deliberately binds
  approval/export to the routing snapshot fingerprint (D9).

## 9. Testing strategy

All default-tier tests use `FakeTravelTimeProvider`
(`tests/fakes.py`: `FakeTravelTimeProvider` gains an optional `duration_scale` and a
`call_count`, describing itself as `fake-haversine`/`fake-v1`/`STRAIGHT_LINE`) — no network anywhere. Live tests are untouched.

**`tests/api/test_routing_drift_regression.py`** — the 2026-09-04 → 2026-09-07 situation as a
permanent deterministic test (approved "REQUIRED REGRESSION: GOOGLE DRIFT", steps 1–12):

1. Normalized operating-day request R (`sample_data` `normal` dataset, or a request large enough
   that a duration change moves at least one assignment).
2. The injected provider returns routing snapshot A (`FakeTravelTimeProvider` at scale 1.0,
   describing itself truthfully).
3. `POST /generate` → proposal P-A; assert one `routing_snapshots` row owned by P-A with
   fingerprint F_A.
4. Swap the dependency override to a provider returning snapshot B (same identity, durations
   scaled — the same-vendor-different-answers shape of the real event), wrapped in a call
   counter.
5. `GET /v1/schedules/{P-A}` returns P-A's persisted result unchanged, `routing_snapshot.
   routing_snapshot_fingerprint == F_A`; the B counter is zero.
6. Historical replay of P-A via `load_replay_record` + `replay_proposal` uses A only: the B
   counter is still zero, and the replay tripwire proves the snapshot provider has no network
   path.
7. Replay independently validates: `stored_schedule_validation.valid` and
   `replayed_validation.valid` are both true.
8. Replay reproduces the expected proposal: `status == REPRODUCED`, fingerprints equal,
   `stored_metrics == replayed_metrics`, `missing_legs == ()`.
9. `POST /generate` with R under B → P-B with its own distinct `routing_snapshots` row.
10. B changes the result: `P-B.proposal_fingerprint != P-A.proposal_fingerprint` (the test's
    scale factor is chosen so this holds, and asserted).
11. `P-B.input_fingerprint == P-A.input_fingerprint`.
12. `F_B != F_A`, and P-A's snapshot row is byte-identical before and after step 9 (immutability).

**`tests/test_routing_snapshot.py`** (pure): recorder captures success + unavailable outcomes;
dedups repeated requests; sorted canonical order is process-independent (two differently ordered
request sequences → same fingerprint); label differences do not change the fingerprint;
inconsistent observations raise `RoutingSnapshotInconsistentError`; `SnapshotTravelTimeProvider`
serves stored values, raises for recorded-unavailable legs, records misses for absent legs, and
never implements `prefetch`; recorder delegates `prefetch` only when the inner provider batches
(Google prefetch path exercised with the existing mocked transport, asserting identical matrix
requests with and without the recorder).

**`tests/test_replay_service.py`**: replay reproduces a `sample_data` proposal exactly; replay
with a mutated snapshot reports mismatch; replay of a request that now requests an extra leg
reports it in `missing_legs`; tripwire: `services/replay.py` imports nothing from
`production_travel`.

**`tests/api/test_routing_snapshot_persistence.py`**: snapshot row + FK set on `/generate`,
`/simulate`, and `/overrides/simulate`; two generations with identical routing get two
separately owned snapshot rows with equal fingerprints; forced `insert_routing_snapshot` failure → `500
PERSISTENCE_FAILED`, zero `proposals` and zero new `routing_snapshots` rows, idempotency
placeholder unsettled and retry succeeds; `TRAVEL_PROVIDER_UNIDENTIFIED` when the override
provider lacks `describe()` (asserted before any service call via spy);
`ROUTING_SNAPSHOT_INCONSISTENT` path (a test-local provider that changes its answer on the second
call for one leg) leaves nothing persisted; idempotent replay of a settled key returns the stored body
and still points at the proposal whose row carries the snapshot FK.

**`tests/api/test_get_proposal_endpoint.py`**: `200` with every section of
`ProposalDetailResponseDTO` matching the persisted rows (assignments, exceptions, explanation,
metrics equal to `/compare`'s metrics for the same proposal, approval null → approved after
`/approve`, exports list after `/exports`, lineage after an override, audit events include the
generation event); `404 PROPOSAL_NOT_FOUND`; non-UUID path → `422`; no provider call and no
session flush during `GET` (spies); legacy row (inserted directly with `routing_snapshot_fingerprint
= NULL`) → `routing_snapshot: null`, everything else intact.

**`tests/api/test_list_proposals_endpoint.py`**: ordering, `limit` bounds (0 and 201 → `422`),
`operating_day` filter, `truncated`, counts and `approval_status` correctness, legacy rows listed
with null provider fields.

**Existing suites extended**: `test_migrations.py` (0005 cycle), `test_openapi_schema.py` (two
new operation ids, all documented non-2xx responses registered),
`test_controller_boundary_tripwire.py` (a static assertion that every function calling `insert_proposal` also calls
`insert_routing_snapshot`, and that the `GET` router imports no write primitive and no
`dispatch_api.services` orchestration function), `test_canonical_fingerprint_regression.py` (existing
input/proposal fingerprint values unchanged), `live_db/test_postgres_integration.py` (snapshot
FK + atomicity against real Postgres, opt-in as today), `test_pilot_e2e.py` (the pilot flow now
asserts a snapshot exists and `GET` reopens the proposal).

## 10. File-by-file plan and allowed paths

```
apps/api/src/dispatch_api/travel.py                         # EDIT: + TravelProviderIdentity, DescribedTravelTimeProvider (additive)
apps/api/src/dispatch_api/production_travel/provider.py     # EDIT: + describe()
apps/api/src/dispatch_api/services/routing_snapshot.py       # NEW: types, recorder, snapshot provider, fingerprint
apps/api/src/dispatch_api/services/replay.py                # NEW: replay_proposal, ReplayOutcome
apps/api/src/dispatch_api/services/__init__.py              # EDIT: export replay + snapshot types, compute_proposal_metrics
apps/api/src/dispatch_api/services/comparison.py            # EDIT: rename _compute_metrics -> compute_proposal_metrics (public, unchanged body)
apps/api/src/dispatch_api/api/persistence/models.py         # EDIT: RoutingSnapshotRow (one per proposal)
apps/api/src/dispatch_api/api/persistence/repository.py     # EDIT: insert_routing_snapshot, get_routing_snapshot_by_proposal_id, list_proposals, detail lookups
apps/api/src/dispatch_api/api/routers/schedules.py          # EDIT: recorder + snapshot write
apps/api/src/dispatch_api/api/routers/proposal_history.py   # NEW: GET by id, GET list (read-only, no services orchestration)
apps/api/src/dispatch_api/api/replay.py                     # NEW: load_replay_record (persisted rows -> ReplayRecord)
apps/api/src/dispatch_api/api/routers/overrides.py          # EDIT: recorder + snapshot write
apps/api/src/dispatch_api/api/dto/proposal_history.py       # NEW: detail/list/summary DTOs (as built)
apps/api/src/dispatch_api/api/errors.py                     # EDIT: travel_provider_unidentified, routing_snapshot_inconsistent
apps/api/migrations/versions/0005_add_routing_snapshots.py   # NEW
apps/api/scripts/replay_proposal.py                         # NEW: developer CLI, no network
apps/api/tests/fakes.py                                     # EDIT: describe(); duration_scale + call_count on FakeTravelTimeProvider
apps/api/sample_data/travel.py                              # EDIT: describe()
apps/api/tests/... (section 9)                              # NEW/EDIT
docs/specs/proposal-history.md                              # this file
docs/BUILD_PLAN.md, docs/PROJECT_DECISIONS.md, docs/ARCHITECTURE.md, AGENTS.md
                                                            # EDIT at closeout only (stage record, decisions)
```

No change to `models.py`, `validation.py`, `constraints.py`, `optimizer.py`,
`independent_validator.py`, `explanations.py`, `services/scheduling.py`, `services/fingerprint.py`,
`services/canonical.py`, `services/approval*.py`, `services/exports*.py`, `connectors/`, or
`apps/web/` (frontend deferred, approved decision).

## 11. Verification commands

```bash
cd apps/api && uv run ruff format --check . && uv run ruff check . && uv run mypy
cd apps/api && uv run pytest                                  # full default suite
cd apps/api && uv run pytest tests/api tests/test_routing_snapshot.py tests/test_replay_service.py -q
cd apps/api && uv run pytest tests/corpus -q -m "not slow"    # generation smoke, unchanged schedules
cd apps/api && uv run alembic upgrade head && uv run alembic downgrade -1 && uv run alembic upgrade head
cd apps/api && uv run python scripts/replay_proposal.py <proposal_id>
```

No live Google run is required by any test in this stage.

## 12. Frontend — history + reopen slice (approved and implemented 2026-09-07 as the follow-up
stage "Frontend proposal history + reopen")

Deferred at the backend stage's approval (D11), then approved separately as the smallest slice
that makes persisted proposals usable across a browser refresh or restart. Built exactly as
recorded here; nothing else in `apps/web` changed.

- `apps/web/src/lib/api/proposals.ts`: `listProposals()` (bounded `GET /v1/schedules`) and
  `getProposal(id)` (`GET /v1/schedules/{id}`) over the existing `apiRequest` boundary, using the
  regenerated generated types (`pnpm gen:api-types`, additive diff only).
- **Previous proposals** card at the end of the single workspace page: the backend's
  newest-first summaries rendered in the order returned (operating day, created, kind,
  scheduled/unresolved counts, approval status, provider), with a **Reopen** action per row and a
  "Current" marker on the inspected one. Empty, loading, truncated, and error states; the error
  is isolated from the import/generate panels and retryable. No search, filter, sort, charts, or
  entity CRUD.
- **Reopen** = `GET /v1/schedules/{id}` and nothing else. The detail record is projected
  field-by-field into the existing `ScheduleProposalResponseDTO` shape the workspace already
  renders (assignments, exceptions, explanations, `ApprovalPanel`, `ExportPanel`,
  `OverrideForm`, `ComparisonPicker` all unchanged), its persisted approval seeds the approval
  state, and a **Stored proposal** facts block shows created time, metrics, routing-snapshot
  summary (or "Historical routing snapshot unavailable" for pre-migration rows), override
  lineage, and export relationship. Individual routing legs are never shown. After an approval
  or export of a reopened proposal the record is silently re-read so the displayed facts stay
  persisted truth.
- **URL-addressable proposals**: the inspected proposal is named as `?proposal=<id>` via the
  History API on the existing page (`useProposalUrl`, `useSyncExternalStore`; no new routing
  framework). Selecting, generating, or reopening pushes the URL; refresh, direct links, and
  back/forward re-read it and fetch the persisted record if not already held. Only the
  identifier is in the URL; no operational data is written to `localStorage`/`sessionStorage`/
  IndexedDB (pinned by a static test).
- **Failure states**: unknown or malformed ids show "Proposal not found" with a "Back to
  workspace" action that clears the URL; a backend outage shows "The proposal could not be
  loaded"; neither generates a replacement.
- **Tests** (`tests/components/WorkspaceHistory.test.tsx`, `ProposalHistory.test.tsx`,
  `tests/lib/proposals.test.ts`, static checks): the core refresh-hydration acceptance test
  (proposal generated -> URL carries its id -> fresh tree -> `GET` by id -> same assignments,
  exceptions, metrics -> zero generation calls), plus ordering, Reopen, direct URL load,
  back/forward, 404, malformed id, backend unavailable, legacy without snapshot,
  unresolved-trip proposal, approved proposal with export state, reopen -> approve -> export
  with the stored fingerprints, comparison from a reopened baseline, empty/loading/error
  history, and no browser storage.
- **Manual verification** (2026-09-07, real HTTP servers: the FastAPI app behind Next.js's
  `/api` rewrite with the SYNTHETIC `SampleTravelTimeProvider` injected through the same
  dependency-override mechanism the test suite uses, a throwaway SQLite database migrated to
  `0005`, the `pilot` CSV bundle, driven with the gstack headless browser): generate -> URL
  gains the id -> reload -> the same 22/1/23 proposal reopens from `GET` only (browser network
  log: `GET /v1/schedules?limit=50` and `GET /v1/schedules/{id}`, no POST; database still one
  proposal, one 393-leg snapshot) -> re-import, simulate -> Previous proposals lists both,
  newest first -> Reopen the older one -> identical facts -> approve -> reload -> approval
  persists -> export -> reload -> "Exported 1 time" -> Back returns to the simulation -> a
  random `?proposal=` id shows "Proposal not found" and "Back to workspace" clears it. No
  Google call was made.

Not built: redesign, route-per-step, search, deletion, editing, access control.

## Approved decisions (record)

- **D1 — Stage.** `proposal-history` is a new bounded engineering stage inserted after `pilot`
  and before `access-control`, active for this work. The earlier scheduling-api/BUILD_PLAN
  exclusions of a routing snapshot and a `GET` proposal endpoint are superseded for this stage
  only; they stay in their documents as the previous boundary.
- **D2 — One immutable routing snapshot per proposal.** `routing_snapshots.proposal_id` is
  `UNIQUE`; no content-deduplicated/shared snapshot rows, no generic cache/archive subsystem.
  Chosen over the originally proposed content-keyed table: simplicity and explicit audit
  ownership outrank storage deduplication.
- **D3 — Snapshot contents.** Only normalized facts the deterministic pipeline consumed:
  canonical origin/destination coordinates, availability state, duration, distance (already in
  the resolved contract), provider name/version/routing mode, `resolved_at`, snapshot schema
  version, explicit unavailable legs. Never keys, auth headers, raw responses, request headers,
  unrelated provider metadata, or `Location.label`.
- **D4 — Provider identity.** Additive `DescribedTravelTimeProvider` Protocol (`describe()`),
  the smallest supplemental capability; `TravelTimeProvider`/`TravelEstimate` unchanged.
  Persistence-generating paths fail closed (`500 TRAVEL_PROVIDER_UNIDENTIFIED`) if identity
  cannot be determined; metadata is never fabricated; deterministic/test providers gain explicit
  truthful metadata.
- **D5 — Legacy proposals.** Pre-migration rows keep no snapshot; nothing is reconstructed or
  backfilled from current vendor data; retrieval still works from the persisted facts
  (`routing_snapshot: null`); replay returns the explicit `ROUTING_SNAPSHOT_UNAVAILABLE`
  outcome and never queries a live provider.
- **D6 — Transactions.** Proposal + required snapshot commit atomically on every
  proposal-creation path (generate, simulate, override-derived). Snapshot failure ⇒ proposal
  persistence fails, no success audit row, existing `PERSISTENCE_FAILED` semantics. Tested.
  Snapshot-level `resolved_at` only; no per-leg vendor timestamp (cache provenance is not
  observable at the recorder).
- **D7 — Replay.** Internal service capability plus developer CLI only; loads persisted request
  and snapshot, builds the snapshot-backed provider, runs the approved pipeline, independently
  validates, compares fingerprint and metrics against the persisted result. Structurally unable
  to reach a live provider. No public HTTP replay endpoint.
- **D8 — Fingerprints.** `input_fingerprint` and `proposal_fingerprint` definitions and
  semantics unchanged. New, separately versioned `routing_snapshot_fingerprint` persisted on
  the snapshot row and exposed only on the new `GET` DTOs this spec defines; no existing `POST`
  response DTO gains a field; no `Location` header.
- **D9 — Approval binding unchanged.** Approval continues to bind to the persisted proposal
  under the approved contract; snapshot persistence strengthens auditability without
  redefining approval identity. Export manifests keep `routing_snapshot_bound: false`.
- **D10 — Retrieval.** `GET /v1/schedules/{proposal_id}` and `GET /v1/schedules` as specified in
  section 7: persisted facts only, no optimization, no provider call, no database write, no
  audit mutation on read. Detail DTO excludes individual legs. List supports `operating_day` +
  bounded `limit` with `truncated`; no filtering/sort DSL, search, cursor, or entity CRUD.
- **D11 — Frontend deferred at this stage**, then approved and built as the follow-up
  "Frontend proposal history + reopen" stage (section 12). The backend stage itself made no
  `apps/web/` change.
- **D12 — Access control out of scope.** No organizations, API keys, auth, roles, or tenant
  scoping; `actor_id` stays `NULL`.

## Out of scope

Everything listed in section 8; solver research; the marketing website; any HC/SO/IV change;
any change to `TravelTimeProvider.get_travel_estimate`/`TravelEstimate`; execution/write-back;
snapshot staleness/refresh policy; access control.

## Human-stop conditions

Stop before implementation if the plan requires changing `compute_input_fingerprint` or
`compute_proposal_fingerprint` output, any approval/export binding rule, HC1-HC13, SO1/SO2, the
optimizer, the validator, the explanations layer, `TravelTimeProvider.get_travel_estimate`, or
adding any dependency; or if the work would exceed decisions D1–D12 above.
