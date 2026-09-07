# Dispatch Systems agent context

This file is a compact index for coding agents. It does not replace or restate the governing
documents. Read the source documents below before planning or changing files, and follow the
highest-precedence source when they conflict.

## Authority and required reading

1. `CLAUDE.md` — highest authority; engineering principles and non-negotiable rules.
2. `docs/PRODUCT.md` — MVP and customer scope.
3. `docs/ARCHITECTURE.md` — implemented architecture and recorded decisions.
4. The approved task spec under `docs/specs/` — exact task scope.
5. `docs/DEVELOPMENT_WORKFLOW.md` — required reviews, checks, approval gate, and stop conditions.
6. `docs/BUILD_PLAN.md` — stage ordering and explicit not-yet scope.
7. `docs/PROJECT_DECISIONS.md` — settled decisions that remain binding until a human changes them.

Do not infer authority from this index. When a cited document is relevant, read the document
itself. If sources conflict, stop and ask a human.

## Mandatory human stops

Do not implement or continue through a change to architecture, product scope, an approved spec,
a public API or domain contract, a dependency, safety/autonomy behavior, build-stage order,
HC1-HC13 semantics, solver objectives, feasibility semantics, scheduler strategy, application
capability/tool contracts, connector boundaries, approval semantics, or external-agent access.
Present the specific decision and wait for explicit approval. Every feature also retains the
approval gate in `docs/DEVELOPMENT_WORKFLOW.md`.

Never perform consequential transportation operations. Scheduling and hard constraints remain
deterministic, typed, explainable, and independent from LLM functionality. Simulation is
side-effect-free. Consequential actions require explicit human approval tied to the exact
proposal. Existing-system connectors, UI/API handlers, and future MCP-compatible tools are
adapters over shared typed application services; none may contain or bypass scheduling rules.

## Current scope

