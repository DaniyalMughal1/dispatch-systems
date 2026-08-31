# Approval Workflow Stage — Binding Explicit Human Approval to an Exact Immutable Proposal

## Status

**Proposed. Not approved for implementation until this document is approved.** Written for the
`approval-workflow` build-plan stage per its BUILD_PLAN scope: "Bind explicit human approval to the
exact proposal and input/data version before any consequential action."

## Goal

Let a human operator explicitly approve one exact, already-computed, immutable proposal, in a way
that:

- can never be silently reinterpreted as "approve whatever schedule is current,"
- can never be reused by a different proposal (even one built from identical `SchedulingRequest`
  content),
- creates a durable, typed fact a future execution/export/connector capability can check before
  doing anything consequential,
- executes nothing itself. This stage adds no execution, write-back, export, or connector
  capability — only the typed approval fact and a deterministic validity check future stages must
  call.

```text
baseline persisted proposal (immutable, already computed)
      |
typed ApproveProposalRequest (expected_proposal_fingerprint + optional note)
      |
verify: proposal exists, caller's expected_proposal_fingerprint matches the stored one
      |
persist one immutable approvals row + one audit_events row (atomic)
      |
ApprovalResponse (approval_id, proposal_id, proposal_fingerprint, input_fingerprint, approved_at)
```

No execution. No write-back. No export. No connector call. `require_valid_approval_or_raise()` is
a new, typed, callable contract this stage establishes for a future stage to use — it is not wired
into any operational action here, because no operational action exists yet (mirrors the
independent-validator stage's own `validator-operational-wiring-deferred` precedent: define the
capability now, wire it into a real caller when that caller exists).

## 1. Inventory: what proposal/input/data identity is actually persisted today

Read directly from `dispatch_api/api/persistence/models.py`, `dispatch_api/services/types.py`,
`dispatch_api/services/fingerprint.py`, and `dispatch_api/production_travel/` — nothing assumed.

