# Approval Workflow Stage — Binding Explicit Human Approval to an Exact Immutable Proposal

## Status

**Approved for implementation, with the modifications recorded in "Approval decisions" below.**
Written for the `approval-workflow` build-plan stage per its BUILD_PLAN scope: "Bind explicit human
approval to the exact proposal and input/data version before any consequential action."

## Approval decisions

The proposal below (sections 1-19, as originally drafted) was approved **except** for the
following explicit modifications and clarifications, which take precedence over the corresponding
section wherever they conflict. **The single most important correction is the naming/semantic one
in "Exact proposal approval vs. operational readiness" — read it before anything else.**

### Exact proposal approval vs. operational readiness — REQUIRED correction, governs everything below

Two claims must never be conflated, in code, naming, or documentation:

- **A. Exact proposal approval** (this stage builds this): "A human explicitly approved this
  exact, already-computed proposal, identified by `proposal_id` + `proposal_fingerprint`, built
  from this exact `input_fingerprint`." Fully truthful today — every one of those identities is
  already durably persisted (section 1).
- **B. Operational readiness / execution authorization** (this stage does **not** build this and
  must not imply it exists): "It is currently safe to execute/write back this proposal." This
  would additionally require verifying whatever external-data/routing freshness or snapshot
  binding a future execution stage defines — no such binding exists (section 2's routing gap is
  real and unsolved).

Consequently, every capability name in this spec is **renamed** from the original draft to remove
any implication of (B):

| Original draft name | Renamed to | Why |
|---|---|---|
| `require_valid_approval` | `require_exact_proposal_approval` | "Valid" could be misread as "safe/authorized for execution." "Exact" is the actual, narrower claim being made. |
| `check_approval_validity` | `check_proposal_approval` | Same reasoning; also drops "validity" as a standalone noun that invites the same misreading. |
| `ApprovalValidity` (result type) | `ProposalApprovalCheck` | Same reasoning, applied to the result type's own name. |
| *(unnamed in the original draft — the "create" side of approval lived inline in the router)* | `approve_proposal` (new, explicit application-service function) | Section "Approval service" below — approval-creation logic moves out of the HTTP controller into `dispatch_api.services.approval`, matching every other stage's controller-thin discipline. |

**A future execution/export/write-back stage must call BOTH, never either alone:**
1. `require_exact_proposal_approval(...)` (this stage), **and**
2. whatever external-data/routing freshness/snapshot gate that future stage defines (not built
   here, not named here beyond the placeholder BUILD_PLAN item in "Routing gap" below).

This stage's own code, tests, docstrings, and error messages must state this distinction
explicitly wherever the capability is described — never let "approved" read as "authorized to
execute."

### Q1 — Approvable proposal kinds — CONFIRMED as drafted

Both `kind="generated"` and `kind="simulated"` may be approved (section 7, unchanged). Approval
never erases `kind` — a simulated-and-approved proposal shows **both** "Approved" and
"Simulation — not executed" simultaneously.

### Q2 — Duplicate approval rule — CONFIRMED as drafted

`approvals.proposal_id UNIQUE`. A second, distinct approval attempt against an already-approved
proposal returns `409 PROPOSAL_ALREADY_APPROVED` (section 9, unchanged in substance; exact code
confirmed in Q8 below).

### Q3 — Audit schema — CONFIRMED as drafted, ambiguity checked and resolved (no new column)

Reuse `audit_events` completely unchanged. **Checked against BUILD_PLAN's exact wording before
implementation, as instructed**: the still-open master-checklist item reads "Record approval and
execution-outcome audit facts, and distinguish approval/execution IDs from request/operation
IDs." This requires that an approval's identity be *distinguishable* from a request/operation ID
when reading the audit trail — it does not require `approval_id` to appear as a literal column on
`audit_events`. `audit_events.proposal_id` (existing, nullable) is set to the approved
`proposal_id`, and `approvals.proposal_id` is `UNIQUE`, so `audit_events.proposal_id` already
joins to at most one `approvals` row, which carries `approval_id` — fully distinguishable, no
ambiguity, no join-key collision. **No new column is added.** The durable `approval_id` lives in
`approvals`; `audit_events` records the proposal/correlation/outcome facts and is joined through
the approval record, exactly as `manual-overrides-audit-reuse` already established for
`override_id`.

### Q4 — Idempotency-Key requirement — CONFIRMED required, error code CHANGED