Phase 3D, optimization-quality, explanations, sample-datasets, independent-validator,
travel-provider, and application-services are all complete and closed. SO1 (maximum scheduled
trips) and SO2 (appointment-lateness minimization after fixing the SO1 optimum) are the accepted
objective set for the current MVP; no SO3 is approved. Representative deterministic benchmarks and
both invariant-failure test paths are in place; `MAX_SOLVE_SECONDS` remains 30.0.
`dispatch_api.explanations.explain_result` produces typed, deterministic
`ScheduledFactCode`/`UnscheduledReasonCode` facts strictly downstream of `schedule()` -- no
rendering, API, persistence, or agent layer exists yet. Five clearly labelled, explicitly SYNTHETIC
representative datasets exist under `sample-data/`/`apps/api/sample_data/` with internally reviewed
and measured expected results -- not operator-reviewed; no external transportation operator or
dispatcher has evaluated them, and that comparison remains a future pilot-readiness requirement.
`dispatch_api.independent_validator.validate_schedule`/`validate_schedule_or_raise` independently
verify HC1-HC13 compliance and result-integrity invariants against a produced `SchedulingResult` --
never imports `optimizer.py` or OR-Tools.
`dispatch_api.production_travel.GoogleRoutesTravelTimeProvider` implements the existing,
unmodified `TravelTimeProvider` against Google Routes API with additive batching -- fully covered
by mocked-transport and optimizer-regression tests, but **not yet live-verified** against the real
API (no key was configured; live verification is a new, unchecked MVP-pilot-gate requirement).
`dispatch_api.services.generate_schedule`/`simulate_schedule` are now the required product-facing
orchestration boundary -- input validation -> `optimizer.schedule()` ->
`independent_validator.validate_schedule_or_raise()` (independent validation is wired in at this
boundary; no successful result exists after a validation failure) -> `explanations.explain_result()`
-> a typed result. Future product-facing callers (HTTP/API, CLI, vendor connectors, agent/tool
adapters) must use this layer, never call `optimizer.schedule()` directly.
`dispatch_api.services.compare_proposals(baseline, candidate) -> ProposalComparison` is now complete
-- pure, deterministic, side-effect-free deterministic proposal comparison, independent of
`simulate_schedule`/`generate_schedule`. It returns factual metric deltas and typed assignment/
exception change facts even for proposals built from different underlying request content; SO1/SO2
objective preference is withheld as `NOT_COMPARABLE` unless `input_fingerprint`, `objective_set`,
`operating_day`, and fingerprint-schema semantics all match. No SO3, no LLM/natural-language
summary, no combined `simulate_and_compare` service.
`dispatch_api.api` (`POST /v1/schedules/generate`/`simulate`/`compare`, `GET /healthz`) is now
complete -- thin, transport-only controllers over `dispatch_api.services`, enforced by a static
tripwire test that no controller imports `dispatch_api.optimizer` or calls
`independent_validator.validate_schedule*`/`explanations.explain_result` directly. Minimum
persistence (`scheduling_requests`, `proposals`, `idempotency_records`, `audit_events` --
PostgreSQL/SQLAlchemy 2.x/Alembic) backs it, with database-constraint-authoritative idempotency and
strict success-path transaction atomicity; no authenticated caller identity exists yet. The
`database` stage is also complete -- a dedicated stage-gap analysis found and fixed a recursive-retry
bug in expired-`Idempotency-Key` reclaim (now a non-recursive, database-authoritative conditional
`UPDATE`), and added permanent Alembic migration and `scheduling_requests`-dedup regression coverage.
No approval, execution, or actor-identity persistence exists; those remain owned by later stages.
The `csv-import` stage is also complete: `dispatch_api.connectors.csv.import_csv_bundle` is the
first inbound connector, a pure adapter (never calling `dispatch_api.optimizer` or
`dispatch_api.services`) mapping a fixed-schema CSV bundle (`metadata.csv`/`trips.csv`/
`vehicles.csv`/`drivers.csv`/`pairings.csv`, optional `vehicle_type_compatibility.csv`) into the
existing, unmodified `SchedulingRequest` via a two-pass structural-then-canonical design (the
canonical pass calls the existing `validate_scheduling_request()` unchanged, never duplicating
IV1-IV9). All-or-nothing: no `SchedulingRequest` is returned when any row or canonical error
exists. CSV source IDs are used directly as canonical `TripId`/`VehicleId`/`DriverId`, scoped to
the imported bundle only. Every result carries typed `ImportProvenance`/`RowProvenance` -- source
filenames, row numbers, source entity IDs, content hashes, import identity/timestamp -- but that
provenance is **not** durably persisted anywhere yet. See `docs/PROJECT_DECISIONS.md`'s "CSV import
connector" section for the complete settled design. The `frontend` stage is also complete:
`apps/web` (Next.js/App Router, client-rendered) is a single-page (`/`) operator workspace over the
existing, unmodified `dispatch_api.api` -- import CSV, review validity, generate or simulate,
inspect the schedule and unscheduled-trip explanations, re-import a modified bundle, simulate
again, and compare. No route-per-step navigation, no proposal history/retrieval UI; workspace state
is fully ephemeral React state with no browser storage of scheduling data. The one backend addition
is `POST /v1/imports/csv` (`operation_id="importCsvV1"`), a thin adapter over `import_csv_bundle`
that reproduces no CSV validation itself -- connector-decided outcomes always return `200`.
`PayloadSizeLimitMiddleware` is now path-aware: existing `/v1/schedules/*` routes keep their
unchanged 5MB limit; `/v1/imports/csv` alone gets a new ~32 MiB limit. A measured, narrow scale
mismatch is recorded, not silently resolved: the connector's own theoretical maximum (5,000
trips/vehicles/drivers simultaneously) can produce a `SchedulingRequest` JSON body marginally over
the unwidened 5MB `/generate`/`/simulate` limit; every realistic tested scale has no mismatch, and
neither existing limit was widened. See `docs/PROJECT_DECISIONS.md`'s "Operator frontend" section
for the complete settled design. The `manual-overrides` stage is also complete:
`dispatch_api.overrides.apply_manual_overrides` is a pure, no-I/O function applying one of nine
approved typed override changes (trip pickup window, dropoff window, appointment time, required
vehicle type, passenger count, wheelchair passenger count, trip exclusion, vehicle availability
window, driver shift) to a baseline's reconstructed `SchedulingRequest`, producing a derived request
-- never mutating the baseline or any `SchedulingResult`. `POST /v1/schedules/{proposal_id}/
overrides/simulate` reconstructs the trusted baseline from persisted canonical JSON, applies the
override, and re-simulates via the existing, unmodified `simulate_schedule()` (never
`generate_schedule()`); a successful override atomically persists the new simulation proposal, a
`manual_overrides` trace row, and an audit event -- a rejected attempt gets only a best-effort audit
row, never a `manual_overrides` row. `Idempotency-Key` is required on this endpoint. Comparison
against the baseline stays a separate, already-existing `/compare` call the frontend makes itself.
Forced assignment, locked pairings, exact-pickup-time locks, and new-trip creation remain explicitly
unsupported. See `docs/PROJECT_DECISIONS.md`'s "Manual overrides" section for the complete settled
design. The `approval-workflow` stage is also complete: a new `approvals` table
(`proposal_id UNIQUE`, `proposal_version`, `proposal_fingerprint`, `input_fingerprint`,
`approved_at`, `correlation_id`, `actor_id` always `NULL`, `note`) backs `POST
/v1/schedules/{proposal_id}/approve`. Service functions `approve_proposal()`/
`check_proposal_approval()`/`require_exact_proposal_approval()` require BOTH `proposal_fingerprint`
and `input_fingerprint` to match before approving -- this proves only that a human approved this
exact persisted proposal, never that it is safe to execute; routing/external-data freshness
(`TravelEstimate`/provider identity) is still never persisted anywhere. Both generated and
simulated proposals are approvable; one approval per proposal (`UNIQUE(proposal_id)`); no
revoke/history endpoint. `Idempotency-Key` is required. See `docs/PROJECT_DECISIONS.md`'s "Approval
workflow" section for the complete settled design. The `exports` stage is also complete: a new
`exports` table (`export_id`, `proposal_id`/`approval_id` FKs, `export_type`,
`export_schema_version`, `generated_at`, `correlation_id`, `content_sha256`, `outcome`) backs
`POST /v1/schedules/{proposal_id}/exports`, which requires both `expected_proposal_fingerprint`
and `expected_input_fingerprint` to match the canonical persisted proposal and calls
`require_exact_proposal_approval()` before building anything -- an unapproved proposal cannot
export. The result is one deterministic ZIP (`schedule.csv`/`exceptions.csv`/`manifest.json`,
fixed order); the manifest carries `routing_snapshot_bound: false`/`operational_readiness: false`
plus a factual caveat -- this proves only that an exact, human-approved proposal was exported,
never execution/dispatch/write-back/routing readiness. `Idempotency-Key` is required; a replay
regenerates byte-identical bytes from the persisted row's own `generated_at`. A contract-only
`ApprovedScheduleWritebackPort` Protocol (`dispatch_api/connectors/outbound.py`) satisfies the
"define, but do not yet connect" outbound port requirement -- zero implementations, zero callers.
See `docs/PROJECT_DECISIONS.md`'s "Exports" section for the complete settled design. The
`proposal-history` stage is also complete: one immutable `routing_snapshots` row per persisted
proposal (canonical consumed legs, provider identity via the additive
`DescribedTravelTimeProvider.describe()`, `routing_snapshot_fingerprint`), written atomically with
the proposal; historical replay as a service + developer CLI only (never a live provider; legacy
rows are `ROUTING_SNAPSHOT_UNAVAILABLE`); read-only `GET /v1/schedules/{proposal_id}` and bounded
`GET /v1/schedules`. `input_fingerprint`/`proposal_fingerprint`/approval binding unchanged; no
access control. Its frontend follow-up adds a Previous proposals panel, Reopen from the
persisted `GET` record, and `?proposal=<id>` URL addressing (refresh/direct link re-fetch by id,
zero generation calls, no browser storage of operational data). See `docs/PROJECT_DECISIONS.md`'s "Proposal history" section.
The `access-control` stage is also complete: organizations and hashed bearer API credentials
(migration `0006`; legacy history under `legacy-development`), one FastAPI dependency
(`dispatch_api.api.auth.get_caller_context`) turning `Authorization: Bearer` into a typed
`CallerContext`, organization-scoped repository reads/writes with actor attribution, org-scoped
idempotency, static tripwires, and a server-side Next.js proxy carrying a server-only credential.
Routers must take `caller: CallerContext = Depends(get_caller_context)` and pass
`caller.organization_id`/`caller.actor_id` into the repository; never read an organization or
actor from a request. No roles, permissions, SSO, or login UI exist. See
`docs/PROJECT_DECISIONS.md`'s "Access control" section.
`docs/BUILD_PLAN.md`'s active build-plan stage is now `pilot`. Do not begin that stage or any
later one without its own approved spec.

Relevant scheduling code is under `apps/api/src/dispatch_api/` (`models.py`, `validation.py`,
`travel.py`, `constraints.py`, `optimizer.py`, and `explanations.py`) with tests under
`apps/api/tests/`. Extend those foundations; do not duplicate them. Do not introduce API/MCP/agent
abstractions before their approved build-plan stage. `docs/BUILD_PLAN.md` places typed services and
simulation later, and external-agent access after the MVP pilot.

## Required verification

Run from the repository root:

```bash
cd apps/api && uv run ruff format --check .
cd apps/api && uv run ruff check .
cd apps/api && uv run mypy
cd apps/api && uv run pytest
```

Keep commits focused. Do not commit secrets or generated CodeRouter state.
