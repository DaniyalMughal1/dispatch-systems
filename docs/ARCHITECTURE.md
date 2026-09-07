# Dispatch Systems — Architecture

## Status

The backend foundation, typed domain models, IV1-IV9 input validation, HC1-HC13,
`evaluate_pairing_sequence`, the Phase 3D deterministic CP-SAT optimizer, and the deterministic
explanations layer exist. Phase 3D and its optimization-quality closeout are complete: Slice 1
maximizes scheduled-trip count (SO1), Slice 2 preserves that optimum and minimizes total
appointment lateness (SO2), representative deterministic benchmarks (5/2, 20/4, 60/10
trips/pairings) all reach `OPTIMAL` within documented ceilings, and both `OptimizerInternalError`
invariant-failure paths have runtime test coverage. SO1/SO2 are the accepted objective set for the
current MVP; no SO3 is approved, and `MAX_SOLVE_SECONDS` remains 30.0. Solved sequences are
rechecked by the real constraint evaluator before the result is trusted. The explanations stage is
also complete: `dispatch_api.explanations.explain_result` produces typed
`ScheduledFactCode`/`UnscheduledReasonCode` facts for every assignment and unscheduled trip,
strictly downstream of `schedule()`. The sample-datasets stage is also complete: five clearly
labelled, explicitly SYNTHETIC representative datasets exist under `sample-data/` (repository-level
identity) and `apps/api/sample_data/` (typed builders), with internally reviewed and measured
expected outcomes against the real optimizer -- not operator-reviewed; no external transportation
operator or dispatcher has evaluated them yet (see `docs/PROJECT_DECISIONS.md`'s "Sample datasets"
section). The independent-validator stage is also complete:
`dispatch_api.independent_validator.validate_schedule`/`validate_schedule_or_raise` independently
verify HC1-HC13 compliance and typed result invariants against a produced `SchedulingResult` --
never importing `optimizer.py` or OR-Tools, and never calling `evaluate_pairing_sequence` (the
validator reconstructs routes and orchestration on its own; see
`docs/PROJECT_DECISIONS.md`'s "Independent validator" section). The travel-provider stage is also
complete: `dispatch_api.production_travel.GoogleRoutesTravelTimeProvider` implements the existing,
unmodified `TravelTimeProvider` against Google Routes API's `Compute Route Matrix` endpoint, with
an additive `BatchTravelTimeProvider`/`prefetch()` capability and a narrow, isinstance-gated touch
to `optimizer.py`'s `_precompute_travel_arcs` (see `docs/PROJECT_DECISIONS.md`'s "Travel provider"
section for the measured batching counts and full design). Covered by mocked-transport and
optimizer-regression tests only -- **not yet live-verified** against the real Google Routes API; no
`DISPATCH_GOOGLE_ROUTES_API_KEY` was configured during this stage. The application-services stage
is also complete: `dispatch_api.services.generate_schedule`/`simulate_schedule` orchestrate IV1-IV9
input validation -> `optimizer.schedule()` -> `independent_validator.validate_schedule_or_raise()`
(independent validation is now wired in unconditionally at this boundary -- no successful result
can exist after a validation failure) -> `explanations.explain_result()` -> a typed result, moving
no business logic out of the deterministic core. This is now the required product-facing
orchestration boundary (see `docs/PROJECT_DECISIONS.md`'s "Application services" section). The
simulation stage is also complete: `dispatch_api.services.compare_proposals(baseline, candidate) ->
ProposalComparison` adds pure, deterministic, side-effect-free proposal comparison, independent of
`generate_schedule`/`simulate_schedule`, withholding SO1/SO2 objective preference as
`NOT_COMPARABLE` unless the two proposals are fully comparable (see `docs/PROJECT_DECISIONS.md`'s
"Proposal comparison" section). The api stage is also complete: `dispatch_api.api` exposes `POST
/v1/schedules/generate`/`simulate`/`compare` and `GET /healthz` over the existing
`dispatch_api.services` layer -- controllers are transport-only, call exactly one
`dispatch_api.services` function each, and never orchestrate the optimizer, independent validator,
or explanations layer directly (a static tripwire test enforces this). Minimum persistence
(`scheduling_requests`, `proposals`, `idempotency_records`, `audit_events`; PostgreSQL/SQLAlchemy
2.x/Alembic) backs it, with database-constraint-authoritative idempotency and strict transaction
atomicity on the success path (see `docs/PROJECT_DECISIONS.md`'s "Scheduling API" section). The
database stage is also complete: a dedicated stage-gap analysis found the api stage had already
delivered this stage's independently actionable core persistence, then fixed a recursive-retry bug
in expired-idempotency-key reclaim (now a non-recursive, database-authoritative conditional
`UPDATE`, mirroring the existing settlement pattern) and added permanent Alembic migration and
scheduling-request-dedup regression coverage (see `docs/PROJECT_DECISIONS.md`'s "Database stage
persistence completion" section). The csv-import stage is also complete:
`dispatch_api.connectors.csv.import_csv_bundle` is the first inbound connector -- a pure adapter,
never calling the optimizer or `dispatch_api.services`, mapping a fixed-schema CSV bundle into the
existing, unmodified `SchedulingRequest` via a two-pass structural-then-canonical design that calls
the existing `validate_scheduling_request()` unchanged. CSV source IDs are used directly as
canonical `TripId`/`VehicleId`/`DriverId`, scoped to the imported bundle only; every result carries
typed `ImportProvenance`/`RowProvenance`, not yet durably persisted anywhere (see
`docs/PROJECT_DECISIONS.md`'s "CSV import connector" section). The frontend stage is also complete:
`apps/web` is a single-page operator workspace (Next.js/App Router, client-rendered) over the
existing, unmodified `dispatch_api.api` -- no route-per-step navigation, no proposal
history/retrieval, fully ephemeral workspace state (no browser storage of scheduling data). The
only backend addition is `POST /v1/imports/csv`, a thin adapter over the CSV connector with its own
path-aware request-size limit (existing `/v1/schedules/*` routes unchanged at 5MB); see
`docs/PROJECT_DECISIONS.md`'s "Operator frontend" section. The manual-overrides stage is also
complete: `dispatch_api.overrides.apply_manual_overrides` is a pure, no-I/O function applying one of
nine approved typed override changes to a baseline's reconstructed `SchedulingRequest` -- never
mutating the baseline or any `SchedulingResult` -- reached via `POST /v1/schedules/{proposal_id}/
overrides/simulate`, which re-simulates via the existing, unmodified `simulate_schedule()` and
atomically persists the new simulation proposal, a `manual_overrides` trace row, and an audit event
on success only; `Idempotency-Key` is required on this endpoint; comparison against the baseline
stays the existing, separate `/compare` call. Forced assignment, locked pairings, exact-pickup-time
locks, and new-trip creation remain explicitly unsupported. See `docs/PROJECT_DECISIONS.md`'s
"Manual overrides" section. The approval-workflow stage is also complete: a new `approvals` table
(`proposal_id UNIQUE`, `proposal_fingerprint`, `input_fingerprint`, `approved_at`, `correlation_id`,
`actor_id` always `NULL`, `note`) backs `POST /v1/schedules/{proposal_id}/approve`. The service
functions `approve_proposal()`/`check_proposal_approval()`/`require_exact_proposal_approval()`
require both `proposal_fingerprint` and `input_fingerprint` to match before approving -- this proves
only that a human explicitly approved this exact persisted proposal, never that it is safe to
execute; a routing/external-data snapshot still does not exist anywhere (`TravelEstimate`/provider
identity are never persisted). Both generated and simulated proposals are approvable; one approval
per proposal (`UNIQUE(proposal_id)`); no revoke/history endpoint exists. `Idempotency-Key` is
required. See `docs/PROJECT_DECISIONS.md`'s "Approval workflow" section. The exports stage is also
complete: a new `exports` table (`proposal_id`/`approval_id` FKs, `export_type`,
`export_schema_version`, `generated_at`, `correlation_id`, `content_sha256`, `outcome`) backs
`POST /v1/schedules/{proposal_id}/exports`, which requires both
`expected_proposal_fingerprint`/`expected_input_fingerprint` to match the canonical persisted
proposal and calls `require_exact_proposal_approval()` before building anything -- an unapproved
proposal cannot export. The result is one deterministic ZIP (`schedule.csv`/`exceptions.csv`/
`manifest.json`, fixed member order, fixed entry timestamps/permissions so a regenerated
idempotent replay is byte-identical); the manifest carries `routing_snapshot_bound: false`/
`operational_readiness: false` plus a factual caveat -- this proves only that an exact,
human-approved proposal was exported, never execution/dispatch/write-back/routing readiness. A
contract-only `ApprovedScheduleWritebackPort` Protocol (`dispatch_api/connectors/outbound.py`)
satisfies the "define, but do not yet connect" outbound write-back port requirement -- zero
implementations, zero callers, proven by a static tripwire. See `docs/PROJECT_DECISIONS.md`'s
"Exports" section. The proposal-history stage is also complete: every proposal persisted since
migration `0005` owns exactly one immutable `routing_snapshots` row -- the canonical resolved travel
legs the deterministic core consumed (recorded by a wrapper around the injected provider, never
re-fetched), truthful provider identity via the additive `DescribedTravelTimeProvider.describe()`
capability, and a separately versioned `routing_snapshot_fingerprint` -- written atomically with
the proposal on every creation path, fail-closed otherwise. `dispatch_api.services.replay`
replays a persisted proposal from its stored request and snapshot only (structurally unable to
reach a live provider) and independently re-validates it; pre-migration proposals are explicitly
`ROUTING_SNAPSHOT_UNAVAILABLE`, never backfilled. `GET /v1/schedules/{proposal_id}` and a bounded
`GET /v1/schedules` expose persisted facts only. `input_fingerprint`/`proposal_fingerprint` and
approval binding are unchanged. See `docs/PROJECT_DECISIONS.md`'s "Proposal history" section.
`docs/BUILD_PLAN.md`'s active stage remains `pilot`. The access-control stage is also complete:
every operational row belongs to exactly one organization (`organizations`, `api_credentials`,
migration `0006`; pre-existing history assigned to the single `legacy-development`
organization), `Authorization: Bearer` credentials resolve through one FastAPI dependency into a
typed `CallerContext`, every repository read is organization-scoped (a foreign row is
indistinguishable from a missing one), every write carries the caller's organization and actor,
idempotency keys are organization-scoped, and the operator UI authenticates through a
server-side Next.js proxy holding a server-only credential. See `docs/PROJECT_DECISIONS.md`'s
"Access control" section.

A production vendor connector, a *connected* outbound write-back adapter, an operational-readiness/routing-freshness gate, agent tool interface, or MCP server does not exist
yet. Caller identity is a bearer credential bound to one organization and one actor label; the
operator UI is one such actor per deployment, and individual operators are not distinguished
(no login system, roles, or permissions exist). The operator frontend (`apps/web`) exists but is intentionally
minimal: no route-per-step navigation (a persisted proposal is addressed as `?proposal=<id>` on
the single page and reopened from `GET` by id; a Previous proposals panel lists persisted
summaries), and no general in-app editing
capability beyond the now-complete nine-type manual-overrides workflow. The approved architecture
below defines how those later stages fit around the implemented
core; it does not authorize implementing them out of checklist order.

## Implemented architecture

`apps/api` is a Python backend using `uv`, `ruff`, strict `mypy`, `pytest`, and Google OR-Tools
CP-SAT. The current deterministic decision path is:

```text
SchedulingRequest
      |
      +--> validate_scheduling_request (IV1-IV9)
      |
      +--> HC1-HC5 / HC13 pre-solve filters
      |
      +--> optimizer.schedule (SO1, then SO2)
      |
      +--> evaluate_pairing_sequence (HC1-HC12 verification)
      v
SchedulingResult(assignments, structured exceptions)
```

The caller must validate the request before calling the optimizer. The optimizer remains the only
module that imports OR-Tools. Constraint functions remain solver-independent and authoritative for
post-solve verification.

## Approved target architecture

```text
                         HUMAN DISPATCHER
                               |
                         Operator UI
                               |
CSV / Excel ----+        typed API         +---- Future authorized agent
Vendor system --|--> connector adapters    |       API / MCP adapter
                |        |                  |              |
                +--------+------------------+--------------+
                                 |
                    TYPED APPLICATION SERVICES
              validate | generate | validate-result | explain
                 simulate | compare | request-approval | execute-approved
                                 |
            +--------------------+--------------------+
            |                                         |
   DETERMINISTIC DECISION CORE                 GOVERNANCE LAYER
 models -> validation -> constraints              audit records
       -> optimizer -> independent validator      approval state
       -> structured explanation facts            auth/authorization
            |                                         |
            +--------------------+--------------------+
                                 |
                    PERSISTENCE / CONNECTOR PORTS
                                 |
              Existing dispatch system / file export
```

Arrows into the core carry canonical typed models. Connectors, controllers, UI handlers, and tool
handlers never contain scheduling rules. Every caller reaches the same application services.

## Layer responsibilities

### Deterministic decision core

- Owns domain models, input validation, hard constraints, optimizer objectives, independent
  schedule validation, and structured facts used by explanations.
- Has no dependency on an LLM, UI, MCP, vendor SDK, or external-agent framework.
- Returns typed results and errors. It does not perform operational writes.

### Typed application services

- Orchestrate complete business capabilities: validate input, generate a schedule, validate a
  result, simulate a change, compare proposals, explain an exception, request approval, and execute
  an already-approved action.
- Are introduced only when their checklist stage has a real UI/API caller. The current Phase 3
  optimizer is not refactored speculatively.
- Provide the only supported path from delivery adapters to the core and governance layers.

### Simulation and action lifecycle

```text
typed request -> validate -> simulate/dry-run -> proposed change + impact
                                             |
                                      human review
                                             |
                           reject <--- approval ---> execute exact proposal
                                                        |
                                               outcome + audit event
```

Simulation is side-effect-free. Approval binds to the proposal and its input/data version. A stale
or modified proposal returns to simulation and review. Execution is idempotent where an external
system supports retries and must record partial/failed outcomes clearly.

### Existing-system connectors

- Inbound adapters map CSV/Excel or vendor schemas to canonical models, retaining source IDs and
  validation errors.
- Outbound adapters accept only approved typed commands/results. They own vendor authentication,
  mapping, idempotency, retries, and reconciliation.
- Vendor-specific fields and conditionals never enter optimizer or constraint code.

### Human UI and future agent/tool interface

- The operator UI remains the MVP interaction surface and approval authority.
- A later versioned API and MCP-compatible adapter expose a narrow allowlist of the same typed
  services. Tools do not access the database, solver internals, or connectors directly.
- Read/simulate capabilities and execute capabilities have separate authorization. A caller cannot
  approve its own consequential proposal.
- LLM output is untrusted input at the service boundary and receives the same schema validation,
  permissions, approval, and audit treatment as any other caller.

### Auditability

Audit records capture actor/caller type, request and correlation IDs, source/input versions,
capability and schema version, deterministic results and explanation codes, proposal identity,
human approval/rejection, execution outcome, and timestamps. Store structured operational facts,
not hidden chain-of-thought.

## Non-negotiable boundaries

- No LLM or agent decides feasibility, hard-constraint satisfaction, or optimizer objectives.
- No delivery adapter duplicates business or scheduling logic.
- No consequential write occurs from simulation, explanation, or recommendation code.
- No operational execution occurs without explicit human approval for the exact proposal.
- No vendor-specific connector logic enters the deterministic core.
- No external agent access is built before typed services, audit, approval, authentication, and
  authorization are implemented and tested.
- Domain and boundary contracts use explicit versioned types, not arbitrary dictionaries.
- No speculative abstraction is added before its approved build-plan stage.

## Architectural Decision Log

| Date | Decision | Rationale |
|------|----------|-----------|
| 2026-08-18 | `apps/api` uses `uv` for package/environment management | Single tool for venv, dependency resolution, lockfile, and interpreter pinning; current standard for reproducible Python projects. |
| 2026-08-18 | Python floor pinned to `>=3.12` (dev interpreter pinned to 3.12 via `.python-version`) | OR-Tools' numpy dependency ships type stubs requiring 3.12+ syntax — verified by a real `mypy` failure on 3.11, not assumed. 3.12 is also a mature, widely-supported release. |
| 2026-08-18 | `ruff` for formatting and linting, `mypy` (strict) for type checking, `pytest` for testing | Established, low-config current standards; matches `.ruff_cache`/`.mypy_cache`/`.pytest_cache` already anticipated in the root `.gitignore`. |
| 2026-08-18 | Google OR-Tools (CP-SAT) is the optimization library for the future scheduling module | Satisfies the non-negotiable boundary that scheduling/optimization logic must not depend on an LLM; installation and CP-SAT solve verified working on this stack. |
| 2026-08-19 | `TripId`/`DriverId`/`VehicleId` use `typing.NewType`, not plain type aliases | Plain aliases are structurally interchangeable under mypy, defeating the exact bug class opaque identifiers exist to catch (crossed-id references between a `DriverId` and a `VehicleId`). |
| 2026-08-19 | DateTime fields are timezone-aware `datetime.datetime`, UTC-normalized via a shared `_to_aware_utc` helper; `SchedulingRequest.operating_day_timezone` is validated at construction via `zoneinfo.ZoneInfo` | Naive datetimes are Python's most common date-handling footgun; enforcing awareness structurally at construction (not as a business rule) catches it immediately. UTC normalization avoids cross-timezone comparison bugs in later constraint-checking code. |
| 2026-08-19 | `validate_scheduling_request(request) -> list[InputValidationError]` is pure and non-raising; dataclasses stay permissive at construction (only structural representation rules are enforced in `__post_init__` — datetime timezone-awareness/UTC normalization, and `SchedulingRequest.operating_day_timezone`'s IANA-zone validity — never IV1-IV9's business rules) | Lets invalid-case test fixtures be constructed and passed into validation, matching CLAUDE.md §6's structured-reason requirement — a raised exception can't be inspected as data the way a returned violation list can. |
| 2026-08-19 | `VehicleType`/`DriverQualification` ship with minimal placeholder membership (`AMBULATORY`, `WHEELCHAIR`, `WHEELCHAIR_SERVICE`), documented in-code as temporary | The approved spec deferred real enum membership pending Phase 4's operator-approved fixtures ("do not invent values at implementation time") — placeholders unblock typing the rest of the domain model now without inventing a production taxonomy. |
| 2026-08-19 | Frozen dataclasses with `set`/`list`/`dict` fields (`Trip`, `Driver`, `SchedulingRequest`, `SchedulingException`, `SchedulingResult`) get an explicit `__hash__` via a shared `_fields_hash` helper (frozenset/tuple conversion at hash time), rather than changing the fields' declared types | Preserves the existing public API and validation behavior untouched while making these types safely usable as dict keys / set members — required once the future optimizer needs to key solver bookkeeping by `Trip`/`Driver` objects. |
| 2026-08-21 | `TravelTimeProvider.get_travel_estimate` raises `TravelTimeUnavailableError` (carrying origin/destination/reason) on failure, rather than returning `TravelEstimate \| None` | Keeps the failure-translation logic in one place per constraint (catch once, produce a `ConstraintType.TRAVEL_ESTIMATE_UNAVAILABLE` violation) instead of a None-check duplicated at every call site. Both a live routing API and a precomputed matrix have a coherent "could not produce an estimate" failure mode, so the raise-based contract holds regardless of which integration mechanism is chosen later. |
| 2026-08-21 | HC12's rounding tolerance is a module constant, `HC12_TOLERANCE_SECONDS = 60` | Absorbs routing-estimate/arithmetic rounding without hiding real scheduling inconsistencies. A constant, not a runtime parameter — V1 has no per-operator config surface yet. |
| 2026-08-21 | HC13 (`max_ride_minutes`) is evaluated as `check_trip_max_ride_time_feasibility`, a per-Trip feasibility pre-check, not a per-assignment hard constraint | HC12 already fixes ride duration to `travel_estimate + dwell_time` regardless of which candidate driver/vehicle/time is chosen, so HC13's result is assignment-independent in V1 — checking it once per Trip avoids re-deriving a fixed fact on every candidate. Documented caveat: a future routing model dependent on departure time, vehicle, pooling, or route sequence may require moving it back to per-assignment or sequence-level evaluation. |
| 2026-08-21 | `dispatch_api/constraints.py`'s 13 check functions are grouped into 4 categories by data dependency (static: HC1-5; per-assignment: HC6/7/11/12; sequence-level: HC8/9/10; per-Trip feasibility: HC13) but share one uniform return contract, `ConstraintViolation \| None`, across all of them | The categorization reflects which spec fields each HC's formula actually references — not an invented structure. The uniform return type lets the future optimizer package compose all 13 checks the same way regardless of category. |
| 2026-08-21 | Phase 3C Slice 1 ships `travel.py`/`constraints.py` as interfaces only (`NotImplementedError` stub bodies); real HC1-HC13 logic is deferred to the next Phase 3C slice | Scopes the slice to interface design, reviewed and approved separately from implementation. Explicit, accepted consequence: `dispatch-scheduling-test-gate` reports FAIL for this slice (no constraint has a passing test yet) — confirmed twice, including after an outside-voice challenge that proposed implementing HC1-5 now. |
| 2026-08-21 | Phase 3C Slice 2 implements real HC1-HC13 logic, adding a shared `_resolve_travel_estimate` helper (used by HC8, HC9, HC10, HC12, and the relocated HC13) that centralizes the `TravelTimeUnavailableError` -> `TRAVEL_ESTIMATE_UNAVAILABLE` translation | Closes out the Slice 1 interface layer with working logic and passing tests (`dispatch-scheduling-test-gate` now PASSes). The helper removes 5 near-identical try/except blocks that would otherwise duplicate the exception-translation logic — real, present duplication, not speculative. |
| 2026-08-21 | `check_trip_max_ride_time_feasibility`'s precheck budget is `max_ride_minutes*60 - HC12_TOLERANCE_SECONDS`, not `max_ride_minutes*60` (Phase 3C Slice 2) | Refines the Slice 1 relocation decision above: HC12's ±60s tolerance means a Trip's actual, HC12-legal scheduled duration is not perfectly pinned to the nominal `travel_estimate + dwell_time` value — it can legally drift up to `HC12_TOLERANCE_SECONDS` later. Subtracting the tolerance from the precheck's budget guarantees no HC12-legal assignment can silently exceed `max_ride_minutes`, closing a gap an outside-voice review caught before implementation (see the Slice 1 row above: the "assignment-independent" framing there holds only at ε=0, not under HC12's actual ±60s tolerance). |
| 2026-08-21 | Phase 3C Slice 3 adds `evaluate_pairing_sequence` to `constraints.py`, composing HC1-HC12 for one driver-vehicle pairing's ordered candidate sequence (`ScheduledTrip`, a `NamedTuple[Trip, Assignment]`); HC13 stays excluded (per-Trip precheck, not per-assignment) | Scoped narrowly to a single pairing, not multi-pairing `SchedulingResult` assembly or any candidate-generation/decision logic — those remain the not-yet-built optimizer's job. `ScheduledTrip` is a `NamedTuple` (not a bare tuple) for self-documenting field access at every call site and test. |
| 2026-08-21 | `evaluate_pairing_sequence` requires `sequence` non-decreasing by `scheduled_pickup_time` (equal pickup times pass through; HC9 determines their feasibility) and returns a non-raising `SequenceOrderError` — not an exception — when violated | Mirrors `_resolve_travel_estimate`'s existing `TravelEstimate \| ConstraintViolation` union-return pattern, preserving this module's established convention that only `TravelTimeUnavailableError` (a genuine capability failure) raises — never a business-rule or input-shape mismatch. An outside-voice review caught that the originally planned `ValueError` would have broken this just-established uniformity across every HC-composing function in the module. |
| 2026-08-25 | Phase 3D Slice 1 implements `dispatch_api.optimizer.schedule` as a deterministic CP-SAT solver: continuous integer time, pre-solve reuse of HC1-HC5/HC13, `AddCircuit` sequencing, one worker, fixed seed, 30-second optimality guard, and post-solve `evaluate_pairing_sequence` verification | Establishes the first schedule-generating core without changing HC semantics, public models, fixed driver-vehicle pairings, or the LLM boundary. A non-optimal solve or verification mismatch fails loudly as an optimizer invariant error rather than returning a partial or unsafe schedule. |
| 2026-08-25 | Phase 3D Slice 2 adds SO2 as a second lexicographic solve: first prove and fix the SO1 maximum scheduled-trip count, then minimize total appointment lateness | Improves schedule quality without trading away the primary objective. Trips without appointment times contribute no lateness term. |
| 2026-08-27 | Dispatch Systems is agent-ready through shared typed application services around the deterministic core; UI, API, connectors, and later API/MCP tools are adapters over those services | Prevents separate human and agent implementations from drifting while keeping scheduling rules in one inspectable, testable decision system. Service extraction is deferred until the API/UI phases have real callers. |
| 2026-08-27 | Simulation/dry-run is side-effect-free and precedes every consequential operational write; approval binds to the exact proposal and input/data version | Lets a dispatcher inspect impact before action and prevents a stale or materially changed proposal from reusing an old approval. |
| 2026-08-27 | Existing-system connectors translate external schemas at the boundary and never enter the optimizer/validator | Supports CSV/Excel first and vendor APIs later without coupling scheduling logic to any dispatch platform. |
| 2026-08-27 | External-agent access is post-MVP and may be exposed only through a versioned API and MCP-compatible thin adapter after typed services, audit, approval, authentication, and authorization exist | Keeps the optimizer-first MVP focused and makes future tool access subject to the same validation, permissions, human gates, and audit trail as the operator UI. |
| 2026-08-27 | Phase 3D optimization-quality slice measures solver performance at three synthetic benchmark tiers (5/2, 20/4, 60/10 trips/pairings) and sets documented solve-time acceptance ceilings — small/medium 2.0s/3.0s (flat floor, sub-second observed timings), large 18.0s (~2.1x the observed 7.4s-8.4s maximum, ~12s margin below `MAX_SOLVE_SECONDS=30.0`) — without changing `MAX_SOLVE_SECONDS`, HC1-HC13, or the approved SO1/SO2 objective set | Real measurement (`apps/api/tests/test_optimizer_benchmark.py`), not an assumed number, per `docs/specs/phase3d-optimization-quality.md` decisions D2/D3. The large tier's ~8s cost (O(trips²) between-arc candidates per pairing, two full CP-SAT solves per `schedule()` call) comfortably clears the guard today but is flagged for re-measurement before assuming it holds at real operator scale (decision D5). |
| 2026-08-27 | A private, non-public `_TEST_ONLY_MAX_SOLVE_SECONDS_OVERRIDE` module attribute in `optimizer.py` lets a test force a real non-`OPTIMAL` CP-SAT status; a second test monkeypatches `optimizer.py`'s own imported reference to `evaluate_pairing_sequence` to force a post-solve verification mismatch | Per decision D4: both `OptimizerInternalError` invariant-failure branches were previously reviewed but never triggered at runtime by any test. Neither change touches `schedule()`'s public signature, `MAX_SOLVE_SECONDS`, or production verification behavior. |
| 2026-08-27 | The `explanations` stage adds `dispatch_api.explanations.explain_result`: typed `ScheduledFactCode`/`UnscheduledReasonCode` facts for every assignment and unscheduled trip, strictly downstream of `schedule()` -- it only reads an already-produced `SchedulingResult` (plus a second, unmodified `schedule()` call for the single-trip contention re-solve) and never influences scheduling. Scheduled facts (`ASSIGNMENT_IN_MAX_COVERAGE_SCHEDULE`, `APPOINTMENT_LATENESS`) are worded to prove only what SO1/SO2 actually establish, never a superlative or per-trip-necessity claim. Unscheduled trips distinguish confirmed `NO_FEASIBLE_PAIRING` from confirmed `GLOBAL_SCHEDULING_CONTENTION` via a downstream single-trip re-solve, not an assertion | Closes the `explanations` build-plan stage per `docs/specs/explanations.md` (D1-D6 plus additional decisions). No rendering, API, persistence, or agent layer added -- deliberately deferred. Explanation-classification overhead measured (~0.0004s/contention trip, ~0.0014s for four) and found negligible, so no caching/batching was added. |
| 2026-08-27 | `optimizer.py`'s `_build_pairing_circuits` gives every candidate trip an unconstrained topological closure arc back to depot when `pairing.end_location is None`, instead of relying on a real `depot_in` leg that was never computed for that case | Fixes a pre-existing bug discovered while testing the explanations layer: any pairing with `end_location=None` was completely unschedulable, because `AddCircuit` had no arc to close a non-empty route without a `depot_in` entry, and `_precompute_travel_arcs` only ever populated one when `end_location` was set. HC10's real semantics (`constraints.py`) already correctly treat `end_location=None` as "no return-location constraint applies" -- this was purely a CP-SAT transcription gap. The closure arc carries no duration, no timing constraint, and enters no objective. `end_location`-set behavior is byte-identical to before. |

## Rule

This document records architecture decisions that have actually been made. It must not
contain speculative, planned, or hypothetical future architecture. An entry is added to
the decision log only when a decision has actually been made — not when one is proposed
or under discussion.
