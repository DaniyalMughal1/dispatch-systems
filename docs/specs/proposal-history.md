# Proposal History — Routing Snapshot, Historical Replay, and Proposal Retrieval

## Status

**Proposed. Not approved for implementation until this document is approved.** Written after the
2026-09-07 live Google Routes baseline v2 (`docs/PILOT_READINESS.md`) showed that the `pilot`
dataset's proposal fingerprint moved from `65051327…` (2026-09-04) to `507eaf90…` (2026-09-07)
with byte-identical product code, dataset, provider implementation, and scheduling semantics —
attributed, by a control run of the old tree, to Google's routing estimates changing between the
two days. Nothing persisted today lets the 2026-09-04 proposal be reconstructed or re-validated.

This spec proposes a new build-plan stage, `proposal-history`, inserted after `pilot` and before
`access-control`. Approving it is itself a build-stage-order decision (`AGENTS.md` mandatory
stops) — see approval question Q1.

## Goal

1. **Routing snapshot.** Every proposal persisted from now on also durably persists the exact
   resolved travel facts the deterministic core consumed to produce it, keyed by content identity,
   in the same transaction as the proposal. A proposal is never reported as persisted unless its
   snapshot is.
2. **Historical replay.** A persisted proposal can be re-run and independently re-validated
   later from its stored `SchedulingRequest` and stored travel snapshot — never by calling the
   routing vendor again, never by silently substituting current estimates.
3. **Three separable identities.** `input_fingerprint` (operator inputs), a new
   `travel_snapshot_fingerprint` (resolved routing inputs), and `proposal_fingerprint` (the
   resulting schedule) are each persisted on the proposal so "same operator inputs + different
   routing" is distinguishable from "same complete inputs + different implementation". No
   existing fingerprint's preimage or value changes.
4. **Minimum retrieval surface.** `GET /v1/schedules/{proposal_id}` and a bounded
   `GET /v1/schedules` list, exposing already-persisted facts only. No recomputation, no vendor
   call, no write on read.

Not in this stage: access control, organisation isolation, frontend history UI (presented
separately in section 12 for a decision), solver work, marketing site, any new product scope.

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
  write failure. The snapshot table mirrors `scheduling_requests` exactly (content-keyed,
  dedup-upsert, immutable) and joins the same transaction.
- **Two write paths create proposals, not one.** `routers/schedules.py` (`/generate`,
  `/simulate`) and `routers/overrides.py` (`/overrides/simulate`). Both must record and persist a
  snapshot; a tripwire test guards against a third path forgetting to.
- **Retrieval reuses the existing trust boundary.** `dto/schedule_result.py`'s
  `proposal_row_to_domain_result()` (used by `/compare`), `scheduling_request_from_json()` (used
  by `/overrides` and `/exports`), and `services.comparison._compute_metrics()` already turn
  canonical persisted JSON back into typed facts without recomputing scheduling. `GET` composes
  these; it calls no `dispatch_api.services` orchestration function.
- **Legacy rows.** Proposals persisted before this migration have no snapshot. Retrieval must
  say so (`travel_snapshot: null`) and replay must refuse them with a typed error — never fall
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

### 3.1 Typed model (`dispatch_api/services/travel_snapshot.py`, new)