| Concept | Persisted? | Where | Notes |
|---|---|---|---|
| `proposal_id` | Yes | `proposals.proposal_id` (UUID PK) | Minted fresh (`uuid.uuid4()`) per `/generate`/`/simulate` HTTP call in `routers/schedules.py` — even byte-identical `SchedulingRequest` content across two separate calls gets two distinct `proposal_id`s (idempotency replay is the only way two calls share one). |
| `proposal_version` | Yes | `proposals.proposal_version` | Always `1` today — no mutable "schedule" aggregate exists; the column exists for a future revision system. |
| `proposal_fingerprint` | Yes | `proposals.proposal_fingerprint` (TEXT) | SHA-256 over `{fingerprint_schema_version, input_fingerprint, objective_set, canonicalize(SchedulingResult)}` — a content-identity digest over the **already-computed** schedule (assignments' `scheduled_pickup_time`/`scheduled_dropoff_time`, which are themselves already a function of whatever travel-time data the optimizer used at solve time). Immutable once written; `proposals` rows are never updated. |
| `input_fingerprint` | Yes | `proposals.input_fingerprint` (FK), `scheduling_requests.input_fingerprint` (PK) | SHA-256 over `{fingerprint_schema_version, canonicalize(SchedulingRequest)}` — `SchedulingRequest` content only. Explicitly documented (`app-services-input-fingerprint-semantics`) as **not** a complete external "data version": no routing snapshot, provider cache contents, or vendor response provenance is bound. |
| Full `SchedulingRequest` payload | Yes | `scheduling_requests.canonical_request_json` | Deduplicated by `input_fingerprint`; reconstructible losslessly (`scheduling_request_from_json`, proven by the manual-overrides stage's round-trip regression test). |
| Full computed schedule | Yes | `proposals.canonical_schedule_json` | Canonical `SchedulingResult` (assignments + exceptions). |
| Full explanation | Yes | `proposals.canonical_explanation_json` | Canonical `SchedulingExplanation`. |
| `objective_set` identifier | Yes | `proposals.objective_set` | `OBJECTIVE_SET_IDENTIFIER = "dispatch-scheduling-so1-so2-v1"` — truthfully identifies SO1/SO2, no SO3. |
| `fingerprint_schema_version` | Yes | `proposals.fingerprint_schema_version`, `scheduling_requests.fingerprint_schema_version` | Currently `"v1"`. |
| `proposal.kind` | Yes | `proposals.kind` | `"generated"` \| `"simulated"`. |
| `correlation_id` | Yes | `proposals.correlation_id`, `audit_events.correlation_id`, `manual_overrides.correlation_id` | Caller-identity for one invocation — deliberately independent of fingerprints. |
| `created_at` / `submitted_at` / `occurred_at` | Yes | per table | Wall-clock timestamps, not content-identity. |
| Manual-override identity | Yes | `manual_overrides` (`override_id`, `baseline_proposal_id`, `resulting_simulation_proposal_id`, both FK to `proposals`) | A manual override's resulting proposal always has `kind="simulated"` and its own distinct `proposal_id` — never the baseline's. |
| CSV import provenance (`ImportProvenance`/`RowProvenance`) | **No** | Returned only in the `POST /v1/imports/csv` HTTP response | Confirmed by grep: no persistence model exists. Already a known, separately tracked BUILD_PLAN gap (`docs/PROJECT_DECISIONS.md`'s csv-import section), unrelated to approval — not addressed here. |
| Travel/routing provenance | **No** | Nowhere | See section 2 — this is the gap this spec was specifically asked to characterize. |
| `actor_id` (any authenticated caller identity) | Column exists, always `NULL` | `audit_events.actor_id`, `manual_overrides.actor_id` | No authentication exists yet (`access-control` stage, not started). |

**Conclusion**: everything needed to identify one exact, immutable, already-computed proposal —
its content, its input, its objective semantics, its schema version — is already durably
persisted and content-addressed. What is **not** persisted is any record of the external routing
data that influenced how that schedule was computed. Section 2 analyzes exactly what that means
for approval.

## 2. The routing-snapshot gap — read directly from the code, not assumed

Traced `TravelEstimate` from `dispatch_api.travel.TravelTimeProvider` through
`dispatch_api.production_travel` to `dispatch_api.optimizer`:

- **Which estimates influence optimizer decisions**: `optimizer.py`'s `_resolve_duration()` calls
  `resolve_travel_estimate()` and extracts only `TravelEstimate.duration_seconds` (an `int`) to
  build CP-SAT arc-timing constraints. `distance_meters` is fetched but never used by the
  optimizer (confirmed: no reference to `distance_meters` anywhere in `optimizer.py`). The `int`
  duration values feed directly into which assignments are feasible and what
  `scheduled_pickup_time`/`scheduled_dropoff_time` result.
- **Are the exact estimates persisted?** No. `TravelEstimate` objects are never attached to
  `Assignment`, `SchedulingResult`, or any persisted row. Only their *consequence* — the resulting
  assignment timestamps, inside `canonical_schedule_json` — is durable. The raw
  `duration_seconds`/`distance_meters` pair used for any specific origin/destination pair at solve
  time cannot be recovered from persisted data after the fact.
- **Is provider/routing-mode identity persisted?** No. `GoogleRoutesTravelTimeProvider` defines
  `PROVIDER_VERSION = "google-routes-v1"` and `ROUTING_MODE = "TRAFFIC_UNAWARE"` as module
  constants — confirmed by grep, these two names appear **only** inside
  `dispatch_api/production_travel/`. Neither crosses into `ScheduleMetadata`, `ProposalRow`, any
  fingerprint preimage, or any DTO.
- **Does route-data content identity exist?** No. `TravelEstimateCache` is in-process,
  in-memory, per-provider-instance, TTL-scoped (24h positive / 5min negative per
  `travel-provider-cache-design`) — never persisted across a process restart, never hashed, never
  given any identity a later reader could check.
- **Could identical `SchedulingRequest` content later produce a different proposal?** Yes, and
  this is not hypothetical: a re-solve with a warm-vs-cold cache, an expired TTL, a
  Google-Routes-side data update, or simply calling `/generate` again minutes later can each
  legitimately return different `duration_seconds` values for the same coordinate pair, which can
  change which trips are feasible and what the resulting `scheduled_pickup_time`/
  `scheduled_dropoff_time` values are — i.e. a **different** `proposal_fingerprint` for the
  **same** `input_fingerprint`. `input_fingerprint` was never designed to prevent this
  (`app-services-input-fingerprint-semantics` already states this honestly: "does NOT represent a
  complete external data version").

**What this means for approval, precisely — do not overclaim, do not underclaim:**

- `proposal_fingerprint` **does** truthfully, immutably identify one exact, already-computed
  schedule — the assignment timestamps it hashes are frozen facts about a specific past
  computation, unaffected by anything Google Routes returns tomorrow. Binding an approval to
  `(proposal_id, proposal_fingerprint)` is a completely sound, non-fabricated claim: **"a human
  explicitly approved this exact, already-decided schedule."**
- `proposal_fingerprint` does **not** prove that re-running the same `SchedulingRequest` today
  would reproduce the same schedule, and it does **not** prove the approved schedule's routing
  assumptions still hold at some later moment (e.g. right before a future execution/write-back
  call). No routing snapshot exists to answer that question either way.
- These are two different claims. This stage's approval concept only needs the first one. The
  second one is an **execution-time re-verification concern**, not an **approval-time identity
  concern** — approval never claims a proposal remains operationally safe to execute at an
  arbitrary future moment; that would need to be a property of whatever future execution capability
  is eventually built, not of approval.

### Recommendation: **Option A**, stated honestly, not silently

All data needed to make **this stage's actual claim** — "a human explicitly approved this exact,
already-computed, immutable proposal" — is already durably bound (`proposal_id` +
`proposal_fingerprint`, transitively covering `input_fingerprint`, `objective_set`, and
`fingerprint_schema_version`). Approval can proceed directly on this basis.

This is explicitly **not** Option C (approval records that are prohibited from being considered
valid) — there is no truthful reason to withhold operational validity from an approval of an
already-immutable, already-computed proposal; the gap does not make that specific claim untrue.

This is explicitly **not** full Option B (a new routing/data-snapshot table) **this stage** —
nothing calls or needs it yet (no execution capability exists), and building it speculatively
would be exactly the premature infrastructure CLAUDE.md's MVP-only principle prohibits.

**One deliberately flagged, lightweight, *optional* B-lite variant** (approval question Q6):
record `PROVIDER_VERSION`/`ROUTING_MODE` as two new nullable fields on `ScheduleMetadata`/
`ProposalRow` now, purely for forward audit value (cheap, additive, no behavior change) — versus
deferring even that until a real future caller needs it. Recommended default: **defer**, matching
`app-services-provider-injected-not-constructed`'s existing discipline of keeping
`dispatch_api.services` vendor-agnostic; raised as a question rather than decided unilaterally.

**Carried into BUILD_PLAN as an explicit, unchecked future item** (not solved here): before any
future execution/write-back stage allows an approved proposal to trigger a real consequential
action, that stage must decide for itself whether "approved" needs to be re-verified against
current routing/operational conditions, and if so, design the routing/data-snapshot binding this
stage deliberately does not build. This spec's approval concept must never be cited later as
already having solved that question.

## 3. Approval record

New domain type, `dispatch_api/services/approval_types.py` (mirrors `comparison_types.py`'s "shape
only" convention — no orchestration logic lives here):

```python
@dataclass(frozen=True)
class ApprovalFact:
    """One immutable historical fact: a human explicitly approved one exact proposal."""
    approval_id: ApprovalId  # NewType("ApprovalId", uuid.UUID)
    proposal_id: uuid.UUID
    proposal_fingerprint: str
    input_fingerprint: str
    proposal_version: int
    approved_at: datetime
    correlation_id: CorrelationId
    actor_id: str | None  # always None until access-control exists — never fabricated
    note: str | None
```

Persisted as `ApprovalRow` (section 12). No `users`/`roles` table. No approval-status enum beyond
"approved exists or it doesn't" — no draft/pending/expired states invented (nothing in this stage
produces or checks them).

## 4. Human approval semantics without authentication

An explicit, intentional operator action in the frontend (a two-step confirm — see section 13, not
a single incidental click) is recorded as the human-approval fact. `actor_id` stays `NULL`,
exactly like every other `actor_id` column in this schema — never fabricated, never inferred from
a session cookie or IP address that would misrepresent an authenticated identity that does not
exist.

**Analysis: does the lack of authentication block approval, or permit it?** CLAUDE.md's actual
requirement (`docs/PRODUCT.md`'s "Human approval principle") is "explicit human approval for the
exact proposal," auditable — it does not require *authenticated* approval as a precondition.
`docs/PROJECT_DECISIONS.md`'s `proposal-bound-human-approval` decision says the same. Nothing in
the approved architecture conditions "a human approved this" on "we know *which* human." This
stage can honestly satisfy "explicit, recorded human approval tied to the exact proposed change"
today; it cannot yet honestly satisfy "authenticated, attributable approval," and must not claim
to. This is recorded as a real, explicit MVP limitation (matching the project's existing
not-yet-true disclosures, e.g. `sample-data-not-operator-reviewed`,
`travel-provider-not-live-verified`) and flagged in the pilot gate (section 15 /
`docs/BUILD_PLAN.md`'s MVP pilot gate) as a requirement to revisit once `access-control` exists —
not a blocker for this stage.

## 5. Approval validity — the deterministic capability future capabilities must call

`dispatch_api/services/approval.py` (mirrors `dispatch_api/services/comparison.py`'s pure,
side-effect-free, independent-of-other-services shape):

```python
class ApprovalInvalidCode(Enum):
    NO_APPROVAL_EXISTS = "no_approval_exists"
    PROPOSAL_FINGERPRINT_MISMATCH = "proposal_fingerprint_mismatch"

@dataclass(frozen=True)
class ApprovalValidity:
    valid: bool
    approval: ApprovalFact | None      # populated iff valid
    reasons: tuple[ApprovalInvalidCode, ...]   # populated iff not valid

def check_approval_validity(
    approval: ApprovalFact | None,           # already loaded by the caller from persistence
    *,
    proposal_id: uuid.UUID,
    expected_proposal_fingerprint: str,
) -> ApprovalValidity:
    """Pure, non-raising -- mirrors validate_schedule()'s established contract
    (validator-pure-and-raising-contract). Does no I/O itself; the caller is responsible for
    loading the ApprovalRow (if any) for proposal_id first, exactly as compare_proposals's
    caller loads ProposalRows before calling it."""

def require_valid_approval_or_raise(
    approval: ApprovalFact | None, *, proposal_id: uuid.UUID, expected_proposal_fingerprint: str
) -> ApprovalFact:
    """Thin fail-loud wrapper -- mirrors validate_schedule_or_raise(). Raises
    ApprovalNotValidError (new ApplicationServiceError subclass) if check_approval_validity(...)
    is invalid; otherwise returns the ApprovalFact."""
```

Only `proposal_fingerprint` is checked (not a separately-passed `input_fingerprint`) — a
proposal's `proposal_fingerprint` preimage already transitively includes `input_fingerprint`, so a
second, independent input-fingerprint check would be redundant information already covered by the
first (see approval question Q7 if the reviewer wants the redundant check anyway for
defense-in-depth). `ApprovalFact.input_fingerprint` is still stored and returned for display/audit
purposes (section 3) — just not re-checked as a second validity gate.

**Not wired into anything this stage.** No execution/export/connector capability exists yet to
call it from. This mirrors `validator-operational-wiring-deferred` exactly: the typed contract is
established now so the first real future caller has an existing, tested capability to call rather
than reinventing the check inline.

## 6. Invalidation semantics

**No revocation/invalidation logic is needed — the design is correct by construction, not by a
special rule:**

- `ApprovalRow.proposal_id` is `UNIQUE` and FK's to the exact immutable `proposals.proposal_id`
  being approved. Approval is 1:1 with one specific proposal row, never with "the current
  proposal" in any looser sense.
- A new `/generate` or `/simulate` call — even with byte-identical `SchedulingRequest` content —
  mints a fresh `proposal_id` (section 1). It is a different row from day one; it was never
  covered by the old approval, so there is nothing to invalidate.
- A manual override's resulting proposal has its own, distinct `proposal_id` (never equal to its
  baseline's) — confirmed by `manual-overrides-derived-request-not-result`. It does not inherit
  the baseline's approval by construction.
- A CSV re-import followed by a new `/generate`/`/simulate` call produces a new proposal the same
  way.
- Approvals are therefore correctly immutable historical facts: `ApprovalRow` is never updated or
  deleted once written (mirrors `proposals`/`manual_overrides`'s own immutability discipline).
  "Proposal B requires another approval" is not a rule this stage enforces procedurally — it is a
  structural consequence of every proposal already having a distinct, immutable identity.

## 7. Approvable proposal types

**Both `kind="generated"` and `kind="simulated"` proposals may be approved.** Restricting approval
to `kind="generated"` only would make a manual override's resulting proposal — always
`kind="simulated"` by design (`manual-overrides-derived-request-not-result`) — permanently
unapprovable, which would defeat a primary reason an operator makes an override (to reach a plan
they now want to approve). Nothing in `docs/BUILD_PLAN.md`'s approval-workflow scope restricts
approval by `kind`.

**Approval never changes or replaces the `kind` badge.** The frontend renders "Approved" as an
*additional*, independent status alongside the existing, unmodified `ProposalBadge` — a simulated
proposal that has been approved still shows **both** "Simulation — not executed" and "Approved."
Approval is a fact about human sign-off; `kind` is a fact about whether `generate_schedule()` or
`simulate_schedule()` produced it. Neither implies the other, and approval must never be described
or rendered as execution.

## 8. Approval API

**`POST /v1/schedules/{proposal_id}/approve`**, `operation_id="approveScheduleV1"` — matches the
existing `/v1/schedules/*` prefix and `<verb>ScheduleV1` convention
(`generateScheduleV1`/`simulateScheduleV1`/`compareSchedulesV1`/`simulateManualOverrideV1`).

```python
class ApproveProposalRequestDTO(BaseModel):
    model_config = {"extra": "forbid"}
    expected_proposal_fingerprint: str
    note: str | None = None

class ApprovalResponseDTO(BaseModel):
    approval_id: uuid.UUID
    proposal_id: uuid.UUID
    proposal_version: int
    proposal_fingerprint: str
    input_fingerprint: str
    kind: Literal["generated", "simulated"]  # copied from the approved proposal, for display
    approved_at: datetime
    note: str | None
```

Only `expected_proposal_fingerprint` is required (no separate `expected_input_fingerprint` field
in the request body either — same redundancy reasoning as section 5; flagged as the same approval
question Q7). This matches the manual-overrides endpoint's own precedent of a single
`baseline_proposal_fingerprint` body field, not a real HTTP `If-Match`/ETag mechanism.

The router calls exactly: `get_proposal` → 404 if missing → fingerprint check → claim idempotency →
uniqueness check (section 9) → `insert_approval` → `insert_audit_event` → settle idempotency
(existing repository functions plus the two new ones this stage adds) — no direct optimizer call,
no direct `dispatch_api.services` orchestration beyond the pure `check_approval_validity` shape
defined in section 5 (not even called by this endpoint itself, since approving does not need to
*validate* an approval, only *create* one).

`Idempotency-Key` is **required** — matches the manual-overrides endpoint's own established
reasoning exactly: this operation creates one durable `approvals` row and one audit record in one
call; a retry without a supplied key could otherwise be ambiguous about whether a second approval
attempt is intended.

## 9. Duplicate approval semantics

**Smallest V1 rule: a proposal may be approved at most once.** `approvals.proposal_id` is
`UNIQUE NOT NULL`. A second, distinct approval attempt (a different `Idempotency-Key`, or the same
key with a materially different request) targeting an already-approved proposal returns
`409 PROPOSAL_ALREADY_APPROVED`, with the existing approval's identity in `details` — never a
silent second success, never an error that hides the fact an approval already exists. No
multi-approver workflow, no quorum, no "latest approval wins" semantics.

## 10. Revoke/reject

**Not built this stage.** No execution/export/connector capability exists yet for a stale approval
to operationally endanger — nothing currently checks "is there any approval" without also
requiring an exact `proposal_id` + `proposal_fingerprint` match (section 6), so an approval an
operator regrets is simply irrelevant the moment they approve a different (corrected) proposal
instead; there is no path by which an unwanted approval could cause an unwanted consequential
action today, because no consequential action exists. Building revoke now would be speculative
administration for a workflow this stage does not create. Revisit only when a real future
execution stage's design shows revoke is actually required.

## 11. Audit

**No new column on `audit_events`.** New `event_type` value: `"proposal_approved"` on success (the
existing best-effort `manual_override_failed`-style pattern covers a rejected attempt with
`event_type="proposal_approval_failed"`). `audit_events.proposal_id` (existing, nullable column)
is set to the approved `proposal_id`; `audit_events.correlation_id` is the same correlation id
recorded on the `ApprovalRow`, which is the join key back to the fuller `approvals` row when
needed — exactly the same "no new column, join via existing columns" pattern
`manual-overrides-audit-reuse` already established, and for the same reason: `audit_events`
already has everything needed to join. `actor_id` remains `NULL`.

## 12. Persistence

One new table, additive, no migration touches an existing table:

```python
class ApprovalRow(Base):
    __tablename__ = "approvals"

    approval_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    proposal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("proposals.proposal_id"), nullable=False, unique=True
    )
    proposal_fingerprint: Mapped[str] = mapped_column(Text, nullable=False)
    input_fingerprint: Mapped[str] = mapped_column(Text, nullable=False)
    proposal_version: Mapped[int] = mapped_column(Integer, nullable=False)
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    correlation_id: Mapped[str] = mapped_column(Text, nullable=False)
    actor_id: Mapped[str | None] = mapped_column(Text, nullable=True)  # always NULL, no auth yet
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
```

- FK: `approvals.proposal_id -> proposals.proposal_id`, real, Postgres-enforced (verified the same
  way `manual_overrides`' FKs were: an opt-in `live_db` test proving a dangling reference raises
  `IntegrityError`).
- Uniqueness: `proposal_id UNIQUE` is the entire duplicate-approval rule (section 9) — no
  application-level "check then insert" race; the database constraint is the sole authority,
  matching this project's established idempotency/dedup discipline
  (`docs/specs/scheduling-api.md` section 9's own "never an in-memory check" rule).
- Immutability: `ApprovalRow` is never updated or deleted after insert — same discipline as
  `proposals`/`manual_overrides`.
- Migration: one new Alembic revision (`0003`), `down_revision` pointing at manual-overrides'
  `0002` head. No execution table, no routing-snapshot table (section 2's Option A).
- Transaction semantics: mirror the manual-overrides endpoint's own atomic block exactly —
  `insert_approval` + `insert_audit_event` + `settle_idempotency_key` inside one try block;
  any exception rolls back and returns `500 PERSISTENCE_FAILED`, leaving the idempotency claim
  unsettled for a clean retry (proven pattern, already live-`db`-tested for manual-overrides).

## 13. Frontend

Minimal addition to the existing `apps/web` operator product (not the marketing site — this
terminal does not touch marketing/branding work):

- An "Approve this proposal" action next to the inspected proposal (`ProposalActions.tsx` area,
  alongside "Simulate change"), for both generated and simulated proposals (section 7).
- **Intentional two-step confirmation**, not a single click: clicking "Approve" opens a
  confirmation panel showing the exact `proposal_id`, `proposal_fingerprint`, and
  `input_fingerprint` being approved (truthful identity, not a summary), plus an optional note
  field; a second, explicit "Confirm approval" click submits the request. This mirrors the
  weight of the action ("this proposal fingerprint, specifically") rather than a generic OK/Cancel.
- On success: an "Approved" badge renders **alongside**, never replacing, the existing
  `ProposalBadge` ("Generated" / "Simulation — not executed"). A small note states plainly that a
  different or regenerated proposal is not covered by this approval and needs its own.
- No "Executed" / "Dispatched" / "Live" / "Sent" language anywhere — approval is not execution,
  and no execution capability exists to describe truthfully even if the frontend wanted to.
- No approval history/administration UI, no revoke button (section 10).

## 14. Testing plan (once approved)

New backend test modules: `apps/api/tests/test_approval.py` (pure `check_approval_validity` unit
tests, no HTTP/DB), `apps/api/tests/api/test_approval_router.py` (HTTP integration, mirrors
`test_overrides_router.py`'s fixture style), plus a narrowly-scoped
`apps/api/tests/api/live_db/test_approval_postgres.py` reusing the existing shared
`postgres_url`/`migrated_postgres_session_factory` fixtures. New frontend tests alongside the
existing `apps/web` suite. All synthetic data only.

1. Approving an exact, valid proposal succeeds and returns the correct `ApprovalResponseDTO`.
2. Stale `expected_proposal_fingerprint` → `409 PROPOSAL_FINGERPRINT_MISMATCH`, no row written.
3. Unknown `proposal_id` → `404 PROPOSAL_NOT_FOUND`.
4. `ApprovalRow` is immutable and persisted correctly (`proposal_id`, `proposal_fingerprint`,
   `input_fingerprint`, `proposal_version`, `correlation_id`, `actor_id is None`).
5. The approved `proposals`/`scheduling_requests` rows are byte-identical before and after
   approval (never mutated).
6. A second `/generate`/`/simulate` call, even with identical input, produces a new `proposal_id`
   that has **no** approval — `check_approval_validity` for it returns `NO_APPROVAL_EXISTS`.
7. A manual override's resulting simulation proposal does not inherit the baseline's approval —
   explicit test using the manual-overrides flow.
8. A CSV re-import followed by a new `/generate`/`/simulate` call does not inherit any prior
   approval.
9. `check_approval_validity`/`require_valid_approval_or_raise`: valid case, `NO_APPROVAL_EXISTS`
   case, `PROPOSAL_FINGERPRINT_MISMATCH` case — explicit assertions on the typed result/exception.
10. `Idempotency-Key` replay: same key + same request replays the identical stored response, no
    second `approvals` row.
11. Same key + materially different request → `409 IDEMPOTENCY_KEY_CONFLICT`.
12. Missing `Idempotency-Key` header → `422 REQUEST_SCHEMA_INVALID`.
13. Re-approving an already-approved proposal (different key or same key/different body) →
    `409 PROPOSAL_ALREADY_APPROVED`, with the existing approval's identity in `details`; no second
    row.
14. Forced persistence failure rolls back with no orphan `approvals` row and no orphan settled
    idempotency state (mirrors the manual-overrides rollback test exactly).
15. `audit_events` gets exactly one `proposal_approved` row on success, with `proposal_id`/
    `correlation_id` correctly set; a rejected attempt gets a best-effort
    `proposal_approval_failed` row instead.
16. Migration `0002 -> 0003 -> 0002 -> 0003` on SQLite (extends the existing pattern to six
    tables).
17. Real PostgreSQL `live_db` coverage: migration cycle; `approvals.proposal_id`'s FK is actually
    enforced (dangling reference → `IntegrityError`); the `UNIQUE` constraint on `proposal_id` is
    actually enforced at the database level, not just application logic; atomic four-part
    persistence (approval + audit + idempotency settlement) on success; rollback-orphan behavior
    on a forced failure.
18. Frontend: confirmation panel shows the exact `proposal_id`/`proposal_fingerprint`/
    `input_fingerprint`; "Approved" badge renders alongside (not replacing) the existing
    `ProposalBadge`; a simulated-and-approved proposal shows both badges simultaneously.
19. No automatic approval is ever triggered by `compare_proposals`/`/compare` — approval only ever
    results from the explicit `/approve` call.
20. Static tripwire: no file under the new approval router/module imports `dispatch_api.optimizer`
    directly (mirrors the existing controller-boundary tripwire's exact pattern — the existing
    generic test, which scans all of `dispatch_api/api/`, already covers this without a new test).
21. Static/code-review check: no new `ConstraintType`/hard-constraint value, no new optimizer
    objective, and no modification to `optimizer.py`/`constraints.py`/`travel.py`/
    `production_travel/*` anywhere in the diff (this stage adds no routing-snapshot capability
    per the Option A recommendation).

## 15. What would over-engineer this stage (explicitly not built)

Execution/write-back of any kind; vendor synchronization; exports; authentication/roles/scoped
authorization (still `NULL` actor identity); multi-approver/quorum workflow; digital signatures;
agent/LLM approval of any kind; automatic approval derived from comparison or any other signal;
notifications; live GPS; new optimizer objectives or hard constraints; a routing/data-snapshot
table (Option B, deferred — section 2); revoke/unapprove (section 10); approval history/retrieval
UI beyond the single inspected-proposal view; a `GET`/`PATCH`/`DELETE` surface for `approvals`.

## 16. File-by-file implementation plan

Not built this turn — listed for the eventual approved implementation pass:

```text
apps/api/
  src/dispatch_api/services/approval_types.py                       (new — section 3/5)
  src/dispatch_api/services/approval.py                             (new — section 5)
  src/dispatch_api/services/errors.py                                (add ApprovalNotValidError)
  src/dispatch_api/api/dto/approval.py                                (new — section 8)
  src/dispatch_api/api/persistence/models.py                          (add ApprovalRow, section 12)
  src/dispatch_api/api/persistence/repository.py                       (add insert_approval(),
                                                                         get_approval_by_proposal_id())
  src/dispatch_api/api/routers/approval.py                             (new — section 8)
  src/dispatch_api/api/errors.py                                       (add PROPOSAL_FINGERPRINT_MISMATCH,
                                                                         PROPOSAL_ALREADY_APPROVED helpers)
  src/dispatch_api/api/app.py                                          (one include_router line)
  migrations/versions/0003_add_approvals.py                            (new — section 12)
  tests/test_approval.py                                               (new)
  tests/api/test_approval_router.py                                    (new)
  tests/api/live_db/test_approval_postgres.py                          (new — narrowly scoped)
  tests/api/test_migrations.py                                         (extend to six tables)

apps/web/
  src/lib/api/approval.ts                                            (new — approveProposal())
  src/lib/api/types.ts                                                (regenerated)
  src/components/workspace/ApprovalPanel.tsx                          (new — section 13)
  src/components/workspace/ProposalBadge.tsx                          (edit — add Approved badge, additive)
  src/components/workspace/Workspace.tsx                               (wire the approve action)
  src/lib/state/WorkspaceContext.tsx / useWorkspace.ts / types/workspace.ts  (extend for approval lifecycle)
  tests/components/ApprovalPanel.test.tsx                              (new)
```

## 17. Allowed paths

- New: `apps/api/src/dispatch_api/services/approval_types.py`,
  `apps/api/src/dispatch_api/services/approval.py`,
  `apps/api/src/dispatch_api/api/dto/approval.py`,
  `apps/api/src/dispatch_api/api/routers/approval.py`,
  `apps/api/migrations/versions/0003_add_approvals.py`,
  `apps/api/tests/test_approval.py`, `apps/api/tests/api/test_approval_router.py`,
  `apps/api/tests/api/live_db/test_approval_postgres.py`.
- Edited (additive only): `apps/api/src/dispatch_api/services/errors.py` (new
  `ApprovalNotValidError`), `apps/api/src/dispatch_api/api/persistence/models.py` (new
  `ApprovalRow` class only), `apps/api/src/dispatch_api/api/persistence/repository.py` (two new
  functions), `apps/api/src/dispatch_api/api/errors.py` (new error helpers),
  `apps/api/src/dispatch_api/api/app.py` (one `include_router` line),
  `apps/api/tests/api/test_migrations.py` (extend table-count assertions to six).
- New under `apps/web/`: `src/lib/api/approval.ts`, `src/components/workspace/ApprovalPanel.tsx`,
  `tests/components/ApprovalPanel.test.tsx`.
- Edited under `apps/web/`: `src/components/workspace/Workspace.tsx`,
  `src/components/workspace/ProposalBadge.tsx` (additive), `src/lib/state/WorkspaceContext.tsx`,
  `src/lib/state/useWorkspace.ts`, `src/types/workspace.ts`, `src/lib/api/types.ts` (regenerated).
- This file: `docs/specs/approval-workflow.md`.
- **No changes** to `dispatch_api/models.py`, `validation.py`, `optimizer.py`, `constraints.py`,
  `independent_validator.py`, `explanations.py`, `travel.py`, `production_travel/*`,
  `services/scheduling.py`, `services/comparison.py`, `services/comparison_types.py`,
  `overrides.py`, `connectors/csv/*`, any existing route/DTO beyond the additive changes named
  above, `audit_events`' schema, or `sample_data/*`. No routing/data-snapshot table (section 2).
  No execution/export/connector code of any kind.

## 18. Verification commands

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

PostgreSQL verification (opt-in `live_db`, matching the manual-overrides stage's own precedent):
spin up a temporary local PostgreSQL instance (or use `DISPATCH_TEST_POSTGRES_URL` if already
configured), run `uv run pytest -m live_db`, tear down.

## 19. Every architecture/product/schema decision requiring approval

- **Q1 — Approvable proposal kinds.** Recommend both `kind="generated"` and `kind="simulated"` may
  be approved (section 7) — confirm, or restrict to `generated` only.
- **Q2 — Duplicate approval rule.** Recommend exactly one approval per `proposal_id`, enforced by a
  `UNIQUE` constraint, `409 PROPOSAL_ALREADY_APPROVED` on a second distinct attempt (section 9) —
  confirm, or allow re-approval to silently succeed/replace.
- **Q3 — Audit schema.** Recommend reusing `audit_events` completely unchanged, joining back to the
  fuller `approvals` row via `correlation_id`/`proposal_id` (section 11) — confirm, or add a new
  `approval_id` column directly to `audit_events` for join-free querying.
- **Q4 — Idempotency-Key requirement.** Recommend required (section 8, matching the
  manual-overrides precedent) — confirm.
- **Q5 — Revoke/unapprove.** Recommend not building it this stage (section 10) — confirm, or
  require a revoke capability now.
- **Q6 — Routing-data gap (the central open question this spec was written to resolve).**
  Recommend **Option A**: approval binds to the exact immutable already-computed proposal, which
  is fully and truthfully identity-bound today; the routing-snapshot gap is a real, explicitly
  documented limitation that constrains a *future execution* stage's own design, not this one —
  confirm Option A, or direct that the lightweight `PROVIDER_VERSION`/`ROUTING_MODE`-on-metadata
  variant (or full Option B) be built now instead.
- **Q7 — Fingerprint check surface.** Recommend checking only `proposal_fingerprint` (which
  transitively covers `input_fingerprint`) in both the API request and
  `check_approval_validity`'s signature (sections 5/8) — confirm, or require an explicit,
  independently-checked `expected_input_fingerprint` as well for defense-in-depth despite the
  redundancy.
- **Q8 — Error code naming.** Recommend reusing the existing generic `PROPOSAL_NOT_FOUND` (404,
  since there is no baseline/candidate ambiguity here unlike manual-overrides) plus two new codes,
  `PROPOSAL_FINGERPRINT_MISMATCH` (409) and `PROPOSAL_ALREADY_APPROVED` (409) — confirm this exact
  naming, or prefer a distinct `APPROVAL_`-prefixed family matching manual-overrides'
  `BASELINE_`-prefixed style instead.