`Idempotency-Key` is required on `POST /v1/schedules/{proposal_id}/approve`. **Unlike
manual-overrides** (which let FastAPI's own required-header validation produce the generic `422
REQUEST_SCHEMA_INVALID`), this endpoint declares the header optional at the FastAPI parameter
level and explicitly checks for its absence, raising a dedicated `422 IDEMPOTENCY_KEY_REQUIRED`
(per Q8's exact error-code list) — a materially more specific signal than the generic schema-error
code for what is, precisely, a missing required header on a specific endpoint's specific contract.

### Q5 — Revoke/unapprove — CONFIRMED not built

No revoke, no unapprove, no rejection state, no "superseded_by" field (section 10, unchanged).

### Q6 — Routing-data gap — CONFIRMED Option A, WITH the qualification above

Approval binds `proposal_id` + `proposal_version` + `proposal_fingerprint` + `input_fingerprint` +
the exact persisted proposal payload. It does **not** bind `TravelEstimate` snapshot data,
provider/routing-mode identity, Google response provenance, or current routing freshness (section
2, unchanged analysis). **This stage closes "explicit human approval of an exact proposal." It
does not, and must not be read to, close any future requirement that an operational action
validate routing/external-data freshness** — see "Routing gap — future unchecked requirement"
below, which replaces this spec's original approval-question framing with a firm, recorded
BUILD_PLAN item.

### Q7 — Fingerprint check surface — REVERSED from the original draft's recommendation

The original draft recommended checking only `proposal_fingerprint` (reasoning: it transitively
covers `input_fingerprint`). **This is overridden**: the client must submit **both**
`expected_proposal_fingerprint` and `expected_input_fingerprint`; the server compares **both**
against canonical persisted values independently. Rationale approved: the `approvals` row already
stores both identities regardless, the API contract becomes explicit about exactly what a human is
approving (not just implicitly, via a hash humans cannot inspect), and fingerprint semantics may
evolve independently of each other later (`FINGERPRINT_SCHEMA_VERSION` already exists precisely
because canonicalization can change). This is **not** framed as a second security mechanism — it
is an explicitness/auditability choice, and the server never recomputes or re-derives a proposal
from client-submitted data; both checks are pure equality comparisons against already-persisted,
already-trusted canonical values.

### Q8 — Error codes — CONFIRMED, exact list below (replaces the original draft's proposed set)

| Failure | Status | Code | Source |
|---|---|---|---|
| Proposal not found | 404 | `PROPOSAL_NOT_FOUND` | Existing `proposal_not_found()` helper, unchanged — no baseline/candidate ambiguity exists here (unlike manual-overrides), so the existing generic helper is reused as-is. |
| Caller's `expected_proposal_fingerprint` does not match the stored one | 409 | `PROPOSAL_FINGERPRINT_MISMATCH` | New. |
| Caller's `expected_input_fingerprint` does not match the stored one | 409 | `INPUT_FINGERPRINT_MISMATCH` | New. If both mismatch simultaneously, `PROPOSAL_FINGERPRINT_MISMATCH` is the top-level response code (the larger identity), with `details.reasons` listing both. |
| Proposal already has an approval | 409 | `PROPOSAL_ALREADY_APPROVED` | New — `details` carries the existing approval's identity. |
| Idempotency key reused with a materially different request | 409 | `IDEMPOTENCY_KEY_CONFLICT` | Existing, unchanged. |
| `Idempotency-Key` header missing | 422 | `IDEMPOTENCY_KEY_REQUIRED` | New (Q4) — deliberately not the generic `REQUEST_SCHEMA_INVALID`. |
| Malformed HTTP body (wrong types, missing required field other than the header above) | 422 | `REQUEST_SCHEMA_INVALID` | Existing `RequestValidationError` handler, unchanged. |
| Persistence failure after a successful approval computation | 500 | `APPROVAL_PERSISTENCE_FAILED` | New — deliberately not the generic `PERSISTENCE_FAILED`, for the same specificity reasoning as `IDEMPOTENCY_KEY_REQUIRED`. |
| Anything else unexpected | 500 | `INTERNAL_ERROR` | Existing, unchanged. |

No `PROPOSAL_NOT_APPROVABLE` code — confirmed no concrete approvability invariant exists beyond
"the proposal row exists" (kind never restricts approvability, per Q1), so no such error is
needed.

### Approval service — REQUIRED restructuring

Approval-creation logic (the original draft left inline in the router) moves into
`dispatch_api.services.approval` as an explicit `approve_proposal(...)` function — see the fully
rewritten section 5 below. The HTTP router becomes thin: load canonical data, call the service
function, persist what it returns, map its typed errors to HTTP codes. This matches every other
stage's controller-thin discipline (`api-controllers-transport-only`) exactly, which the original
draft's inline-in-router design for the "create" side did not.

### Human-without-auth, invalidation semantics, frontend confirmation content — CONFIRMED as drafted

Sections 4, 6, and 13 are approved as originally drafted; restated in place below with no
substantive change, only the renamed capability references.

## Goal

Let a human operator explicitly approve one exact, already-computed, immutable proposal, in a way
that:

- can never be silently reinterpreted as "approve whatever schedule is current,"
- can never be reused by a different proposal (even one built from identical `SchedulingRequest`
  content),
- creates a durable, typed fact a future execution/export/connector capability can check before
  doing anything consequential — **as one of at least two required checks, never the sole one**
  (see "Exact proposal approval vs. operational readiness" above),
- executes nothing itself. This stage adds no execution, write-back, export, or connector
  capability.

```text
baseline persisted proposal (immutable, already computed)
      |
typed ApproveProposalRequest (expected_proposal_fingerprint + expected_input_fingerprint + note)
      |
approve_proposal() -- application-service layer: verify both expectations match the canonical
      |                 persisted proposal identity; construct one immutable ApprovalFact; no I/O,
      |                 no scheduling/optimizer call
      |
persist one immutable approvals row + one audit_events row + settle idempotency (atomic)
      |
ApprovalResponse (approval_id, proposal_id, proposal_version, proposal_fingerprint,
                   input_fingerprint, kind, approved_at, note)
```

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
| CSV import provenance (`ImportProvenance`/`RowProvenance`) | **No** | Returned only in the `POST /v1/imports/csv` HTTP response | Confirmed by grep: no persistence model exists. Already a known, separately tracked BUILD_PLAN gap, unrelated to approval — not addressed here. |
| Travel/routing provenance | **No** | Nowhere | See section 2. |
| `actor_id` (any authenticated caller identity) | Column exists, always `NULL` | `audit_events.actor_id`, `manual_overrides.actor_id` | No authentication exists yet (`access-control` stage, not started). |

**Conclusion**: everything needed to identify one exact, immutable, already-computed proposal —
its content, its input, its objective semantics, its schema version — is already durably
persisted and content-addressed. What is **not** persisted is any record of the external routing
data that influenced how that schedule was computed.

## 2. The routing-snapshot gap — read directly from the code, not assumed

Traced `TravelEstimate` from `dispatch_api.travel.TravelTimeProvider` through
`dispatch_api.production_travel` to `dispatch_api.optimizer`:

- **Which estimates influence optimizer decisions**: `optimizer.py`'s `_resolve_duration()` calls
  `resolve_travel_estimate()` and extracts only `TravelEstimate.duration_seconds` (an `int`) to
  build CP-SAT arc-timing constraints. `distance_meters` is fetched but never used by the
  optimizer (confirmed: no reference to `distance_meters` anywhere in `optimizer.py`).
- **Are the exact estimates persisted?** No. `TravelEstimate` objects are never attached to
  `Assignment`, `SchedulingResult`, or any persisted row. Only their *consequence* — the resulting
  assignment timestamps, inside `canonical_schedule_json` — is durable.
- **Is provider/routing-mode identity persisted?** No. `GoogleRoutesTravelTimeProvider` defines
  `PROVIDER_VERSION = "google-routes-v1"` and `ROUTING_MODE = "TRAFFIC_UNAWARE"` as module
  constants — confirmed by grep, these two names appear **only** inside
  `dispatch_api/production_travel/`. Neither crosses into `ScheduleMetadata`, `ProposalRow`, any
  fingerprint preimage, or any DTO.
- **Does route-data content identity exist?** No. `TravelEstimateCache` is in-process,
  in-memory, per-provider-instance, TTL-scoped (24h positive / 5min negative) — never persisted
  across a process restart, never hashed, never given any identity a later reader could check.
- **Could identical `SchedulingRequest` content later produce a different proposal?** Yes — a
  re-solve with a warm-vs-cold cache, an expired TTL, a Google-Routes-side data update, or simply
  calling `/generate` again minutes later can each legitimately return different
  `duration_seconds` values for the same coordinate pair, changing which trips are feasible and
  what the resulting timestamps are — i.e. a **different** `proposal_fingerprint` for the **same**
  `input_fingerprint`.

**What this means for approval, precisely:**

`proposal_fingerprint` truthfully, immutably identifies one exact, already-computed schedule — the
assignment timestamps it hashes are frozen facts about a specific past computation, unaffected by
anything Google Routes returns tomorrow. Binding an approval to `(proposal_id,
proposal_fingerprint)` is a completely sound, non-fabricated claim: **"a human explicitly approved
this exact, already-decided schedule."** It does **not** prove that schedule remains reproducible,
and does **not** prove its routing assumptions still hold at some later moment — no routing
snapshot exists to answer that either way. These are the (A) vs. (B) claims distinguished at the
top of this document; this stage only ever makes claim (A).

### Recommendation: **Option A**, stated honestly, not silently — approved

All data needed for claim (A) is already durably bound. Approval can proceed directly on this
basis. This is explicitly not Option C (nothing here is untrue) and explicitly not Option B this
stage (no real caller needs a routing snapshot yet; building one now would be premature
infrastructure). The lightweight B-lite variant floated in the original draft (recording
`PROVIDER_VERSION`/`ROUTING_MODE` as two new nullable metadata fields now) is **not** adopted —
deferred, per the approval decision above, until a real future caller needs it.

### Routing gap — future unchecked requirement (recorded, not solved here)

```text
[ ] Before any approved proposal can drive consequential operational execution/write-back, define
    and enforce the required external-data/routing freshness or persisted snapshot binding, so
    that exact human approval of a proposal (this stage) is never misrepresented as proof that
    underlying routing conditions remain current. A future execution/export/write-back capability
    must require BOTH (1) require_exact_proposal_approval() passing, AND (2) whatever
    freshness/snapshot gate that future stage defines -- never (1) alone.
```

This item is added to `docs/BUILD_PLAN.md`'s MVP pilot gate at implementation time, alongside the
already-existing, stronger, still-unchecked live-provider-verification item that stage already
owns. **Not marked complete by this stage under any circumstance.**

## 3. Approval record

New domain type, `dispatch_api/services/approval_types.py` (mirrors `comparison_types.py`'s "shape
only" convention — no orchestration logic lives here):

```python
ApprovalId = NewType("ApprovalId", uuid.UUID)

@dataclass(frozen=True)
class ApprovalFact:
    """One immutable historical fact: a human explicitly approved one exact, already-computed
    proposal (claim (A) only -- see the module docstring in approval.py for what this does and
    does not prove)."""
    approval_id: ApprovalId
    proposal_id: uuid.UUID
    proposal_version: int
    proposal_fingerprint: str
    input_fingerprint: str
    approved_at: datetime
    correlation_id: CorrelationId
    actor_id: str | None  # always None until access-control exists -- never fabricated
    note: str | None


class ApprovalMismatchCode(Enum):
    NO_APPROVAL_EXISTS = "no_approval_exists"
    PROPOSAL_FINGERPRINT_MISMATCH = "proposal_fingerprint_mismatch"
    INPUT_FINGERPRINT_MISMATCH = "input_fingerprint_mismatch"


@dataclass(frozen=True)
class ProposalApprovalCheck:
    valid: bool
    approval: ApprovalFact | None
    reasons: tuple[ApprovalMismatchCode, ...]
```

Persisted as `ApprovalRow` (section 12). No `users`/`roles` table. No approval-status enum, no
`superseded_by`, no revoke fields, no execution/quorum fields.

## 4. Human approval semantics without authentication

*(Historical note: the later `access-control` stage — `docs/specs/access-control.md` — extended
`approve_proposal()` with an additive `actor_id` and records the authenticated credential's actor
on `approvals.actor_id`; approval identity and fingerprint binding are unchanged. This section
stands as the approval-workflow stage's own decision.)*

An explicit, intentional operator action in the frontend (a two-step confirm — section 13, not a
single incidental click) is recorded as the human-approval fact. `actor_id` stays `NULL` — never
an `actor_label`, fake username, email, or browser-derived identity fabricated merely to make
approval appear attributable.

V1 proves an explicit human action occurred through the operator UI/API. It does **not** prove
cryptographically/authentically *which* individual person performed it. Nothing in the approved
architecture conditions "a human approved this" on "we know which human" — `docs/PRODUCT.md`'s
human-approval principle and `proposal-bound-human-approval` require explicit, recorded approval,
not authenticated approval. Authentication/actor attribution remains a future requirement before
real multi-user operational use (flagged in the pilot gate, not a blocker here).

## 5. Approval service — the application-service capability (REVISED, per "Approval service" above)

`dispatch_api/services/approval.py` (mirrors `comparison.py`'s pure, side-effect-free,
independent-of-other-services shape — never imports SQLAlchemy, never takes a DB session, never
calls the optimizer, never calls an LLM):

```python
class ApprovalPreconditionError(ApplicationServiceError):
    """The caller's stated expectations (approve_proposal) or an existing approval
    (require_exact_proposal_approval) did not exactly match the canonical proposal/input
    identity. Never a database or optimizer failure. Accumulates every mismatch found -- not
    just the first."""
    def __init__(self, *, correlation_id: CorrelationId, reasons: tuple[ApprovalMismatchCode, ...]) -> None:
        self.reasons = reasons
        super().__init__(f"approval precondition failed ({len(reasons)} reason(s))", correlation_id=correlation_id)


def approve_proposal(
    *,
    proposal_id: uuid.UUID,
    proposal_version: int,
    canonical_proposal_fingerprint: str,
    canonical_input_fingerprint: str,
    expected_proposal_fingerprint: str,
    expected_input_fingerprint: str,
    correlation_id: CorrelationId,
    note: str | None,
    approved_at: datetime,
) -> ApprovalFact:
    """Pure: no I/O, no scheduling/optimizer call, never recomputes or re-derives the proposal.
    The caller (the HTTP router) has already loaded the canonical proposal identity through the
    repository/application boundary; this function only enforces that the caller's STATED
    expectations exactly match it, then constructs a new, not-yet-persisted ApprovalFact.
    actor_id is not a parameter -- it is always None (section 4); a future access-control stage
    would extend this signature, not overload it. Raises ApprovalPreconditionError, accumulating
    every mismatch, on failure."""


def check_proposal_approval(
    approval: ApprovalFact | None,
    *,
    proposal_id: uuid.UUID,
    expected_proposal_fingerprint: str,
    expected_input_fingerprint: str,
) -> ProposalApprovalCheck:
    """Pure, non-raising -- mirrors validate_schedule()'s established contract. Proves ONLY
    claim (A): that an approval exists and exactly matches the stated proposal/input identity.
    Proves NOTHING about operational/execution readiness or routing-data freshness (claim (B) --
    see the top of docs/specs/approval-workflow.md). A future execution/write-back caller MUST
    additionally check its own freshness/snapshot gate; this function's result alone must never
    be treated as sufficient authorization for a consequential action."""


def require_exact_proposal_approval(
    approval: ApprovalFact | None,
    *,
    proposal_id: uuid.UUID,
    expected_proposal_fingerprint: str,
    expected_input_fingerprint: str,
    correlation_id: CorrelationId,
) -> ApprovalFact:
    """Fail-loud wrapper -- mirrors validate_schedule_or_raise(). Raises
    ApprovalPreconditionError if check_proposal_approval(...) is invalid; otherwise returns the
    ApprovalFact. Same claim-(A)-only scope as check_proposal_approval -- restated in this
    function's own docstring, not just the module's, so a future caller reading only this
    function's signature cannot miss it."""
```

**Not wired into anything this stage.** No execution/export/connector capability exists yet to
call `check_proposal_approval`/`require_exact_proposal_approval` from (mirrors
`validator-operational-wiring-deferred` exactly). `approve_proposal` **is** called this stage — by
the new `POST /v1/schedules/{proposal_id}/approve` router (section 8), which is the actual
approval-creation flow.

## 6. Invalidation semantics

**No revocation/invalidation logic is needed — the design is correct by construction:**

- `ApprovalRow.proposal_id` is `UNIQUE` and FK's to the exact immutable `proposals.proposal_id`
  being approved. Approval is 1:1 with one specific proposal row, never with "the current
  proposal" in any looser sense.
- A new `/generate` or `/simulate` call — even with byte-identical `SchedulingRequest` content —
  mints a fresh `proposal_id` (section 1). It is a different row from day one; there is nothing to
  invalidate.
- A manual override's resulting proposal has its own, distinct `proposal_id` (never equal to its
  baseline's) — confirmed by `manual-overrides-derived-request-not-result`. It does not inherit
  the baseline's approval by construction.
- A CSV re-import followed by a new `/generate`/`/simulate` call produces a new proposal the same
  way.
- `ApprovalRow` is never updated or deleted once written. Approval A remains a true historical
  fact ("Proposal A was approved") that applies **only** to Proposal A and its bound input
  identity. No approval row is ever copied, and no older approval is automatically marked invalid
  merely because something newer exists — it simply never applied to the newer thing. Whether an
  approval is applicable to a specific future operational action is determined by that future
  action's own exact-match check against `proposal_id`/`proposal_fingerprint`/`input_fingerprint`,
  never by comparing timestamps or "latest wins."

## 7. Approvable proposal types

**Both `kind="generated"` and `kind="simulated"` proposals may be approved.** Restricting approval
to `kind="generated"` only would make a manual override's resulting proposal — always
`kind="simulated"` by design — permanently unapprovable, defeating a primary reason an operator
makes an override. Both kinds are immutable persisted proposals produced through the same
validated deterministic scheduling pipeline; approval does not distinguish between them.

**Approval never changes or replaces the `kind` badge.** The frontend renders "Approved" as an
*additional*, independent status alongside the existing, unmodified `ProposalBadge` — a simulated
proposal that has been approved still shows **both** "Simulation — not executed" and "Approved."
No `PROPOSAL_NOT_APPROVABLE` error exists (Q8) — no concrete approvability invariant beyond
row-existence and non-duplication exists to justify one.

## 8. Approval API

**`POST /v1/schedules/{proposal_id}/approve`**, `operation_id="approveScheduleV1"`.

```python
class ApproveProposalRequestDTO(BaseModel):
    model_config = {"extra": "forbid"}
    expected_proposal_fingerprint: str
    expected_input_fingerprint: str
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

`Idempotency-Key` is declared **optional** at the FastAPI parameter level and explicitly checked
for absence in the handler body, raising `422 IDEMPOTENCY_KEY_REQUIRED` (Q4/Q8) rather than
relying on FastAPI's automatic required-header rejection.

Router flow: `get_proposal` (404 if missing) → require `Idempotency-Key` present → compute the
idempotency fingerprint over `(proposal_id, expected_proposal_fingerprint,
expected_input_fingerprint, note)` → `claim_idempotency_key` (replay short-circuits everything
below) → `get_approval_by_proposal_id`; if one already exists, `409 PROPOSAL_ALREADY_APPROVED`
with the existing approval's identity in `details` (idempotency key is **not** settled for this
outcome — matches manual-overrides' precedent that only a genuinely successful creation settles)
→ `approve_proposal(...)` (section 5) using the loaded `ProposalRow`'s own canonical
`proposal_fingerprint`/`input_fingerprint`/`proposal_version` as the "canonical" arguments and the
request body's fields as the "expected" arguments; `ApprovalPreconditionError` maps to
`409 PROPOSAL_FINGERPRINT_MISMATCH` (if that reason is present, takes priority in the top-level
code) or `409 INPUT_FINGERPRINT_MISMATCH` (if only that reason is present), with `details.reasons`
listing every mismatch found → on success, `insert_approval` + `insert_audit_event` +
`settle_idempotency_key` atomically (section "Audit / transaction semantics") → `201`
`ApprovalResponseDTO`.

No direct optimizer call anywhere in this router (enforced by the existing, generic
controller-boundary tripwire, which already scans all of `dispatch_api/api/`).

## 9. Duplicate approval semantics

**Smallest V1 rule: a proposal may be approved at most once.** `approvals.proposal_id UNIQUE NOT
NULL` — the database constraint is the sole authority, never an in-memory check. A second,
distinct approval attempt returns `409 PROPOSAL_ALREADY_APPROVED` with the existing approval's
identity in `details` — never a silent second success, never a duplicate row.

## 10. Revoke/reject

**Not built this stage.** No execution/export/connector capability exists yet for a stale approval
to operationally endanger. Revisit only when a real future execution stage's design shows revoke
is actually required — design it in that stage, not speculatively here.

## 11. Audit / transaction semantics

**No new column on `audit_events`** (Q3, resolved above — no ambiguity found against BUILD_PLAN's
actual wording). New `event_type` values: `"proposal_approved"` on success,
`"proposal_approval_failed"` for a rejected attempt that reached real precondition-checking
(mirrors the manual-overrides precedent precisely: early trust-boundary rejections — `404`, a
missing `Idempotency-Key`, an idempotency conflict — are not separately audited, matching how
`baseline_proposal_not_found`/`baseline_proposal_mismatch` were not audited either; a genuine
business-rule rejection — `PROPOSAL_ALREADY_APPROVED` — is, via the existing best-effort
failure-audit helper pattern). `audit_events.proposal_id` is set to the approved `proposal_id`;
`audit_events.correlation_id` is the same correlation id recorded on `ApprovalRow`, the join key
back to the fuller record.

**Transaction atomicity**: a successful approval atomically persists the `approvals` row, the
success `audit_events` row, and the idempotency settlement in one transaction — mirrors the
manual-overrides endpoint's own atomic block exactly. Any exception in that block rolls back and
returns `500 APPROVAL_PERSISTENCE_FAILED`, leaving the idempotency claim unsettled for a clean
retry, and leaving no orphan `approvals` row or falsely-settled idempotency record. No execution
records of any kind are created — none exist to create.

## 12. Persistence

One new table, additive, no migration touches an existing table:

```python
class ApprovalRow(Base):
    __tablename__ = "approvals"

    approval_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    proposal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("proposals.proposal_id"), nullable=False, unique=True
    )
    proposal_version: Mapped[int] = mapped_column(Integer, nullable=False)
    proposal_fingerprint: Mapped[str] = mapped_column(Text, nullable=False)
    input_fingerprint: Mapped[str] = mapped_column(Text, nullable=False)
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    correlation_id: Mapped[str] = mapped_column(Text, nullable=False)
    actor_id: Mapped[str | None] = mapped_column(Text, nullable=True)  # always NULL, no auth yet
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
```

No `routing_snapshot_id`, no `execution_id`, no user/role table, no approval-status machine, no
`superseded_by`, no revoke/quorum fields.

- FK: `approvals.proposal_id -> proposals.proposal_id`, real, Postgres-enforced.
- Uniqueness: `proposal_id UNIQUE` is the entire duplicate-approval rule (section 9).
- Immutability: `ApprovalRow` is never updated or deleted after insert.
- Migration: one new Alembic revision (`0003`), `down_revision` pointing at manual-overrides'
  `0002` head.
- Transaction semantics: section 11.

## 13. Frontend

Minimal addition to the existing `apps/web` **operator product** (not the marketing site — this
terminal does not touch marketing/branding work):

- An "Approve this proposal" action next to the inspected proposal, for both generated and
  simulated proposals (section 7).
- **Intentional two-step confirmation**: clicking "Approve" opens a confirmation panel showing, at
  minimum: proposal identity (`proposal_id`), generated/simulation kind, an abbreviated
  `proposal_fingerprint`, an abbreviated `input_fingerprint`, a statement that approval applies
  only to this exact proposal, and a statement that future changes require new approval. A second,
  explicit "Confirm approval" click submits the request.
- On success: an "Approved" badge renders **alongside**, never replacing, the existing
  `ProposalBadge`. For a simulated proposal, "Simulation — not executed" remains visible after
  approval.
- No "Executed" / "Dispatched" / "Live" / "Sent" language anywhere.
- No approval history/administration UI, no revoke button.
- No automatic approval is ever triggered by simulation, manual override, comparison, or
  generation — approval only ever results from the explicit two-step `/approve` action.

## 14. API surface — confirmed minimal

Only `POST /v1/schedules/{proposal_id}/approve` is added. **No `GET` approval/history endpoint** —
the existing, session-local frontend workspace already holds everything needed to render "Approved"
state from its own in-memory proposal list plus the `/approve` response; nothing has proven that
insufficient. No revoke, no list, no bulk-approve, no approval-history API.

## 15. Testing plan (once approved)

New backend test modules: `apps/api/tests/test_approval.py` (pure `approve_proposal`/
`check_proposal_approval`/`require_exact_proposal_approval` unit tests, no HTTP/DB),
`apps/api/tests/api/test_approval_router.py` (HTTP integration, mirrors
`test_overrides_router.py`'s fixture style), a narrowly-scoped
`apps/api/tests/api/live_db/test_approval_postgres.py` reusing the existing shared
`postgres_url`/`migrated_postgres_session_factory` fixtures. New frontend tests alongside the
existing `apps/web` suite. All synthetic data only.

1. Approving an exact, valid proposal succeeds and returns the correct `ApprovalResponseDTO`.
2. Stale `expected_proposal_fingerprint` → `409 PROPOSAL_FINGERPRINT_MISMATCH`, no row written.
3. Stale `expected_input_fingerprint` (proposal fingerprint correct, input fingerprint wrong) →
   `409 INPUT_FINGERPRINT_MISMATCH`.
4. Both mismatched simultaneously → `409 PROPOSAL_FINGERPRINT_MISMATCH` (priority), `details`
   lists both reasons.
5. Unknown `proposal_id` → `404 PROPOSAL_NOT_FOUND`.
6. `ApprovalRow` is immutable and persisted correctly (`proposal_id`, `proposal_version`,
   `proposal_fingerprint`, `input_fingerprint`, `correlation_id`, `actor_id is None`).
7. The approved `proposals`/`scheduling_requests` rows are byte-identical before and after
   approval.
8. A second `/generate`/`/simulate` call, even with identical input, produces a new `proposal_id`
   with no approval — `check_proposal_approval` for it returns `NO_APPROVAL_EXISTS`.
9. A manual override's resulting simulation proposal does not inherit the baseline's approval.
10. A CSV re-import followed by a new `/generate`/`/simulate` call does not inherit any prior
    approval.
11. `approve_proposal`/`check_proposal_approval`/`require_exact_proposal_approval`: valid case,
    `NO_APPROVAL_EXISTS` case, `PROPOSAL_FINGERPRINT_MISMATCH` case, `INPUT_FINGERPRINT_MISMATCH`
    case — explicit assertions on the typed result/exception, not just "some error exists."
12. `Idempotency-Key` replay: same key + same request replays the identical stored response, no
    second `approvals` row, no second success audit row.
13. Same key + materially different request → `409 IDEMPOTENCY_KEY_CONFLICT`.
14. Missing `Idempotency-Key` header → `422 IDEMPOTENCY_KEY_REQUIRED` (not the generic schema
    code).
15. Re-approving an already-approved proposal (different key, or same key/different body) →
    `409 PROPOSAL_ALREADY_APPROVED`, existing approval's identity in `details`; no second row.
16. Forced persistence failure rolls back with no orphan `approvals` row and no orphan settled
    idempotency state → `500 APPROVAL_PERSISTENCE_FAILED`.
17. `audit_events` gets exactly one `proposal_approved` row on success with `proposal_id`/
    `correlation_id` correctly set; `PROPOSAL_ALREADY_APPROVED` gets a best-effort
    `proposal_approval_failed` row; `404`/missing-key/conflict cases do not (matches the
    manual-overrides precedent for early trust-boundary rejections).
18. Migration `0002 -> 0003 -> 0002 -> 0003` on SQLite (extends the existing pattern to six
    tables).
19. Real PostgreSQL `live_db` coverage: migration upgrade/downgrade/upgrade; `approvals.proposal_id`'s
    FK is actually enforced (dangling reference → `IntegrityError`); the `UNIQUE` constraint on
    `proposal_id` is actually enforced at the database level; a successful atomic approval
    transaction; same-key/same-command replay; same-key/different-command conflict; a duplicate
    approval conflict against real persisted PostgreSQL data; a forced mid-persistence failure
    rolling back with no orphan row or falsely-settled idempotency state; an exact-approval check
    working correctly against real persisted PostgreSQL data.
20. Frontend: confirmation panel shows the exact `proposal_id`/`proposal_fingerprint`/
    `input_fingerprint`/kind; "Approved" badge renders alongside (not replacing) the existing
    `ProposalBadge`; a simulated-and-approved proposal shows both badges simultaneously.
21. No automatic approval is ever triggered by `compare_proposals`/`/compare`,
    `generate_schedule`, `simulate_schedule`, or the manual-override flow.
22. Static/code-review check: no new `ConstraintType`/hard-constraint value, no new optimizer
    objective, and no modification to `optimizer.py`/`constraints.py`/`travel.py`/
    `production_travel/*` anywhere in the diff (Option A — no routing-snapshot capability is
    added).
23. Routing-snapshot-related behavior: none exists to test this stage — a static/code-review check
    instead confirms no such table, column, or capability was added, matching item 22.

## 16. What would over-engineer this stage (explicitly not built)

Execution/write-back of any kind; vendor synchronization; exports; authentication/roles/scoped
authorization; multi-approver/quorum workflow; digital signatures; agent/LLM approval of any kind;
automatic approval derived from comparison, simulation, manual override, or generation; a
`superseded_by`/approval-status state machine; notifications; live GPS; new optimizer objectives or
hard constraints; a routing/data-snapshot table (Option B, deferred — section 2); revoke/unapprove
(section 10); approval history/retrieval UI or API beyond the single inspected-proposal view; a
`GET`/`PATCH`/`DELETE` surface for `approvals`.

## 17. File-by-file implementation plan

```text
apps/api/
  src/dispatch_api/services/approval_types.py                       (new — section 3)
  src/dispatch_api/services/approval.py                             (new — section 5)
  src/dispatch_api/api/dto/approval.py                                (new — section 8)
  src/dispatch_api/api/persistence/models.py                          (add ApprovalRow, section 12)
  src/dispatch_api/api/persistence/repository.py                       (add insert_approval(),
                                                                         get_approval_by_proposal_id())
  src/dispatch_api/api/routers/approval.py                             (new — section 8)
  src/dispatch_api/api/errors.py                                       (add proposal_fingerprint_mismatch(),
                                                                         input_fingerprint_mismatch(),
                                                                         proposal_already_approved(),
                                                                         idempotency_key_required(),
                                                                         approval_persistence_failed())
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

## 18. Allowed paths

- New: `apps/api/src/dispatch_api/services/approval_types.py`,
  `apps/api/src/dispatch_api/services/approval.py`,
  `apps/api/src/dispatch_api/api/dto/approval.py`,
  `apps/api/src/dispatch_api/api/routers/approval.py`,
  `apps/api/migrations/versions/0003_add_approvals.py`,
  `apps/api/tests/test_approval.py`, `apps/api/tests/api/test_approval_router.py`,
  `apps/api/tests/api/live_db/test_approval_postgres.py`.
- Edited (additive only): `apps/api/src/dispatch_api/services/errors.py` (new
  `ApprovalPreconditionError` re-export if needed), `apps/api/src/dispatch_api/api/persistence/models.py`
  (new `ApprovalRow` class only), `apps/api/src/dispatch_api/api/persistence/repository.py` (two
  new functions), `apps/api/src/dispatch_api/api/errors.py` (five new error helpers),
  `apps/api/src/dispatch_api/api/app.py` (one `include_router` line),
  `apps/api/tests/api/test_migrations.py` (extend table-count assertions to six).
- New under `apps/web/`: `src/lib/api/approval.ts`, `src/components/workspace/ApprovalPanel.tsx`,
  `tests/components/ApprovalPanel.test.tsx`.
- Edited under `apps/web/`: `src/components/workspace/Workspace.tsx`,
  `src/components/workspace/ProposalBadge.tsx` (additive), `src/lib/state/WorkspaceContext.tsx`,
  `src/lib/state/useWorkspace.ts`, `src/types/workspace.ts`, `src/lib/api/types.ts` (regenerated),
  `tests/components/Workspace.test.tsx` (additive, one new integration test).
- This file: `docs/specs/approval-workflow.md`.
- **No changes** to `dispatch_api/models.py`, `validation.py`, `optimizer.py`, `constraints.py`,
  `independent_validator.py`, `explanations.py`, `travel.py`, `production_travel/*`,
  `services/scheduling.py`, `services/comparison.py`, `services/comparison_types.py`,
  `overrides.py`, `connectors/csv/*`, any existing route/DTO beyond the additive changes named
  above, `audit_events`' schema, or `sample_data/*`. No routing/data-snapshot table. No
  execution/export/connector code of any kind.

## 19. Verification commands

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
configured), run `uv run pytest -m live_db`, tear down. Required before this stage closes.