```python
@dataclass(frozen=True)
class TravelProviderIdentity:
    provider_name: str        # "google-routes" | "fake-haversine" | "sample-haversine"
    provider_version: str     # "google-routes-v1" | "fake-v1" | "sample-v1"
    routing_mode: str         # "TRAFFIC_UNAWARE" | "STRAIGHT_LINE"

@dataclass(frozen=True)
class TravelLegSnapshot:
    origin_latitude: float
    origin_longitude: float
    destination_latitude: float
    destination_longitude: float
    available: bool
    duration_seconds: int | None      # None iff not available
    distance_meters: int | None       # None iff not available
    unavailable_reason: str | None    # None iff available; excluded from the fingerprint

@dataclass(frozen=True)
class TravelSnapshot:
    travel_snapshot_schema_version: str   # TRAVEL_SNAPSHOT_SCHEMA_VERSION = "v1"
    provider: TravelProviderIdentity
    legs: tuple[TravelLegSnapshot, ...]   # sorted by (o_lat, o_lon, d_lat, d_lon); no duplicates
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
- **No per-leg retrieval timestamp.** The provider's in-process cache means the true vendor
  retrieval moment is unknowable at the recorder (a value may have been fetched up to 24h
  earlier by a previous request in the same process). Recording a per-leg time "now" would be
  false precision. The snapshot row records `first_captured_at` (snapshot-level); the proposal's
  `created_at` bounds the generation. If per-leg vendor retrieval time is wanted, it requires the
  provider itself to expose cache provenance — declined here, see Q6.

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
deduplicated `TravelSnapshot`.

**Consistency invariant:** if the same leg is observed with two different outcomes within one
generation (possible only if a negative-cache entry expires mid-run and a later fetch succeeds),
the core consumed inconsistent inputs and no single snapshot can reproduce it. `snapshot()`
raises `TravelSnapshotInconsistentError`; the router discards the computed result and returns
`500 TRAVEL_SNAPSHOT_INCONSISTENT` with nothing persisted. This is fail-closed by design, tested.

### 3.4 Replay provider (`SnapshotTravelTimeProvider`)

Serves `get_travel_estimate` from a `TravelSnapshot` only. Available leg → the stored
`TravelEstimate`. Recorded-unavailable leg → `TravelTimeUnavailableError` with the stored reason.
**Leg absent from the snapshot** → `TravelTimeUnavailableError(reason="leg not in historical
travel snapshot")` **and** the miss is recorded on the provider (`missing_legs`), so replay can
report that the current implementation requested a leg the original generation never did (an
implementation drift signal, not a routing one). Never implements `prefetch`. Never touches the
network, by construction: it holds no client, no config, no key.

### 3.5 Travel snapshot fingerprint

```python
compute_travel_snapshot_fingerprint(snapshot) = sha256_hex({
    "travel_snapshot_schema_version": "v1",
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
@dataclass(frozen=True)
class ReplayOutcome:
    stored_proposal_fingerprint: str
    replayed_proposal_fingerprint: str
    fingerprint_match: bool
    validation: ValidationResult          # independent validator, run against the SNAPSHOT
    missing_legs: tuple[TravelLegKey, ...]  # legs the replay requested that the snapshot lacks
    replayed_schedule: SchedulingResult   # for diffing when fingerprint_match is False

def replay_proposal(
    request: SchedulingRequest,
    snapshot: TravelSnapshot,
    *,
    expected_proposal_fingerprint: str,
) -> ReplayOutcome
```

- Runs the existing, unmodified `simulate_schedule(ScheduleCommand(request),
  SnapshotTravelTimeProvider(snapshot))`. Same pipeline, same validator gate, same explanations.
  The only difference from generation is the provider.
- **Answers exactly:** "given the exact inputs Dispatch Systems used at generation time, does the
  current implementation reproduce what it produced, and does the stored schedule independently
  validate against those inputs?"
- **Never persists anything.** The replayed result is not a proposal, gets no `proposal_id`, no
  row, no audit event, no idempotency record. It is a read-only audit computation.
- **Never calls a live provider.** Structural: the function signature accepts a `TravelSnapshot`,
  not a `TravelTimeProvider`. A tripwire test asserts `services/replay.py` imports nothing from
  `production_travel` and constructs no provider other than `SnapshotTravelTimeProvider`.
- **A proposal with no snapshot (legacy row) cannot be replayed:** the API-layer loader raises
  `TravelSnapshotMissingError`; there is no fallback.
- **Surface this stage:** service function + `scripts/replay_proposal.py` (developer CLI: loads
  request + snapshot + stored fingerprint from the configured database by `proposal_id`, prints
  the `ReplayOutcome` as JSON, exit 0 on match / 1 on mismatch, no network). **No HTTP replay
  endpoint** — replay is an audit/engineering capability, not an operator-workflow step; adding an
  endpoint that runs the solver on demand widens the API for no current operator need (Q7).

**Fresh simulation is not replay.** `/generate`, `/simulate`, and `/overrides/simulate` keep
their existing contract: they use the injected live provider, obtain current estimates, and mint
a brand-new `proposal_id` with its own newly recorded snapshot. If the vendor's estimates changed,
the new proposal carries a different `travel_snapshot_fingerprint` — that difference *is* the
record of the drift. Nothing ever overwrites, upgrades, or "refreshes" a stored snapshot.

## 5. Persistence

### 5.1 Schema (migration `0005_add_travel_snapshots`, revises `0004`)

```sql
travel_snapshots (
  travel_snapshot_fingerprint     text PRIMARY KEY,      -- content identity, section 3.5
  travel_snapshot_schema_version  text NOT NULL,         -- 'v1'
  provider_name                   text NOT NULL,
  provider_version                text NOT NULL,
  routing_mode                    text NOT NULL,
  leg_count                       integer NOT NULL,
  unavailable_leg_count           integer NOT NULL,
  canonical_legs_json             json NOT NULL,         -- sorted TravelLegSnapshot list, portable JSON
  first_captured_at               timestamp NOT NULL
)

ALTER TABLE proposals
  ADD COLUMN travel_snapshot_fingerprint text NULL
    REFERENCES travel_snapshots(travel_snapshot_fingerprint);
```

- Portable types only (json/text/integer/timestamp), same as every existing table (D9).
- **Content-keyed and dedup-upserted exactly like `scheduling_requests`** (SAVEPOINT +
  primary-key uniqueness, race-safe, never updated in place). Identical routing facts from two
  generations share one row; that sharing *is* the "same routing snapshot" fact.
- **`proposals.travel_snapshot_fingerprint` is nullable only for rows that predate this
  migration.** Every proposal written by this stage's code sets it; a test asserts every
  code path that inserts a `ProposalRow` supplies it (section 9). No backfill: fabricating
  snapshots for old rows is impossible and would be fake data. Downgrade drops the column and
  table (the migration cycle test covers `upgrade → downgrade → upgrade`).
- Size: the `pilot` dataset consumes ~700–900 distinct legs ≈ 80–120 KB of JSON per distinct
  snapshot. Acceptable; no compression or blob storage.
- No change to `scheduling_requests`, `approvals`, `exports`, `manual_overrides`,
  `idempotency_records`, or `audit_events` columns. **No change to any fingerprint preimage.**

### 5.2 Ownership relationships

```text
scheduling_requests (input_fingerprint) 1 ──< proposals >── 1 travel_snapshots (travel_snapshot_fingerprint)
                                                 │ 1
                                                 ├── 0..1 approvals
                                                 ├── 0..n exports
                                                 ├── 0..1 manual_overrides (as resulting_simulation_proposal_id)
                                                 └── 0..n audit_events (by proposal_id)
```

A proposal owns nothing new; it references one immutable input version and one immutable
routing version. Approval and export rows are untouched: they still bind to
`(proposal_id, proposal_version, proposal_fingerprint, input_fingerprint)` — but because the
proposal row now carries `travel_snapshot_fingerprint`, "what routing did the approved schedule
assume" becomes answerable by a join. Whether approval should *additionally* require a
`travel_snapshot_fingerprint` match is a separate approval-semantics change and is **not** made
here (Q9).

### 5.3 Write transaction (both proposal-writing routers)

Success-path ordering inside the existing single transaction:

1. `upsert_scheduling_request` (unchanged)
2. **`upsert_travel_snapshot`** (new; dedup by fingerprint)
3. `insert_proposal(..., travel_snapshot_fingerprint=...)` (FK now satisfiable)
4. `insert_manual_override` (overrides path only, unchanged)
5. `insert_audit_event(success)` (unchanged; row gains nothing — the proposal row is the
   join point)
6. idempotency settlement (unchanged; the settled response body is unchanged, see Q8)
7. `commit`

Any failure in 1–7 → `session.rollback()` → `500 PERSISTENCE_FAILED` (or the overrides router's
existing equivalent), no `proposals` row, no `travel_snapshots` row from this attempt, no audit
row, idempotency placeholder left unsettled so a retry re-runs from scratch. This is the existing
section-11 rule of `scheduling-api.md` with one more write inside it — not a new rule.

### 5.4 Failure semantics (complete list)

| Condition | When detected | Outcome | Persisted |
|---|---|---|---|
| Injected provider lacks `describe()` | before service call | `500 TRAVEL_PROVIDER_UNIDENTIFIED` | nothing (best-effort failure audit row only) |
| Recorder saw inconsistent outcomes for one leg | after service success, before writes | `500 TRAVEL_SNAPSHOT_INCONSISTENT`; result discarded | nothing (best-effort failure audit row only) |
| `upsert_travel_snapshot` / `insert_proposal` / audit / settlement fails | inside transaction | `500 PERSISTENCE_FAILED`, rollback | nothing |
| Idempotent replay of a settled key | before service call | stored response replayed verbatim (unchanged) | nothing new |
| `GET` on unknown id | read | `404 PROPOSAL_NOT_FOUND` | nothing |
| `GET` on legacy proposal without snapshot | read | `200` with `travel_snapshot: null` | nothing |
| Replay of legacy proposal | loader | `TravelSnapshotMissingError` (CLI exit 2) | nothing |
| Replay requests a leg absent from snapshot | replay | outcome reported with `missing_legs`, `fingerprint_match` likely false | nothing |

Best-effort failure auditing keeps its existing semantics (a failed audit write never changes the
client's status code).

## 6. Fingerprint model — three identities, none redefined

| Identity | Preimage | Answers | Change this stage |
|---|---|---|---|
| `input_fingerprint` | schema version + canonical `SchedulingRequest` | "same operator inputs?" | **none** |
| `travel_snapshot_fingerprint` (new) | travel schema version + provider identity + sorted consumed legs | "same resolved routing inputs from the same provider?" | new, internal-to-product, exposed read-only on `GET` |
| `proposal_fingerprint` | schema version + `input_fingerprint` + objective set + canonical `SchedulingResult` | "same resulting schedule?" | **none** |

Decision table this enables, for two proposals with the same `input_fingerprint`:

| `travel_snapshot_fingerprint` | `proposal_fingerprint` | Meaning |
|---|---|---|
| same | same | reproduced |
| different | different | provider drift (the 2026-09-04 → 2026-09-07 case) |
| different | same | provider drift that did not change the optimum |
| same | different | **implementation change** (regression or intended solver change) — replay pinpoints it |

The `proposal_fingerprint` preimage is deliberately **not** extended with the travel fingerprint:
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
class TravelSnapshotSummaryDTO(BaseModel):
    travel_snapshot_fingerprint: str
    travel_snapshot_schema_version: str
    provider_name: str
    provider_version: str
    routing_mode: str
    leg_count: int
    unavailable_leg_count: int
    first_captured_at: datetime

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
    travel_snapshot: TravelSnapshotSummaryDTO | None   # None only for pre-migration rows
    audit_events: list[ProposalAuditEventDTO]          # rows whose proposal_id matches, by occurred_at
```

Errors: `404 PROPOSAL_NOT_FOUND` (existing factory), `422 REQUEST_SCHEMA_INVALID` for a
non-UUID path segment (FastAPI's default 422 is mapped through the existing envelope).
`Correlation-ID` header echoed as on every other route. **No audit row is written for a read**
(Q10).

The full leg list is **not** in the detail response (hundreds of rows, engineering-facing). It
is available through the replay CLI and directly from the table; an
`GET /v1/schedules/{proposal_id}/travel-snapshot` endpoint is not built unless a real caller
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
    travel_snapshot_fingerprint: str | None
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
a real need (Q11).

### 7.3 Not added

No `PATCH`/`DELETE`; no `GET` for `manual_overrides`/`approvals`/`exports` as standalone
resources (their facts are surfaced inside the proposal detail); no replay endpoint; no
`Location` header on `POST` (Q8); no change to `POST` response bodies (Q8).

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
  approval/export to the travel fingerprint (Q9).

## 9. Testing strategy

All default-tier tests use `FakeTravelTimeProvider` / a new `ScriptedTravelTimeProvider`
(`tests/fakes.py`: returns estimates from an explicit `{(o, d): TravelEstimate | reason}` table,
describes itself as `scripted-v1`) — no network anywhere. Live tests are untouched.

**`tests/api/test_routing_drift_regression.py`** — the 2026-09-04 → 2026-09-07 situation as a
permanent deterministic test:

1. Inject `ScriptedTravelTimeProvider(A)`; `POST /generate` → proposal P1; assert a
   `travel_snapshots` row exists, `proposals.travel_snapshot_fingerprint = F_A`.
2. Swap the dependency override to `ScriptedTravelTimeProvider(B)` (same pairs, some durations
   changed enough to move an assignment).
3. `GET /v1/schedules/{P1}` → returns the P1 facts unchanged, `travel_snapshot.fingerprint ==
   F_A`; assert the provider spy recorded **zero** calls during the `GET`.
4. `replay_proposal(P1)` via the loader → `fingerprint_match is True`, `validation.valid is
   True`, `missing_legs == ()`, and the spy on provider B recorded zero calls.
5. `POST /generate` with the same body → P2 with `input_fingerprint` equal to P1's,
   `travel_snapshot_fingerprint == F_B != F_A`, `proposal_fingerprint != P1's`.
6. Direct assertion: P1's `travel_snapshots` row is byte-identical before and after step 5
   (immutability).
7. Implementation-drift half: monkeypatch `SnapshotTravelTimeProvider` reads to perturb one leg
   during replay → `fingerprint_match is False` with the stored fingerprint untouched, proving the
   "same travel + different result ⇒ implementation" branch is detectable.

**`tests/test_travel_snapshot.py`** (pure): recorder captures success + unavailable outcomes;
dedups repeated requests; sorted canonical order is process-independent (two differently ordered
request sequences → same fingerprint); label differences do not change the fingerprint;
inconsistent observations raise `TravelSnapshotInconsistentError`; `SnapshotTravelTimeProvider`
serves stored values, raises for recorded-unavailable legs, records misses for absent legs, and
never implements `prefetch`; recorder delegates `prefetch` only when the inner provider batches
(Google prefetch path exercised with the existing mocked transport, asserting identical matrix
requests with and without the recorder).

**`tests/test_replay_service.py`**: replay reproduces a `sample_data` proposal exactly; replay
with a mutated snapshot reports mismatch; replay of a request that now requests an extra leg
reports it in `missing_legs`; tripwire: `services/replay.py` imports nothing from
`production_travel`.

**`tests/api/test_travel_snapshot_persistence.py`**: snapshot row + FK set on `/generate`,
`/simulate`, and `/overrides/simulate`; two generations with identical routing share one
snapshot row (dedup) while getting two proposals; forced `upsert_travel_snapshot` failure → `500
PERSISTENCE_FAILED`, zero `proposals` and zero new `travel_snapshots` rows, idempotency
placeholder unsettled and retry succeeds; `TRAVEL_PROVIDER_UNIDENTIFIED` when the override
provider lacks `describe()` (asserted before any service call via spy);
`TRAVEL_SNAPSHOT_INCONSISTENT` path (scripted provider that changes its answer on the second call
for one leg) leaves nothing persisted; idempotent replay of a settled key returns the stored body
and still points at the proposal whose row carries the snapshot FK.

**`tests/api/test_get_proposal_endpoint.py`**: `200` with every section of
`ProposalDetailResponseDTO` matching the persisted rows (assignments, exceptions, explanation,
metrics equal to `/compare`'s metrics for the same proposal, approval null → approved after
`/approve`, exports list after `/exports`, lineage after an override, audit events include the
generation event); `404 PROPOSAL_NOT_FOUND`; non-UUID path → `422`; no provider call and no
session flush during `GET` (spies); legacy row (inserted directly with `travel_snapshot_fingerprint
= NULL`) → `travel_snapshot: null`, everything else intact.

**`tests/api/test_list_proposals_endpoint.py`**: ordering, `limit` bounds (0 and 201 → `422`),
`operating_day` filter, `truncated`, counts and `approval_status` correctness, legacy rows listed
with null provider fields.

**Existing suites extended**: `test_migrations.py` (0005 cycle), `test_openapi_schema.py` (two
new operation ids, all documented non-2xx responses registered),
`test_controller_boundary_tripwire.py` (a static assertion that every `insert_proposal` call
site passes `travel_snapshot_fingerprint`, and that no `GET` handler calls a `dispatch_api.
services` orchestration function), `test_canonical_fingerprint_regression.py` (existing
input/proposal fingerprint values unchanged), `live_db/test_postgres_integration.py` (snapshot
FK + atomicity against real Postgres, opt-in as today), `test_pilot_e2e.py` (the pilot flow now
asserts a snapshot exists and `GET` reopens the proposal).

## 10. File-by-file plan and allowed paths

```
apps/api/src/dispatch_api/travel.py                         # EDIT: + TravelProviderIdentity, DescribedTravelTimeProvider (additive)
apps/api/src/dispatch_api/production_travel/provider.py     # EDIT: + describe()
apps/api/src/dispatch_api/services/travel_snapshot.py       # NEW: types, recorder, snapshot provider, fingerprint
apps/api/src/dispatch_api/services/replay.py                # NEW: replay_proposal, ReplayOutcome
apps/api/src/dispatch_api/services/__init__.py              # EDIT: export replay + snapshot types, compute_proposal_metrics
apps/api/src/dispatch_api/services/comparison.py            # EDIT: rename _compute_metrics -> compute_proposal_metrics (public, unchanged body)
apps/api/src/dispatch_api/api/persistence/models.py         # EDIT: TravelSnapshotRow; ProposalRow.travel_snapshot_fingerprint
apps/api/src/dispatch_api/api/persistence/repository.py     # EDIT: upsert_travel_snapshot, get_travel_snapshot, list_proposals, proposal-detail lookups
apps/api/src/dispatch_api/api/routers/schedules.py          # EDIT: recorder + snapshot write; + GET by id, GET list
apps/api/src/dispatch_api/api/routers/overrides.py          # EDIT: recorder + snapshot write
apps/api/src/dispatch_api/api/dto/proposal_history.py       # NEW: detail/list/summary DTOs
apps/api/src/dispatch_api/api/errors.py                     # EDIT: travel_provider_unidentified, travel_snapshot_inconsistent
apps/api/migrations/versions/0005_add_travel_snapshots.py   # NEW
apps/api/scripts/replay_proposal.py                         # NEW: developer CLI, no network
apps/api/tests/fakes.py                                     # EDIT: describe(); + ScriptedTravelTimeProvider
apps/api/sample_data/travel.py                              # EDIT: describe()
apps/api/tests/... (section 9)                              # NEW/EDIT
docs/specs/proposal-history.md                              # this file
docs/BUILD_PLAN.md, docs/PROJECT_DECISIONS.md, docs/ARCHITECTURE.md, AGENTS.md
                                                            # EDIT at closeout only (stage record, decisions)
```

No change to `models.py`, `validation.py`, `constraints.py`, `optimizer.py`,
`independent_validator.py`, `explanations.py`, `services/scheduling.py`, `services/fingerprint.py`,
`services/canonical.py`, `services/approval*.py`, `services/exports*.py`, `connectors/`, or
`apps/web/` (unless Q12 approves the UI slice).

## 11. Verification commands

```bash
cd apps/api && uv run ruff format --check . && uv run ruff check . && uv run mypy
cd apps/api && uv run pytest                                  # full default suite
cd apps/api && uv run pytest tests/api tests/test_travel_snapshot.py tests/test_replay_service.py -q
cd apps/api && uv run pytest tests/corpus -q -m "not slow"    # generation smoke, unchanged schedules
cd apps/api && uv run alembic upgrade head && uv run alembic downgrade -1 && uv run alembic upgrade head
cd apps/api && uv run python scripts/replay_proposal.py <proposal_id>
```

No live Google run is required by any test in this stage.

## 12. Frontend — presented, not started

`docs/BUILD_PLAN.md` and `docs/specs/frontend.md` §17 both list a proposal-history UI as out of
scope pending its own approval. Proposed minimal slice, for a separate yes/no:

- `apps/web/src/lib/api/proposals.ts`: `listProposals()`, `getProposal(id)` typed clients.
- A "Previous proposals" panel (list of `ProposalSummaryDTO`: day, created, kind, counts,
  approval badge, provider) with a "Reopen" action that loads `ProposalDetailResponseDTO` into
  the existing `WorkspaceState.proposals` + `inspectedProposalId`, reusing `ProposalTabs`,
  `ScheduleView`, `UnscheduledView`, `ApprovalPanel`, `ExportPanel` unchanged.
- URL carries `?proposal=<id>` so a refresh reopens the same proposal via `GET` — no
  `localStorage`/`sessionStorage` of operational data (frontend Q7 stays honoured).
- Reopening does not restore `currentSchedulingRequest`/`importResult`; "Simulate change" on a
  reopened proposal already works from the server-side baseline (`/overrides/simulate` loads it).
- Vitest coverage: list renders, reopen loads detail, refresh with `?proposal=` reopens, unknown
  id shows the existing error treatment.

Not proposed: redesign, route-per-step, search, deletion, editing.

## Approval questions

- **Q1 — Stage order.** Insert `proposal-history` after `pilot`, before `access-control`, and
  make it the active stage for this work (`pilot` returns to active afterwards, its baselines
  untouched). Alternative: treat this as a `pilot`-stage defect fix — rejected by the author
  because `pilot` is verification-only and this adds a table and two endpoints.
- **Q2 — Snapshot table keyed by content (`travel_snapshot_fingerprint` PK, dedup) with a
  nullable FK column on `proposals`,** mirroring `scheduling_requests`. Alternative: one snapshot
  row per proposal keyed by `proposal_id` (no dedup, no proposals column change) — simpler
  migration, but "same routing snapshot" becomes a comparison instead of a shared identity.
  Author recommends content-keyed.
- **Q3 — Additive `DescribedTravelTimeProvider` Protocol + fail-closed
  `TRAVEL_PROVIDER_UNIDENTIFIED`.** Alternative: have the composition root pass identity
  explicitly — rejected because the provider is the only honest source of its own version.
- **Q4 — Record `distance_meters`.** It is unused by any HC/solver but part of the existing
  contract and was the attribution evidence on 2026-09-07. Alternative: durations only.
- **Q5 — Snapshot consistency violation fails the request (`TRAVEL_SNAPSHOT_INCONSISTENT`)**
  rather than persisting the last-observed value. Author recommends fail-closed.
- **Q6 — No per-leg retrieval timestamp** (snapshot-level `first_captured_at` only), for the
  cache-provenance reason in section 3.1. Alternative: extend the provider to expose per-value
  fetch time — a `production_travel` change, deferred.
- **Q7 — Replay as service function + developer CLI, no HTTP endpoint.**
- **Q8 — `POST /generate`/`/simulate`/`/overrides/simulate` response bodies unchanged** (no new
  metadata field, no `Location` header); the travel fingerprint is visible via `GET`. Keeps
  settled idempotency bodies valid and avoids a public DTO change. Alternative: add
  `metadata.travel_snapshot_fingerprint` additively.
- **Q9 — Approval and export binding semantics unchanged this stage.** Requiring an
  `expected_travel_snapshot_fingerprint` on `/approve` is a later, separate approval-semantics
  decision; this stage only makes it possible.
- **Q10 — `GET` writes no audit row.** Reads change no state and are not consequential
  operations; a write-on-read path would violate "no write during GET" and add a failure mode to
  a pure read. Alternative: audit reads once actor identity exists (access-control stage).
- **Q11 — List bounded by `operating_day` + `limit` (max 200) + `truncated`, no cursor.**
- **Q12 — Frontend slice (section 12): approve now, or stop after backend retrieval.** Author
  recommends approving it in the same stage: the backend endpoints have no product caller
  otherwise, and the slice reuses every existing component.

## Out of scope

Everything listed in section 8; solver research; the marketing website; any HC/SO/IV change;
any change to `TravelTimeProvider.get_travel_estimate`/`TravelEstimate`; execution/write-back;
snapshot staleness/refresh policy; access control.

## Human-stop conditions

Stop before implementation if the plan requires changing `compute_input_fingerprint` or
`compute_proposal_fingerprint` output, any approval/export binding rule, HC1-HC13, SO1/SO2, the
optimizer, the validator, the explanations layer, `TravelTimeProvider.get_travel_estimate`, or
adding any dependency; or if Q1–Q12 are not each explicitly decided.
