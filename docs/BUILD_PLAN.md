# Dispatch Systems — Canonical Build Plan and Master Checklist

## Authority and sequencing rule

This roadmap guides order and prevents premature work. It cannot override `CLAUDE.md`,
`docs/PRODUCT.md`, `docs/ARCHITECTURE.md`, an approved feature spec, or
`docs/DEVELOPMENT_WORKFLOW.md`. A human must approve any active-stage change or deliberate work on
a later stage.

Agent-readiness is integrated into the normal product sequence. It is not a parallel project. The
current task remains the deterministic optimizer. Shared services, simulation, audit, and approval
are added when the API/UI workflow needs them. External agent access comes only after the MVP pilot.

## Machine-readable stage record

Keep stage IDs stable because the supervisor validates roadmaps against this block.

```json supervisor-build-plan
{
  "version": 1,
  "current_stage": "pilot",
  "stages": [
    {"id": "phase-0", "title": "Repository foundation", "status": "complete", "summary": "Repository, backend tooling, governing rules, product context, architecture record, and development workflow."},
    {"id": "phase-1", "title": "Supervisor workflow", "status": "complete", "summary": "Bounded orchestration, risk routing, human approval, validation, review, commit, state, and context/decision caches."},
    {"id": "phase-2", "title": "Continuous epic execution", "status": "complete", "summary": "Strict roadmaps, dependency order, crash-safe resume, automatic low/medium approval, limits, and clean-commit advancement."},
    {"id": "phase-3a", "title": "Typed scheduling domain", "status": "complete", "summary": "Typed trips, drivers, vehicles, pairings, assignments, requests, results, violations, and related domain contracts."},
    {"id": "phase-3b", "title": "Input validation", "status": "complete", "summary": "IV1-IV9 deterministic request validation with structured errors and tests."},
    {"id": "phase-3c", "title": "Hard-constraint foundation", "status": "complete", "summary": "Travel abstraction, HC1-HC13 real logic, sequence evaluation, explainable violations, and valid/invalid tests."},
    {"id": "phase-3d", "title": "Deterministic scheduler", "status": "complete", "summary": "Deterministic CP-SAT scheduler with SO1 (maximum scheduled trips) and SO2 (appointment-lateness minimization) accepted as the objective set for the current MVP. No SO3. HC1-HC13, fixed pairings, and post-solve verification unchanged."},
    {"id": "optimization-quality", "title": "Optimization quality and Phase 3 closeout", "status": "complete", "summary": "Representative deterministic synthetic benchmarks (5/2, 20/4, 60/10 trips/pairings) all reach OPTIMAL within documented ceilings; both OptimizerInternalError invariant-failure paths have runtime test coverage. MAX_SOLVE_SECONDS remains 30.0. No SO3 approved."},
    {"id": "explanations", "title": "Deterministic explanations", "status": "complete", "summary": "Typed ScheduledFactCode/UnscheduledReasonCode facts for every assignment and unscheduled trip via dispatch_api.explanations.explain_result(), strictly downstream of schedule(). No rendering, API, persistence, or agent layer added."},
    {"id": "sample-datasets", "title": "Representative sample datasets", "status": "complete", "summary": "Five clearly labelled representative synthetic datasets (tiny, normal, wheelchair-heavy, impossible, stress) with internally reviewed and measured expected results against the real optimizer. Not operator-reviewed -- no external transportation operator or dispatcher has evaluated these datasets; that comparison remains a future pilot-readiness requirement."},
    {"id": "independent-validator", "title": "Independent schedule validator", "status": "complete", "summary": "dispatch_api.independent_validator.validate_schedule/validate_schedule_or_raise independently verify HC1-HC13 compliance and result-integrity invariants against a produced SchedulingResult -- never imports optimizer.py or OR-Tools. Not wired into optimizer.schedule() or any operational workflow yet; that integration is deferred to the application-services stage."},
    {"id": "travel-provider", "title": "Production travel provider", "status": "complete", "summary": "dispatch_api.production_travel.GoogleRoutesTravelTimeProvider implements the existing, unmodified TravelTimeProvider Protocol against Google Routes API Compute Route Matrix with in-process caching, bounded timeout/retry, and additive batch-prefetch. Fully covered by mocked-transport tests (29) and optimizer regression tests (5); NOT yet live-verified against the real Google Routes API -- no DISPATCH_GOOGLE_ROUTES_API_KEY was configured, so the opt-in live smoke test was skipped, not passed. Not pilot-ready until that live verification runs."},
    {"id": "application-services", "title": "Typed application services", "status": "complete", "summary": "dispatch_api.services.generate_schedule/simulate_schedule orchestrate input validation -> optimizer.schedule() -> independent_validator.validate_schedule_or_raise() -> explanations.explain_result() -> typed result, with no successful result possible after a failed validation gate. ScheduleCommand shared by both; GenerateScheduleResult/SimulationResult stay distinct types. TravelTimeProvider is injected, never constructed here. Proposal/input SHA-256 fingerprints added (content-identity only, not a security mechanism). This is now the required product-facing orchestration boundary -- future callers must not reproduce this sequencing independently."},
    {"id": "simulation", "title": "Simulation and comparison", "status": "complete", "summary": "dispatch_api.services.compare_proposals(baseline, candidate) -> ProposalComparison adds deterministic proposal comparison alongside the already-complete side-effect-free dry-run (simulate_schedule). Pure, side-effect-free, independent of simulate_schedule/generate_schedule; never re-runs optimization or validation; never mutates or recomputes fingerprints. Factual metric deltas and typed assignment/exception change facts are always returned; objective (SO1/SO2) preference is withheld as NOT_COMPARABLE unless input_fingerprint, objective_set, operating_day, and fingerprint-schema semantics all match. No SO3, no LLM/natural-language summary, no combined simulate_and_compare service."},
    {"id": "api", "title": "Scheduling API", "status": "complete", "summary": "POST /v1/schedules/generate, /simulate, /compare and GET /healthz over the existing dispatch_api.services layer -- controllers are transport-only, call exactly one dispatch_api.services function each, and never orchestrate optimizer/independent_validator/explanations directly (enforced by a static tripwire test). Introduces the api stage's own minimum persistence (scheduling_requests, proposals, idempotency_records, audit_events -- PostgreSQL/SQLAlchemy 2.x/Alembic, no SQLModel) with database-constraint-authoritative idempotency and strict success-path transaction atomicity. /compare accepts persisted proposal IDs only, never client-submitted schedule/explanation payloads. No auth, caller identity remains NULL."},
    {"id": "database", "title": "Persistence and audit records", "status": "complete", "summary": "The api stage already delivered this stage's independently actionable core persistence (PostgreSQL/SQLAlchemy 2.x/Alembic, scheduling_requests/proposals/idempotency_records/audit_events, immutable proposal persistence, atomic transaction/audit semantics, PostgreSQL integration coverage). This stage performed the persistence correctness/completion work the database-stage gap analysis found missing: fixed the idempotency-expiry reclaim bug (recursive INSERT retry against a still-existing expired primary key -> RecursionError -> 500), replaced with a non-recursive, database-authoritative conditional-UPDATE reclaim; added the permanent Alembic upgrade/downgrade/upgrade regression test the original spec's file plan named but never got; added direct regression coverage for the already-promised scheduling_requests dedup guarantee. Closes based on repository reality, not because approval/execution/actor-identity/routing-snapshot persistence exists -- none of that was added, and none of it is claimed. Those remain owned by approval-workflow, execution/connector, access-control, and future provider work respectively."},
    {"id": "csv-import", "title": "CSV import connector", "status": "complete", "summary": "dispatch_api.connectors.csv.import_csv_bundle maps a fixed-schema CSV bundle (metadata/trips/vehicles/drivers/pairings, optional vehicle_type_compatibility) into the existing canonical SchedulingRequest via a two-pass structural-then-canonical design, returning typed row/import-level errors and typed ImportProvenance/RowProvenance -- durable persistence of that provenance is not part of this stage (no caller exists yet); see docs/PROJECT_DECISIONS.md's \"CSV import connector\" section."},
    {"id": "frontend", "title": "Operator frontend", "status": "complete", "summary": "apps/web (Next.js/App Router) is a single-workspace operator UI over dispatch_api.api: import CSV -> review validity -> generate/simulate -> inspect schedule/unscheduled explanations -> re-import modified data -> simulate -> compare. Adds POST /v1/imports/csv as a thin adapter over the already-approved CSV connector, plus a path-aware request-size fix (existing 5MB scheduling limit unchanged; a new, separate 32 MiB limit for the import endpoint only). Workspace state is fully ephemeral (no browser storage of scheduling data); no proposal history/retrieval UI exists. See docs/PROJECT_DECISIONS.md's \"Operator frontend\" section for the complete settled design."},
    {"id": "manual-overrides", "title": "Manual overrides", "status": "complete", "summary": "dispatch_api.overrides.apply_manual_overrides (pure, no I/O, no optimizer call) applies one of nine approved typed override changes to a baseline's reconstructed SchedulingRequest, producing a derived request -- never mutating the baseline or any SchedulingResult. POST /v1/schedules/{proposal_id}/overrides/simulate reconstructs the trusted baseline from persisted canonical JSON, applies the override, re-simulates via the existing unmodified simulate_schedule() (never generate_schedule()), and persists the resulting simulation proposal plus a manual_overrides trace row on success only (rejected attempts get a best-effort audit_events row, no manual_overrides row). Idempotency-Key is required on this endpoint (modified from the draft spec's optional recommendation). Comparison against the baseline stays a separate, already-existing /compare call the frontend makes itself. Verified against a real local PostgreSQL instance: migration cycle, FK enforcement, atomic persistence, idempotency replay/conflict, and rollback-orphan behavior all pass (11/11 live_db tests). See docs/PROJECT_DECISIONS.md's \"Manual overrides\" section for the complete settled design."},
    {"id": "approval-workflow", "title": "Operational approval", "status": "complete", "summary": "dispatch_api.services.approval (approve_proposal/check_proposal_approval/require_exact_proposal_approval) binds explicit human approval to one exact, immutable, already-computed proposal -- proposal_id + proposal_version + proposal_fingerprint + input_fingerprint. POST /v1/schedules/{proposal_id}/approve requires both expected_proposal_fingerprint and expected_input_fingerprint to match the canonical persisted proposal (never recomputes or reruns anything), requires Idempotency-Key (422 IDEMPOTENCY_KEY_REQUIRED if absent), and allows at most one approval per proposal (proposal_id UNIQUE, 409 PROPOSAL_ALREADY_APPROVED on a second attempt). Both generated and simulated proposals may be approved; approval never changes kind -- a simulated-and-approved proposal still shows 'Simulation — not executed' alongside 'Approved'. Proves ONLY exact proposal approval, never operational/execution readiness: no routing/external-data snapshot is bound (TravelEstimate values, provider identity, and routing freshness are not persisted anywhere), so this closeout explicitly does not satisfy the routing-snapshot half of the still-open 'bind proposal_fingerprint and routing-snapshot versions' checklist item below. Verified against a real local PostgreSQL instance: migration cycle, FK and UNIQUE-constraint enforcement, atomic persistence, idempotency replay/conflict, duplicate-approval conflict, and rollback-orphan behavior all pass (20/20 live_db tests). See docs/PROJECT_DECISIONS.md's \"Approval workflow\" section for the complete settled design."},
    {"id": "exports", "title": "Exports and approved write-back port", "status": "complete", "summary": "dispatch_api.services.exports (build_approved_schedule_export/build_exception_report_export/build_export_manifest, pure) plus exports_csv/exports_zip build one deterministic ZIP (schedule.csv + exceptions.csv + manifest.json, fixed order) from an exact, already-approved proposal. POST /v1/schedules/{proposal_id}/exports requires both expected_proposal_fingerprint and expected_input_fingerprint to match the canonical persisted proposal, then calls require_exact_proposal_approval() before building anything -- an unapproved proposal cannot export. Idempotency-Key is required; same key + same command regenerates byte-identical bytes from the persisted exports row's own generated_at (never wall-clock on replay) rather than storing binary content. A new exports table (migration 0004) records export_id/proposal_id/approval_id/content_sha256 traceability only -- no file bytes, no object storage. The manifest explicitly carries routing_snapshot_bound=false and operational_readiness=false plus a factual caveat -- this stage proves only that an exact, human-approved proposal was exported, never that it is execution-ready; the still-open routing/external-data-freshness checklist item below is not closed by this stage. A contract-only ApprovedScheduleWritebackPort Protocol (dispatch_api/connectors/outbound.py) satisfies the 'define, but do not yet connect' outbound write-back port requirement -- zero implementations, zero callers, proven by a static AST tripwire. Verified against a real local PostgreSQL instance: migration cycle, both exports FKs enforced, atomic persistence, exact content-hash match, idempotency replay/conflict, rollback-orphan prevention, and the approved-only gate all pass (28/28 live_db tests). See docs/PROJECT_DECISIONS.md's \"Exports\" section for the complete settled design."},
    {"id": "pilot", "title": "MVP pilot readiness", "status": "planned", "summary": "Verify the human workflow end to end with representative or pilot operator data and acceptance criteria."},
    {"id": "proposal-history", "title": "Proposal history and routing snapshot", "status": "complete", "summary": "Every persisted proposal now owns exactly one immutable routing snapshot (routing_snapshots, migration 0005): the canonical resolved travel legs the deterministic core consumed, provider name/version/routing mode, availability, duration, distance, resolved_at, and a separately versioned routing_snapshot_fingerprint -- written in the same transaction as the proposal on every creation path (generate, simulate, override-derived), fail-closed if the provider cannot describe itself or observations conflict. dispatch_api.services.replay.replay_proposal + scripts/replay_proposal.py replay a persisted proposal from its stored request and snapshot only (structurally unable to reach a live provider), independently re-validate the stored schedule, and report REPRODUCED/DIVERGED; pre-migration proposals return ROUTING_SNAPSHOT_UNAVAILABLE and are never backfilled. GET /v1/schedules/{proposal_id} and bounded GET /v1/schedules expose persisted facts only (no optimization, no provider call, no write). input_fingerprint and proposal_fingerprint semantics unchanged; approval binding unchanged. The 2026-09-04 -> 2026-09-07 Google drift event is a permanent deterministic regression test. The follow-up frontend slice (same spec, section 12) adds a Previous proposals panel, Reopen from the persisted GET record, and ?proposal=<id> URL addressing so a refresh or direct link reopens the exact stored proposal with zero generation calls; no browser storage of operational data. Access control deliberately deferred. See docs/specs/proposal-history.md and docs/PROJECT_DECISIONS.md's \"Proposal history\" section."},
    {"id": "access-control", "title": "Minimum organization isolation + actor identity", "status": "complete", "summary": "organizations and api_credentials tables (migration 0006; every pre-existing request/proposal/idempotency/audit row assigned to the single legacy-development organization, scheduling_requests re-keyed to (organization_id, input_fingerprint), idempotency_records to (organization_id, idempotency_key, endpoint), reversible on SQLite and PostgreSQL). Authorization: Bearer dsk_ tokens (256-bit CSPRNG, SHA-256 hash stored, constant-time compare) resolve through one FastAPI dependency into a typed CallerContext; every failure is the same 401 UNAUTHENTICATED; every /v1 route requires it, /healthz stays open. Every repository read is organization-scoped (a foreign row is indistinguishable from a missing one) and every write stamps the caller's organization and actor, including approvals, overrides, exports, and all audit events. Static tripwires pin the boundary. The operator UI authenticates through a server-side Next.js proxy with a server-only credential (one actor per deployment); no login system. Not built: SSO/OAuth/SCIM/RBAC/roles/permissions/admin/passwords/invitations/billing/user management/rate limits/credential rotation UI. See docs/specs/access-control.md and docs/PROJECT_DECISIONS.md's \"Access control\" section."},
    {"id": "external-agent-access", "title": "External agent and MCP-compatible tools", "status": "planned", "summary": "Expose an allowlisted subset of the same typed services through the versioned API and a thin MCP-compatible adapter."},
    {"id": "vendor-connectors", "title": "Pilot-driven vendor connectors", "status": "planned", "summary": "Add only customer-justified vendor adapters with mapping, idempotency, retries, reconciliation, and guarded write-back."}
  ]
}
```

## Current status

Phase 3D, the optimization-quality closeout, the explanations stage, the sample-datasets stage, the
independent-validator stage, the travel-provider stage, the application-services stage, the
simulation stage, the api stage, the database stage, the csv-import stage, the frontend stage, the
manual-overrides stage, the approval-workflow stage, the exports stage, the proposal-history
stage, and the access-control stage are all complete. `pilot` is the active build-plan stage (the
`proposal-history` and `access-control` stages were inserted after it and closed in 2026-09;
`pilot`'s own baselines and remaining gate items are untouched). The repository contains typed models, IV1-IV9, HC1-HC13, `TravelTimeProvider`, `evaluate_pairing_sequence`,
`dispatch_api.optimizer.schedule`, `dispatch_api.explanations.explain_result`, the `sample_data`
representative-dataset package, `dispatch_api.independent_validator`,
`dispatch_api.production_travel`, `dispatch_api.services`, `dispatch_api.api`,
`dispatch_api.connectors.csv`, `dispatch_api.services.exports` (plus `exports_csv`/`exports_zip`),
`dispatch_api.connectors.outbound` (contract-only, unconnected), and `apps/web` (the operator
frontend).

- Slice 1 is complete: CP-SAT schedules trips onto fixed driver-vehicle pairings, maximizes trip
  count, is deterministic, and revalidates solved sequences.
- Slice 2 is complete: after fixing the maximum trip count, the solver minimizes total appointment
  lateness. SO1 is never traded away.
- Phase 3D closeout is accepted for the current MVP on this basis: SO1 maximizes scheduled-trip
  count; SO2 minimizes appointment lateness without sacrificing SO1; HC1-HC13 remain unchanged and
  enforced; driver-vehicle pairings remain fixed; solver behavior is deterministic; post-solve
  verification remains mandatory; both `OptimizerInternalError` invariant-failure paths (non-OPTIMAL
  solve status, post-solve verification mismatch) have runtime test coverage; representative
  deterministic synthetic benchmarks exist and all three tiers (small/medium/large) reach OPTIMAL
  within documented ceilings; current 60-trip/10-pairing performance is acceptable for this stage;
  `MAX_SOLVE_SECONDS` remains 30.0, unchanged; no SO3 is approved.
- Explanations closeout is accepted on this basis: deterministic typed explanation facts
  (`ScheduledFactCode`/`UnscheduledReasonCode`) are implemented for every assignment and
  unscheduled trip; the explanation layer is strictly downstream of `schedule()` and never
  influences scheduling; scheduled facts avoid unprovable optimization claims
  (`ASSIGNMENT_IN_MAX_COVERAGE_SCHEDULE` proves only that the assignment is part of a
  schedule-count-optimal result, never that this specific trip was necessary or preferred;
  `APPOINTMENT_LATENESS` reports a plain computed `lateness_seconds` value, never a superlative);
  unscheduled trips distinguish confirmed static infeasibility (`NO_FEASIBLE_PAIRING`) from
  confirmed `GLOBAL_SCHEDULING_CONTENTION`, verified via a downstream single-trip re-solve rather
  than asserted; explanation-classification overhead was measured and is negligible at tested scale
  (~0.0004s for one contention trip, ~0.0014s for four -- well under 1% of primary solve time), so
  no caching/batching was added; no rendering, API, persistence, or agent layer was added. A
  pre-existing optimizer bug found while testing this layer --
  `DriverVehiclePairing.end_location=None` made a pairing completely unschedulable -- was fixed
  separately (`optimizer.py`'s circuit-closure arc), and the explanations test suite now includes
  coverage for that case.
- Sample-datasets closeout is accepted on this basis: five clearly labelled, explicitly SYNTHETIC
  representative datasets exist under `sample-data/` (repository-level identity boundary) and
  `apps/api/sample_data/` (typed Python builders returning a `SampleDataset` bundle of request +
  deterministic travel-time provider + `DatasetExpectation`) -- `tiny` (5 trips/2 pairings, all
  scheduled by construction), `normal` (30 trips/6 pairings, measured outcome: all 30 scheduled,
  zero exceptions), `wheelchair_heavy` (20 trips/4 pairings, measured outcome: 16 scheduled/4
  unscheduled, matching the provable pigeonhole minimum), `impossible` (7 trips/4 pairings,
  measured outcome: 1 scheduled/6 unscheduled, all nine `UnscheduledReasonCode` values confirmed
  present), and `stress` (opt-in via the existing `benchmark` marker; committed default reduced
  from the originally-attempted 100 trips/20 pairings to 60 trips/12 pairings after 100/20 failed
  to reach `OPTIMAL` within the existing 30-second per-phase `MAX_SOLVE_SECONDS` guard --
  `MAX_SOLVE_SECONDS` was not raised and no 150/30 expansion was attempted). `sample_data` code
  does not import from `apps/api/tests/`, enforced by a static test. **These expected outcomes are
  internally reviewed and measured against the real optimizer -- they are explicitly not
  operator-reviewed.** No external transportation operator or dispatcher has evaluated these
  datasets; the project owner's approval is not equivalent to operator validation. Comparing
  representative dataset assumptions against anonymized real operator data, actual operator
  workflows, or direct dispatcher/operator review remains a separate, unchecked requirement in the
  MVP pilot gate below. Two implementation-time discoveries are recorded as factual notes, not
  blockers, in `docs/PROJECT_DECISIONS.md`: `wheelchair_heavy`'s adversarial structure shows steep,
  near-exponential solve-time growth past ~16 total trips, and HC12's drift tolerance can interact
  with unrealistically short synthetic travel distances to mask contention (found and fixed inside
  the dataset, not in HC1-HC13). No changes were made to HC1-HC13, SO1, SO2, or solver settings.
- Independent-validator closeout is accepted on this basis: `dispatch_api.independent_validator`'s
  `validate_schedule` (pure, non-raising) and `validate_schedule_or_raise` (fail-loud, raises
  `ScheduleValidationError`) independently verify a produced `SchedulingResult` against HC1-HC13 and
  typed result invariants (assignment identity/integrity, scheduled/unscheduled partition
  consistency, vehicle/driver double-booking, single-assignment timing sanity) -- never importing
  `optimizer.py` or OR-Tools, and never calling `evaluate_pairing_sequence` (the validator
  independently reconstructs each pairing's route from `SchedulingResult.assignments` and
  re-verifies HC1-HC13 via `constraints.py`'s authoritative check functions directly, rather than
  delegating that orchestration). The explicitly accepted limitation: a latent bug inside a reused
  `check_hc*` formula itself is not independently caught by this validator -- only
  wiring/transcription/orchestration bugs are, matching the architecture's single-source-of-truth
  design for HC1-HC13. All four fast-tier representative datasets (`tiny`/`normal`/
  `wheelchair_heavy`/`impossible`) and the opt-in `stress` dataset validate cleanly against the real
  optimizer's real output; no existing optimizer/constraint bugs were discovered during this stage.
  Validator runtime is negligible against solve time (~0.0001s-0.0002s measured, vs. solve times up
  to ~18.7s). `validate_schedule_or_raise` is **not** wired into `optimizer.schedule()` or any
  operational workflow -- deliberately deferred until an application-service/CLI/API orchestration
  layer exists to enforce `optimizer.schedule() -> independent_validator.validate_schedule_or_raise()
  -> explanations/persistence/presentation`; see the new unchecked item under "Shared product
  capabilities" below. `optimizer.py`'s own existing post-solve `evaluate_pairing_sequence`
  verification is unchanged and not weakened.
- Travel-provider closeout is accepted on this basis:
  `dispatch_api.production_travel.GoogleRoutesTravelTimeProvider` satisfies the existing,
  **unmodified** `TravelTimeProvider` Protocol against Google Routes API's `Compute Route Matrix`
  endpoint (`TRAFFIC_UNAWARE`/static routing for V1) -- no change to `TravelEstimate` or
  `TravelTimeUnavailableError`, and no vendor-specific type crosses the provider's public surface.
  An additive `BatchTravelTimeProvider` Protocol (`travel.py`) plus a narrow, isinstance-gated touch
  to `optimizer.py`'s `_precompute_travel_arcs` (`_enumerate_travel_pairs` + one conditional
  `prefetch()` call) batches travel lookups by shared origin into 625-element-capped matrix
  requests, paced sequentially (never concurrently) against Google's documented 3,000-elements/
  minute rate limit -- measured at `normal` (30 trips/6 pairings): 767 distinct pairs -> 66 matrix
  requests (~36x fewer round-trips than 2,392 unbatched calls); `stress` (60/12): 5,040 distinct
  pairs -> 132 matrix requests (~334x fewer than 44,110 unbatched calls). **Correction to an earlier
  estimate**: this stage's own spec speculated ~9 matrix requests for `stress` assuming ideal
  origin-packing; the real, measured count is 132, because the pair space is fragmented across many
  origins with moderate destination counts rather than concentrated in a few large groups -- the
  132 figure is the one that stands, permanently correcting the earlier estimate. Every failure mode
  (timeout, transient 5xx/429, permanent 4xx, malformed response, no route, missing/failed matrix
  cell, exhausted prefetch operation budget) becomes the existing `TravelTimeUnavailableError`,
  propagating unchanged through `constraints.py`, `optimizer.py`, `independent_validator.py`, and
  `explanations.py` -- no travel time is ever fabricated. Bounded, non-hanging behavior: 10s
  per-request timeout, up to 3 attempts with capped backoff, and a 120s overall `prefetch()`
  operation deadline (`DISPATCH_TRAVEL_PROVIDER_MAX_OPERATION_SECONDS`) beyond which any
  not-yet-fetched pair is negatively cached rather than awaited indefinitely. In-process,
  provider-instance-scoped cache only (positive TTL 24h, negative TTL 5min, no Redis/persistent
  cache), keyed by origin/destination coordinates, routing mode, and provider version -- departure
  time intentionally absent because V1 is static. `DISPATCH_GOOGLE_ROUTES_API_KEY` is required and
  fails loudly if unset; no real key is committed anywhere; the key is never logged. **Cost finding,
  corrected from the original draft**: Mapbox was documented as materially cheaper at evaluation time
  (100,000 vs. 10,000 free elements/month; $2/1,000 vs. $5/1,000 past the free tier) -- Google was
  still selected for product/engineering fit, mature routing infrastructure, Canadian suitability,
  and a clean same-vendor path to traffic-aware routing if ever separately approved, not because it
  was cheaper; both vendors' pricing/quota figures are time-sensitive and must be re-verified before
  production use. **Verification status, stated precisely**: 29 mocked-transport provider tests and
  5 optimizer batching-regression tests all pass, the full backend suite is green (258 passed, 9
  deselected), and the opt-in `benchmark` suite passes (8/8) -- but the provider has **not** been
  live-verified against the real Google Routes API. No `DISPATCH_GOOGLE_ROUTES_API_KEY` was
  configured during this stage, so the opt-in `live_provider`-marked smoke test **skipped**, it did
  not pass against a real request. This is not described as live-verified, production-proven, or
  pilot-ready -- that verification is a new, explicitly unchecked requirement in the MVP pilot gate
  below. Real operator-scale routing cost/latency remains unproven, and the underlying
  optimizer-side pair-growth cost this stage's batching reduces round-trips for (but does not fix)
  remains a known, separately-tracked future scale concern
  (`docs/PROJECT_DECISIONS.md`'s "Discoveries" section). No pre-existing optimizer/constraint/
  validator/explanation bugs were found during this stage; one real bug was found and fixed in this
  stage's own new code (`TravelEstimateCache` initially used the real system clock instead of an
  injectable one, breaking testable TTL expiry -- fixed by threading `now_fn` through it).
- Application-services closeout is accepted on this basis:
  `dispatch_api.services.generate_schedule`/`simulate_schedule` are now **the** supported
  product-facing entry point for consequential scheduling workflows -- both orchestrate, in strict
  order, IV1-IV9 input validation (`validate_scheduling_request`) -> `optimizer.schedule()` ->
  `independent_validator.validate_schedule_or_raise()` -> `explanations.explain_result()` -> a typed
  result, moving no business logic out of the deterministic core (HC1-HC13, SO1/SO2, routing-vendor
  detail, and explanation generation all stay exactly where they already lived). **Independent
  validation is now wired into the workflow at the application-service boundary**: the gate is
  unconditional (`validate_schedule_or_raise` is always called, always before explanations, always
  before a result can be constructed) -- no `GenerateScheduleResult`/`SimulationResult` can exist
  for a schedule that failed independent validation. This satisfies the carried-forward requirement
  from the independent-validator stage precisely at the boundary that now exists; it does not yet
  mean an invalid schedule "cannot proceed to approval, persistence, export" in the literal sense,
  since none of those exist yet -- that remains correctly scoped to future stages once they exist,
  and this stage's own new unchecked item below tracks it. One shared `ScheduleCommand` serves both
  capabilities (their input data is identical); `GenerateScheduleResult` and `SimulationResult`
  remain distinct public types sharing a private base, so a simulation can never be mistaken for an
  operationally generated proposal by construction -- both currently execute the identical pipeline,
  since no persistence/execution layer exists yet for them to diverge on. `TravelTimeProvider` is
  injected via an explicit function parameter; no concrete provider (including
  `GoogleRoutesTravelTimeProvider`) is ever constructed inside `dispatch_api.services` -- provider
  composition is deferred to a future bootstrap/API layer. Two SHA-256 content-identity fingerprints
  were added (`compute_input_fingerprint`, `compute_proposal_fingerprint`), each carrying an
  explicit `FINGERPRINT_SCHEMA_VERSION` ("v1") in their preimage, with the proposal fingerprint also
  binding a stable `OBJECTIVE_SET_IDENTIFIER` ("dispatch-scheduling-so1-so2-v1"); both are
  explicitly documented as content-identity digests only -- **not** a signature, tamper evidence,
  authentication, or a claim of complete external "data version" (no routing snapshot, provider
  cache, or vendor provenance binding exists yet; see the new unchecked item below and
  `docs/PROJECT_DECISIONS.md`'s "Application services" section). No idempotency keys were added --
  neither function writes anything, so both are already idempotent by construction; real
  idempotency is deferred to the future persistence/API stage. No general public contract-version
  field was added to the command/result types; only the fingerprint format itself is explicitly
  versioned. Direct `optimizer.schedule()` calls remain allowed in optimizer unit tests, benchmarks,
  and other internal deterministic-core testing -- never in a future product-facing caller, which
  must use `dispatch_api.services` instead (see the new unchecked item below for when the first such
  caller is built). 26 new tests pass (validation-gate ordering, forced-failure propagation with the
  correct typed error and `correlation_id`, fingerprint stability/sensitivity/schema-participation,
  simulation repeatability, and integration against `tiny`/`normal`/`wheelchair_heavy`/`impossible`);
  the full backend suite is green (284 passed, 9 deselected); no pre-existing production bugs were
  discovered during this stage.
- Simulation closeout is accepted on this basis:
  `dispatch_api.services.compare_proposals(baseline, candidate) -> ProposalComparison` adds
  deterministic proposal comparison, the remaining scope of this stage after the already-complete
  side-effect-free dry-run (`simulate_schedule`, from the application-services stage). It is pure,
  deterministic, and side-effect-free -- never calls the optimizer, never re-runs independent
  validation (it defensively rejects only a retained `validation.valid is False`, structurally
  unreachable through normal typed usage), never mutates either input, and never recomputes or
  regenerates a fingerprint. It accepts `GenerateScheduleResult | SimulationResult` for either
  argument and is independent of `simulate_schedule`/`generate_schedule` -- no combined
  `simulate_and_compare` convenience service was added; callers compose the two themselves. Factual
  metric deltas (`scheduled_count`, `unscheduled_count`, `total_trip_count`, `coverage_percent`,
  `total_appointment_lateness_seconds`, `max_appointment_lateness_seconds`, `late_trip_count`,
  `vehicles_used_count`, `drivers_used_count`, `total_assignment_elapsed_seconds`) and typed,
  deterministic assignment/exception change facts are always computed and returned, even for
  proposals built from different underlying request content -- only objective (SO1/SO2) preference
  is withheld. Preference is computed only when `ProposalCompatibility.
  comparable_for_objective_preference` is true (same `input_fingerprint`, `objective_set`,
  `operating_day`, and fingerprint-schema semantics, all four); any mismatch returns
  `ProposalPreference.NOT_COMPARABLE` with typed `ComparisonCompatibilityCode` reasons -- a
  different-input comparison is never described as an SO1/SO2 win. When comparable, SO1
  (`scheduled_count`, higher preferred) decides first; SO2 (`total_appointment_lateness_seconds`,
  lower preferred) is consulted only on an exact SO1 tie; no other metric ever breaks the tie, and
  no SO3 is introduced. `total_assignment_elapsed_seconds` is honestly labelled as possibly
  including dwell/service time and must never be described as travel time, driving time, loaded
  kilometres/time, or deadhead -- no distance, deadhead, fleet-utilization, overtime, cost, or
  emissions metric was added, since none is truthfully computable from retained result data.
  `COMPARISON_SCHEMA_VERSION = "v1"` is recorded on every `ProposalComparison`, alongside
  baseline/candidate `input_fingerprint`, `proposal_fingerprint`, `objective_set`, and
  `correlation_id`, all copied verbatim -- `compare_proposals` mints no new correlation ID for the
  comparison call itself. No natural-language or LLM-generated comparison summary was added; turning
  these facts into a sentence a human or agent reads remains future presentation/agent-layer work.
  27 new comparison tests pass; the full backend suite is green (313 passed, 9 deselected); `ruff
  format --check`/`ruff check`/`mypy` are all clean. No production comparison bug was found; one
  test-authoring mistake (an incorrect `vehicles_used_count_delta` assertion in a same-vehicle-count
  scenario) was caught and corrected during verification, and one recurrence of the
  already-documented macOS/uv `.pth` hidden-flag environment quirk was resolved the documented way
  (`chflags nohidden`) -- neither is a product defect.
- API closeout is accepted on this basis: `dispatch_api.api` (`docs/specs/scheduling-api.md`) exposes
  four endpoints -- `POST /v1/schedules/generate`, `/simulate`, `/compare`, `GET /healthz` -- over the
  already-approved `dispatch_api.services` layer. Every route handler calls exactly one
  `dispatch_api.services.*` function (or, for `/healthz`, nothing); no handler imports
  `dispatch_api.optimizer` or calls `independent_validator.validate_schedule*`/
  `explanations.explain_result` directly, enforced by a static architecture-tripwire test -- this is
  the concrete enforcement the application-services stage's own spec (section 12, decision D10)
  deferred to "the first API/CLI stage." `/v1` path versioning is the HTTP contract version only,
  independent of `FINGERPRINT_SCHEMA_VERSION`/`COMPARISON_SCHEMA_VERSION`/`OBJECTIVE_SET_IDENTIFIER`/
  the Alembic migration revision. HTTP DTOs (Pydantic v2, `extra="forbid"`), domain models,
  application-service types, and persistence ORM models are four separate layers, never fused.
  Successful `generate`/`simulate` calls create an immutable, permanently-retained `proposals` row
  (`kind="generated"`/`"simulated"`) and return `201`; no mutable "schedule" aggregate exists yet, so
  `proposal_version` is a constant `1` this stage. `/compare` accepts only persisted `proposal_id`s
  and reconstructs both comparison inputs from the server's own canonical storage -- a
  client-submitted `SchedulingResult`/`SchedulingExplanation` payload is never trusted as proposal
  fact; comparison results are computed on demand and are not persisted (only an `audit_events` row
  records that the comparison happened). Minimum persistence, four tables only
  (`scheduling_requests`, `proposals`, `idempotency_records`, `audit_events`; PostgreSQL production,
  SQLAlchemy 2.x + Alembic, no SQLModel, no users/companies/fleet/trips CRUD tables); every payload is
  canonical JSON via a new internal `dispatch_api.services.canonical` module shared with
  `fingerprint.py` (not pickle) -- a regression test proves existing fingerprint values are
  byte-identical after that extraction. Idempotency (`Idempotency-Key` header, optional, fully
  distinct from `Correlation-ID`) is database-constraint-authoritative, never an in-memory guard: a
  conditional `UPDATE ... WHERE settled = false` decides the settlement race, verified both by a
  deterministic two-session interleaving test and against a real local PostgreSQL instance (spun up
  temporarily for verification, then torn down). 24-hour idempotency retention with lazy expiry is an
  explicit MVP operational choice, not a permanent policy. Audit: one durable `audit_events` row per
  HTTP outcome; `caller_type="http_api"`; `actor_id` is truthfully `NULL` (no authenticated caller
  identity exists yet -- see the MVP pilot gate / access-control stage for when that changes).
  Successful proposal persistence + audit + idempotency settlement commit atomically in one
  transaction; a persistence failure after a successful computation returns `500 PERSISTENCE_FAILED`,
  never `201`. Failure-observation auditing (recording that a definitive client/service error
  happened) is best-effort -- a failed audit write never turns an already-determined `422` into a
  misleading `500`. One stable, typed error envelope; no stack trace, SQL text, vendor payload,
  credential, or raw exception repr is ever exposed; a 5MB request-body cap is enforced before any
  scheduling/DB work begins. No authentication, user, or API-key scheme was invented.
  `GoogleRoutesTravelTimeProvider` composition stays at a single application-startup composition
  root, never inside a route handler; every API test injects a fake provider, so the default suite
  makes no real Google call. **Verification**: default backend suite 355 passed, 14 deselected
  (`benchmark`/`live_provider`/the new opt-in `live_db` marker); the existing opt-in `benchmark` suite
  is unaffected (8/8 passed); the opt-in `live_db`-marked PostgreSQL integration suite passed 5/5
  against a real local PostgreSQL instance (skips cleanly, never blocks default CI, when no
  `DISPATCH_TEST_POSTGRES_URL` is configured); Alembic `upgrade -> downgrade -> upgrade` verified on
  both SQLite and PostgreSQL; OpenAPI `operationId` stability and the controller-boundary tripwire are
  both directly tested; `ruff format --check`/`ruff check`/`mypy` all clean. **Implementation
  discoveries, recorded as factual notes**: (1) `starlette.middleware.base.BaseHTTPMiddleware`
  re-raises exceptions from the wrapped app in a way that bypasses `ExceptionMiddleware`'s own
  registered handlers -- the 5MB payload guard was rewritten as plain ASGI middleware instead; (2)
  SQLite's dialect drops tzinfo through `DateTime(timezone=True)` on read -- a small
  `_as_aware_utc` normalizer in the repository layer restores it consistently and is a no-op on
  PostgreSQL, which round-trips it correctly; (3) real PostgreSQL testing caught an invalid test
  assumption SQLite's default-off foreign-key enforcement had hidden (an idempotency-settlement test
  referenced a `proposal_id` with no matching `proposals` row) -- fixed in both the SQLite and
  PostgreSQL test versions to match the real code path; (4) the controller-boundary tripwire was
  refined mid-implementation to prohibit calling the core's orchestration entry points while still
  allowing legitimate shared type imports (`ValidationResult`, `SchedulingExplanation`, etc. --
  `dispatch_api.services.types` itself imports the same types for its own field annotations); (5) no
  bugs were found in any previously-closed stage. **Explicitly not yet true, stated precisely, not
  glossed over**: no authenticated caller identity exists -- `actor_id` must eventually stop being
  `NULL` before real multi-user operational use, which requires the `access-control` stage; the
  PostgreSQL production database used here is verified reachable and correct in a temporary local
  instance only -- an actual deployed/configured production PostgreSQL remains a separate deployment
  concern, not established by this stage's tests; approval-binding to an exact proposal/input/
  external-data version remains exactly as specified and unbuilt (see the still-unchecked master
  checklist item under "Existing-system connectors and human operator workflow"); every future
  product-facing caller (CSV import, frontend, agent/MCP adapters) must continue to call
  `dispatch_api.services` rather than bypass it, per the durable `app-services-direct-optimizer-call-
  policy` decision and `docs/ARCHITECTURE.md`'s non-negotiable boundaries -- unchanged by this stage.
- Database closeout is accepted on this basis: the `api` stage had already delivered this stage's
  independently actionable core persistence -- PostgreSQL as the production database, SQLAlchemy
  2.x, Alembic migrations, the `scheduling_requests`/`proposals`/`idempotency_records`/
  `audit_events` tables, immutable proposal persistence, atomic proposal+audit+idempotency
  transaction semantics, and PostgreSQL integration coverage (see the api closeout above and
  `docs/PROJECT_DECISIONS.md`'s "Scheduling API" section). The `database` stage's own
  independently actionable work was therefore narrow: fix and permanently prove what the `api`
  stage already committed to, discovered by a dedicated stage-gap analysis
  (`docs/specs/database-persistence-completion.md`), not add a new capability. Three items,
  all delivered:
  (1) **Idempotency-expiry reclaim bug, fixed.** `claim_idempotency_key` previously fell through
  to an `INSERT` against a still-existing expired primary key when a key's `expires_at` had
  elapsed, raising `IntegrityError` on every attempt and recursing into the identical state until
  Python's recursion limit produced a `RecursionError`, surfaced to the caller as `500
  INTERNAL_ERROR` instead of the approved contract ("after expiry, a reused key is treated as
  brand new"). Replaced with a non-recursive, three-branch state machine (no existing row / found
  unexpired / found expired) where an expired row is atomically reclaimed via a conditional
  `UPDATE ... WHERE idempotency_key = ? AND endpoint = ? AND expires_at <= ?`, mirroring
  `settle_idempotency_key`'s own existing conditional-UPDATE-plus-rowcount pattern exactly; a
  losing concurrent reclaim re-reads authoritative DB state once, never recursively.
  (2) **Permanent Alembic migration regression coverage, added.** `apps/api/tests/api/
  test_migrations.py` (the file the original `scheduling-api` spec's file plan named but never
  created) now verifies `upgrade head -> downgrade -1 -> upgrade head` against a throwaway SQLite
  database, asserting actual head-revision and table-existence state at each step, not just "no
  exception raised" -- replacing reliance on manual-only verification. The existing opt-in
  PostgreSQL `live_db` migration coverage is unchanged and was re-run successfully.
  (3) **Scheduling-request dedup, directly proven.** New HTTP-level and repository-level
  two-session tests confirm the already-promised guarantee ("identical input fingerprints may
  share immutable scheduling_request rows") directly -- two `/generate` calls with byte-identical
  content produce exactly one `scheduling_requests` row and two distinct `proposals` rows, both
  referencing the same `input_fingerprint`. No new dedup mechanism was introduced; the existing
  `SAVEPOINT` + primary-key-uniqueness design, already correct, is reused unchanged.
  This closeout is based on repository reality, not aspiration: it does **not** imply that
  approval persistence, execution persistence, authenticated actor/caller identity, or persisted
  routing/external-data snapshots exist -- none were added, and the master checklist's one
  remaining unchecked item in "API, persistence, and auditability" (approval/execution audit
  facts and IDs) stays unchecked, correctly deferred to `approval-workflow`. One implementation
  detail discovered while delivering the fix, not a new product capability: SQLAlchemy's default
  `synchronize_session="evaluate"` mode re-evaluates a bulk `UPDATE`'s `WHERE` clause in Python
  against session-tracked objects, which hit the same naive-vs-aware datetime mismatch this
  file's existing `_as_aware_utc` helper already works around for reads (SQLite's dialect does
  not round-trip `tzinfo`) -- fixed with `execution_options={"synchronize_session": False}` on
  that one statement; the real SQL-level comparison, executed by the database engine against
  actual column values, was never affected, and every caller already re-reads fresh state
  immediately afterward. **Verification**: full backend suite 363 passed (up from 355, the 8 new
  tests), 14 deselected (unchanged); the existing opt-in `benchmark` suite unaffected (8/8
  passed); the opt-in `live_db`-marked PostgreSQL suite passed 5/5 against a real local
  PostgreSQL 17 instance (spun up temporarily for verification, then torn down), and the reclaim
  fix itself was additionally manually verified directly against that same instance;
  `ruff format --check`/`ruff check`/`mypy` (83 source files) all clean. No bug was found in any
  other, previously-closed stage.
- CSV-import closeout is accepted on this basis: `dispatch_api.connectors.csv.import_csv_bundle`
  (`docs/specs/csv-import.md`) is the first inbound connector -- a pure adapter, never calling
  `dispatch_api.optimizer` or `dispatch_api.services` (enforced by a static tripwire test), mapping
  a fixed-schema CSV bundle (required `metadata.csv`/`trips.csv`/`vehicles.csv`/`drivers.csv`/
  `pairings.csv`, optional `vehicle_type_compatibility.csv`) into the existing, unmodified
  `SchedulingRequest`. A two-pass design (structural, then canonical) accumulates every row-level
  and import-level error it can find before failing; a structural pass that finds any error skips
  the canonical pass entirely, and a canonical pass runs the existing, unmodified
  `validate_scheduling_request()` with zero duplicated IV1-IV9 logic, mapping each violation back to
  its exact source row via an internal id-to-provenance table. All-or-nothing: no
  `SchedulingRequest` is ever returned when any row or canonical error exists, and no bad row is
  ever silently dropped in favor of scheduling the remainder. CSV source IDs are used directly as
  canonical `TripId`/`VehicleId`/`DriverId`, explicitly scoped to the imported bundle only -- never
  claimed globally unique across operators, imports, or days. The connector returns typed
  `ImportProvenance`/`RowProvenance` (source filenames, row numbers, source entity IDs, per-file
  SHA-256 hashes, a deterministic bundle fingerprint, and an `import_id`/`imported_at` pair) on
  every result, satisfying "preserve external source IDs and import provenance" **at the connector
  boundary** -- this closeout does **not** claim durable database persistence of that provenance
  exists; no caller (HTTP, UI, or otherwise) is wired up yet to persist it, and none was added this
  stage. See `docs/PROJECT_DECISIONS.md`'s "CSV import connector" section for the complete settled
  design, including the datetime/coordinate/duplicate/reference rules, the compatibility-file
  directionality contract, and the two implementation-time findings (neither a product defect).
  **Verification**: 36 new connector tests pass, covering all 32 approved test requirements; the
  full backend suite is green (399 passed, 14 deselected, unchanged tier composition); the existing
  opt-in `benchmark` suite is unaffected (8/8 passed); `ruff format --check`/`ruff check`/`mypy` are
  all clean across 91 source files; no bug was found in any other, previously-closed stage.
- Frontend closeout is accepted on this basis: `apps/web` (Next.js 16, App Router, TypeScript,
  client-rendered) is a single-page (`/`) operator workspace built entirely on the existing,
  unmodified `dispatch_api.api` contracts -- import CSV, review validity, generate or simulate,
  inspect the schedule and unscheduled-trip explanations, re-import a modified CSV bundle, simulate
  again, and compare any two held proposals. No route-per-step navigation and no proposal
  history/retrieval UI -- workspace state is fully ephemeral React state, with no
  localStorage/sessionStorage mirror of any operational or scheduling data; a browser refresh
  returns to the empty starting state, by design, not by omission. The one backend addition is
  `POST /v1/imports/csv` (`operation_id="importCsvV1"`), a thin adapter over the already-approved
  `import_csv_bundle()` that reproduces no CSV validation itself: connector-decided outcomes
  (valid or malformed data alike) always return `200` with a typed `CsvImportResponseDTO`; only a
  genuinely malformed HTTP request (`422`), a request-size violation (`413`), or a real internal
  defect (`500`) uses a non-200 status. `PayloadSizeLimitMiddleware` is now path-aware: every
  existing `/v1/schedules/*` route keeps its original, byte-for-byte unchanged 5MB limit; only
  `/v1/imports/csv` gets a new, separate ~32 MiB limit (6 connector-valid 5MB files plus multipart
  overhead margin) -- global request-size protection was narrowed to one route, never removed.
  TypeScript types are generated deterministically from the backend's real OpenAPI schema
  (`openapi-typescript` against a committed static `apps/api/openapi.json` export, no live server
  required); one hand-written thin `fetch` client is the sole HTTP boundary every UI component
  uses. A measured, narrow scale mismatch is recorded, not silently resolved: a connector-valid
  bundle at its own theoretical maximum (5,000 trips, 5,000 vehicles, and 5,000 drivers
  simultaneously) produces a `SchedulingRequest` JSON body of ~5.08MB, marginally over the
  *unwidened* `/generate`/`/simulate` 5MB limit -- every realistic tested scale (up to 500
  trips/50 vehicles/50 drivers, ~0.28MB, roughly 18x under the limit) has no mismatch at all, and
  that theoretical connector maximum is explicitly not a supported or claimed scheduling scale (see
  the new unchecked scale-contract item below and `docs/PROJECT_DECISIONS.md`'s "Operator frontend"
  section). Neither existing scheduling-API limit was widened to accommodate it. **Verification**:
  35/35 frontend tests pass (Vitest/React Testing Library/jest-axe, across 10 files, including
  static tripwires that the hand-written client is the only `fetch()` call site, that no
  Google/provider code exists in the browser bundle, and that no `dangerouslySetInnerHTML` is used
  anywhere); `tsc --noEmit`, `eslint`, and `next build` are all clean; the full backend suite is
  green (410 passed, 14 deselected, up from 399); the existing opt-in `benchmark` suite is
  unaffected (8/8 passed); `ruff format --check`/`ruff check`/`mypy` are all clean across 95 source
  files. The Next.js dev-server rewrite proxy was verified live against a real running FastAPI
  backend (real `/healthz` and a real multipart CSV import, both correctly forwarded); a real
  browser `/generate` call against the live Google Routes provider was **not** performed (no
  authorized API key available, unchanged from the travel-provider stage) -- this is not described
  as live end-to-end verification; the `/generate`/`/simulate` round-trip is instead proven
  hermetically with the existing fake travel-time provider. No scheduling/core business-rule bug
  was found; `python-multipart` was added as a new backend dependency (required by FastAPI for any
  file-upload endpoint) and ESLint was pinned to 9.39.5, not the newly released 10.x, because
  `eslint-plugin-react` (pulled in transitively by `eslint-config-next`) declares a hard peer cap of
  `eslint <9.8` and does not yet run under ESLint 10 in the verified environment -- a current
  upstream ecosystem gap, not a Dispatch Systems defect.
- No persistence beyond the database stage's own four tables, production connector, UI, approval
  store, or agent/MCP surface exists. The csv-import connector and the frontend's one new endpoint
  add no schema change of their own.
- Manual-overrides closeout is accepted on this basis: `dispatch_api.overrides.apply_manual_
  overrides(baseline, changes) -> OverrideApplicationResult` is a pure, non-raising, no-I/O function
  covering exactly the nine approved change types (trip pickup window, trip dropoff window, trip
  appointment time, trip required vehicle type, trip passenger count, trip wheelchair passenger
  count, trip exclusion, vehicle availability window, driver shift) -- forced driver/vehicle
  assignment, locked assignment, exact-pickup-time locks, location editing, pairing-level overrides,
  new-trip creation, and any new hard constraint/objective remain explicitly unsupported
  (`422 OVERRIDE_UNSUPPORTED`). A structural pass (target existence, intra-command conflicts) never
  duplicates IV1-IV9; any structural error means no partial application (`derived_request is None`).
  Trip exclusion removes the trip only from the derived candidate request -- no `active`/`excluded`
  field was added to the canonical `Trip` model, and a dangling relationship left behind (e.g. a
  `return_trip_id` reference) is caught by the existing, unmodified `validate_scheduling_request()`
  downstream, never silently repaired. `POST /v1/schedules/{proposal_id}/overrides/simulate`
  reconstructs the trusted baseline `SchedulingRequest` from the server's own persisted canonical
  JSON (a new `scheduling_request_from_json()` reconstructor, proven lossless by a round-trip
  regression test: `scheduling_request_from_json(canonicalize(x)) == x`) -- never from client input
  -- requires the request body's `baseline_proposal_fingerprint` to match the stored proposal's
  identity (`409 BASELINE_PROPOSAL_MISMATCH` on mismatch), applies the override, and re-simulates via
  the existing, unmodified `simulate_schedule()` (never `generate_schedule()` -- an override is
  always exploratory, result stays labelled "Simulation -- not executed"). A successful override
  atomically persists the new simulation proposal, a `manual_overrides` trace row (baseline identity,
  resulting simulation proposal identity, canonical override command, optional reason, correlation
  ID), and a `manual_override_simulated` `audit_events` row; a rejected attempt persists no
  `manual_overrides` row, only a best-effort `manual_override_failed` audit row (the smallest
  truthful traceability model -- narrower than the originally drafted spec, which would have traced
  every attempt). The original baseline proposal and its input row are never mutated -- directly
  regression-tested. `Idempotency-Key` is **required** on this endpoint (modified from the draft
  spec's "stay optional" recommendation, since a retry without one could otherwise create a second
  durable trace and a second simulation proposal for one operator action); same key + same canonical
  command replays the stored response with no duplicate row, same key + a different command returns
  `409 IDEMPOTENCY_KEY_CONFLICT`, using the existing database-authoritative idempotency mechanism
  unchanged. `audit_events`' schema is unchanged; `actor_id` stays `NULL`. Comparison against the
  baseline stays the existing, separate `/compare` call the frontend makes itself -- no inline
  comparison, no new comparison logic; because the derived request's content differs from the
  baseline, `compare_proposals` correctly returns `NOT_COMPARABLE` for objective preference while
  still returning factual metric/assignment/exception deltas, proven by a live HTTP test, not just
  asserted. `apps/web` adds a small "Simulate change" form (typed target selection from the
  frontend's own known `SchedulingRequestDTO`, optional reason, a client-generated idempotency key
  stable across retries of an unchanged command) next to the inspected proposal -- no spreadsheet
  grid, no drag/drop; a successful submission reuses the existing "Simulation -- not executed" badge
  and automatically triggers the existing, unmodified `ComparisonView`. **Verification**: 24 pure
  `apply_manual_overrides` tests and 21 HTTP integration tests pass; full backend suite 455 passed,
  20 deselected (`benchmark`/`live_provider`/`live_db`); `ruff format --check`/`ruff check`/`mypy`
  all clean across 102 source files; 40/40 frontend tests pass across 11 files; ESLint/`tsc
  --noEmit`/`next build` all clean. **PostgreSQL verification, run specifically before this
  closeout**: against a real temporary local PostgreSQL 17 instance, 11/11 opt-in `live_db` tests
  pass (5 pre-existing + 6 new manual-overrides-specific), proving the `0001` -> `0002` ->
  downgrade -> `0002` migration cycle, real foreign-key enforcement on `manual_overrides` (both FKs
  to `proposals`, which SQLite's default-off FK enforcement cannot prove), atomic four-row
  persistence (simulation proposal + `manual_overrides` row + audit event + settled idempotency
  record) on a successful override, idempotency replay/conflict behavior, and a forced
  mid-persistence failure rolling back with no orphan proposal or `manual_overrides` row (the
  idempotency claim itself correctly remains unsettled, allowing a clean retry). **Benchmark status,
  stated precisely, not glossed over**: the existing opt-in large-tier (60-trip) benchmark is
  flaky in this environment -- two separate runs each failed a different test at the existing
  solve-time/`OPTIMAL` ceiling (one a timing miss, one a non-`OPTIMAL` CP-SAT status on the same
  60-trip case); this stage changed zero lines of `optimizer.py`, `constraints.py`, `travel.py`, or
  any `sample_data`/`sample-data` file (confirmed by `git diff`), so this is the project's
  already-documented steep/non-linear solver-scaling and machine-load sensitivity at this tier
  (`docs/PROJECT_DECISIONS.md`'s sample-data-stress-sizing/travel-provider-rate-scale decisions), not
  a manual-overrides regression. This is **not** described as "8/8 benchmark tests passed" -- it
  was not run to a clean pass this stage. Small/medium benchmark tiers and both deterministic-
  generation checks were run and pass, confirming ordinary optimizer functionality is otherwise
  intact. No live-browser click-through was performed (no Chrome extension connection available in
  this environment); the live Next.js rewrite proxy was smoke-tested against a real running FastAPI
  backend (`/healthz` and a real CSV import, both correctly forwarded), and `/generate` was not
  exercised live for the same pre-existing reason recorded at the travel-provider/frontend stages (no
  authorized `DISPATCH_GOOGLE_ROUTES_API_KEY`) -- the pre-existing live-provider MVP-pilot-gate
  requirement remains unchecked, unchanged by this stage. No bug was found in any other,
  previously-closed stage.
- Approval-workflow closeout is accepted on this basis: `dispatch_api.services.approval` adds
  `approve_proposal()`/`check_proposal_approval()`/`require_exact_proposal_approval()`, binding
  explicit human approval to one exact, immutable, already-computed proposal --
  `proposal_id` + `proposal_version` + `proposal_fingerprint` + `input_fingerprint`. **This closes
  "exact proposal approval" only, never "operational/execution readiness"** -- every function's own
  docstring, this closeout, and `docs/PROJECT_DECISIONS.md`'s "Approval workflow" section state the
  distinction explicitly: approval does not prove routing conditions remain current, that the
  original `TravelEstimate` inputs are still applicable, that live operational data has not
  changed, or that a proposal is safe to write back anywhere -- no such capability exists yet (see
  the still-unchecked routing/external-data-freshness item below, carried forward unchanged in
  substance from before this stage). `approve_proposal()` compares only caller-supplied expected
  `proposal_fingerprint`/`input_fingerprint` against the canonical persisted `ProposalRow` -- it
  never recomputes the proposal, never trusts client-submitted schedule data, never reruns
  optimization or simulation, and never derives proposal identity from frontend state. `POST
  /v1/schedules/{proposal_id}/approve` requires both expected fingerprints, requires
  `Idempotency-Key` (a dedicated `422 IDEMPOTENCY_KEY_REQUIRED`, not the generic schema-error
  code), and allows at most one approval per proposal (`approvals.proposal_id UNIQUE`, database-
  authoritative, `409 PROPOSAL_ALREADY_APPROVED` on a second deliberate attempt -- no
  multi-approver/quorum semantics exist). A successful approval atomically commits the `approvals`
  row, a `proposal_approved` audit event, and idempotency settlement together; any persistence
  failure rolls back with no orphan approval row and no falsely-settled idempotency state. Both
  `kind="generated"` and `kind="simulated"` proposals may be approved; approval never changes
  `kind` -- a simulated-and-approved proposal still shows "Simulation — not executed" alongside
  "Approved." Approval is an immutable historical fact scoped to exactly one proposal, never
  mutated or deleted, and never carries forward: a new `/generate`/`/simulate` call, a manual
  override's resulting simulation, and a CSV-re-import-driven regeneration each mint a fresh
  `proposal_id` with no approval of their own by construction -- directly regression-tested, not
  merely asserted -- so this closeout satisfies both "require explicit human approval for the exact
  proposal and data version" and "invalidate approval when a proposal or relevant source data
  changes" in the master checklist below (the second is satisfied structurally -- there is no
  revoke/mutation mechanism because a changed proposal never had an approval to invalidate in the
  first place). `audit_events`' existing schema is unchanged; no fake actor identity was
  introduced -- `actor_id` stays `NULL` on every `approvals` row, since no authentication exists
  yet. `apps/web` adds a deliberate two-step "Approve this proposal" confirmation (exact
  `proposal_id`, kind, and abbreviated proposal/input fingerprints shown before submitting) with a
  client-generated idempotency key; no "Executed"/"Dispatched"/"Live"/"Sent" language exists
  anywhere, and no automatic approval is triggered by generation, simulation, comparison, manual
  override, or CSV import. **Verification**: 13 pure approval tests and 19 HTTP integration tests
  pass; full backend suite 487 passed, 29 deselected (`benchmark`/`live_provider`/`live_db`); `ruff
  format --check`/`ruff check`/`mypy` all clean across 109 source files; 47/47 frontend tests pass
  across 12 files; ESLint/`tsc --noEmit`/`next build` all clean. **PostgreSQL verification, run
  specifically before this closeout**: against a real temporary local PostgreSQL 17 instance,
  20/20 opt-in `live_db` tests pass (9 new approval tests + 6 manual-overrides + 5 pre-existing),
  proving the `0002` -> `0003` -> `0002` -> `0003` migration cycle, real foreign-key and
  `UNIQUE`-constraint enforcement on `approvals` (both unprovable on SQLite's default-off FK
  enforcement/untested-constraint path), atomic four-part persistence on a successful approval,
  idempotency replay/conflict behavior, a duplicate-approval conflict against real persisted
  PostgreSQL data, and a forced mid-persistence failure rolling back with no orphan row.
  **Migration-test maintenance, not a manual-overrides regression**: an existing
  `test_manual_overrides_postgres.py` test assumed the Alembic head was still `0002`; adding `0003`
  correctly invalidated that assumption (its `downgrade(-1)` no longer reached "no
  `manual_overrides`" -- it now lands on `0002`, which still correctly has it). Fixed by targeting
  the exact `0001<->0002` transition by explicit revision id rather than relying on `head`/`-1`,
  insulating the test from however many later migrations exist -- ordinary test maintenance caused
  by normal migration-chain growth, not a defect in any previously-closed stage's own product code.
  **Benchmark status, stated precisely**: this stage introduced no optimizer/constraint/travel
  changes and the benchmark suite was not run this stage -- no benchmark claim is made, and none
  should be inferred from the prior manual-overrides stage's own recorded flakiness. **Routing/
  external-data gap, restated precisely, not solved here**: current approval binds the exact
  persisted proposal, its exact `proposal_fingerprint`, and its exact `input_fingerprint`/
  `SchedulingRequest` identity. It does **not** bind any `TravelEstimate` snapshot, provider-cache
  state, provider response provenance, or current routing freshness -- `proposal_fingerprint`
  identifies the computed schedule, not the external routing inputs that produced it, and identical
  `SchedulingRequest` content could still produce a different proposal later if travel estimates
  change. This is known and intentionally deferred, not overlooked -- see the still-unchecked
  checklist item immediately below, which this stage does not close. No live-browser click-through
  was performed (same pre-existing environment reason as the manual-overrides stage); the
  `/generate`/`/simulate`/`/approve` round trip is proven hermetically via the full backend/frontend
  test suites instead. No bug was found in any other, previously-closed stage.
- Exports closeout is accepted on this basis: `dispatch_api.services.exports`
  (`build_approved_schedule_export()`/`build_exception_report_export()`/`build_export_manifest()`,
  pure, no I/O, no optimizer/re-simulation/re-approval call) plus `exports_csv`/`exports_zip`
  (deterministic CSV/ZIP serialization) produce one deterministic ZIP bundle -- `schedule.csv`,
  `exceptions.csv`, `manifest.json`, always in that exact order, never independent per-file
  downloads -- from an exact, already-approved proposal. **The export boundary is exactly**:
  exact persisted proposal + exact persisted approval + exact proposal/input fingerprints ->
  deterministic export artifact. `POST /v1/schedules/{proposal_id}/exports` requires both
  `expected_proposal_fingerprint` and `expected_input_fingerprint` to match the canonical
  persisted proposal (`409 PROPOSAL_FINGERPRINT_MISMATCH`/`INPUT_FINGERPRINT_MISMATCH` on
  mismatch, reusing `/approve`'s own error codes verbatim), then loads the exact persisted
  approval and calls `require_exact_proposal_approval()` before building anything -- an
  unapproved proposal cannot export (`409 PROPOSAL_NOT_APPROVED`); frontend approval-state
  gating is UX convenience only, the backend gate is authoritative regardless of frontend
  staleness. **This closes "export an exact approved proposal" only, never "operational/
  execution readiness"** -- the manifest explicitly carries `routing_snapshot_bound: false` and
  `operational_readiness: false` plus a factual caveat ("Current routing conditions have not been
  independently revalidated for execution"), and this closeout does not imply the export is
  execution-ready, dispatch-ready, synchronized, or proof that external routing conditions remain
  unchanged. A human-downloaded, human-reviewed file is not autonomous consequential
  execution/write-back in CLAUDE.md's sense, so the still-open routing-snapshot/external-data-
  freshness requirement (master checklist, below) does not block this stage -- it remains
  correctly unchecked and is **not** closed here. Both `kind="generated"` and `kind="simulated"`
  proposals may be exported once approved; export never changes `kind` -- an approved-and-exported
  simulation still shows "Simulation -- not executed" in the manifest and the UI, never relabelled
  as generated. `Idempotency-Key` is **required** (matching `/approve`/`/overrides/simulate`'s
  precedent, since export now persists a durable record and a success audit event): same key +
  identical command **regenerates** byte-identical bytes from the persisted `exports` row's own
  `generated_at` (never `datetime.now()` on replay) rather than storing binary content in the
  idempotency table, with no duplicate `exports` row and no duplicate success audit event; same
  key + a different command returns `409 IDEMPOTENCY_KEY_CONFLICT`; a missing key returns `422
  IDEMPOTENCY_KEY_REQUIRED`. A new `exports` table (migration `0004`) records
  `export_id`/`proposal_id`/`approval_id`/`export_type`/`export_schema_version`/`generated_at`/
  `correlation_id`/`content_sha256`/`outcome` only -- no file bytes are persisted anywhere, no
  object storage; the artifact is regenerated deterministically on demand. `content_sha256` is a
  SHA-256 of the exact final ZIP bytes -- content-identity only, never a signature, authentication,
  or tamper-proof provenance. Formula-injection mitigation (deferred from the `csv-import` stage)
  is implemented at the export/rendering boundary only: a string-typed CSV cell whose first
  character is `=`/`+`/`-`/`@` is prefixed with a leading apostrophe in the rendered bytes only,
  canonical persisted data is never mutated, and typed numeric fields (latitude/longitude/
  lateness) are never escaped regardless of sign. Both CSVs use UTF-8 with a BOM for Excel
  compatibility. A contract-only `ApprovedScheduleWritebackPort` Protocol
  (`dispatch_api/connectors/outbound.py`) satisfies the master checklist's "define, but do not yet
  connect, a guarded outbound connector port" item: it structurally requires an already-gated
  approved artifact (`proposal_id`/`approval_id`/`export_id`/`content_sha256`/the already-built
  typed export rows, never a raw `SchedulingResult`), has zero concrete implementations and zero
  production callers -- proven by a static AST tripwire, not just asserted -- and calls nothing
  itself (no optimizer, no approval service, no Google Routes). No external system mutation exists
  or is implied. **Verification**: 40 new export-related tests pass (22 pure builder/serialization,
  16 HTTP integration, 2 outbound-port-no-connection); full backend suite 527 passed, 37 deselected
  (`benchmark`/`live_provider`/`live_db`, up from 29 deselected -- 8 new opt-in `live_db` tests);
  `ruff format --check`/`ruff check`/`mypy` all clean across 120 source files; 52/52 frontend tests
  pass (up from 47/47); ESLint/`tsc --noEmit`/`next build` all clean. **PostgreSQL verification,
  run specifically before this closeout**: against a real temporary local PostgreSQL 17 instance,
  28/28 opt-in `live_db` tests pass (8 new exports tests + 20 pre-existing), proving the `0003` ->
  `0004` -> `0003` -> `0004` migration cycle, real foreign-key enforcement on both `exports` FKs
  (`proposal_id`, `approval_id`), atomic persistence, an exact `content_sha256` match against the
  actually-downloaded bytes, idempotency replay/conflict behavior, a forced mid-persistence failure
  rolling back with no orphan row, and the approved-only gate, all against real persisted
  PostgreSQL data. **A real determinism bug found and fixed during this stage, not a scheduling-core
  regression**: a regenerated (idempotent-replay) export was not byte-identical across SQLite and
  PostgreSQL, because a persisted timezone-aware timestamp round-trips differently on each --
  SQLite drops `tzinfo` entirely on read (this codebase's own already-documented limitation), while
  PostgreSQL preserves an aware timestamp but may report it in the connection's session timezone
  rather than UTC (same absolute instant, different wall-clock components) -- both silently broke
  the byte-identical-replay guarantee when only a tag-as-UTC normalization (correct for the SQLite
  case alone) was applied. Fixed by converting to canonical UTC (`astimezone(UTC)`) for the
  already-aware case, not merely tagging it; proven by a determinism test asserting identical bytes
  across repeated builds and directly exercised against real PostgreSQL. **Migration-test
  maintenance, not an exports-stage or approval-stage regression**: adding migration `0004` exposed
  the same class of pre-existing `head`/`-1`-relative-targeting assumption in
  `test_approval_postgres.py`'s own migration test that `0003` previously exposed in
  `test_manual_overrides_postgres.py`'s -- fixed the same established way, by targeting explicit
  revision ids (`0003`/`0002`/`0003`) instead of `head`/`-1`, insulating the test from however many
  later migrations exist. **Benchmark status, stated precisely**: this stage introduced no
  optimizer/constraint/travel/validator/explanation changes and the benchmark suite was not run
  this stage -- no benchmark claim is made. No bug was found in any other, previously-closed stage.
- The `proposal-history` stage (`docs/specs/proposal-history.md`, decisions D1-D12) is complete.
  It exists because the 2026-09-07 live Google Routes baseline v2 (`docs/PILOT_READINESS.md`)
  showed the `pilot` dataset's proposal fingerprint moving with byte-identical code, dataset and
  provider -- Google's estimates changed -- and nothing persisted could reconstruct or re-validate
  the 2026-09-04 proposal. **Routing snapshot**: `routing_snapshots` (migration `0005`; one
  immutable row per proposal, `UNIQUE(proposal_id)`, FK to `proposals`, no change to any existing
  table) records the canonical resolved legs the deterministic core actually consumed through a
  recording wrapper around the injected provider (origin/destination coordinates, availability,
  duration, distance, unavailable reason), truthful provider identity via the additive
  `DescribedTravelTimeProvider.describe()` capability (`google-routes`/`google-routes-v1`/
  `TRAFFIC_UNAWARE` in production; the fake/sample doubles say `STRAIGHT_LINE`), `resolved_at`,
  `routing_snapshot_schema_version`, and a separately versioned `routing_snapshot_fingerprint`.
  Never keys, headers, raw responses, or labels. Written in the same transaction as the proposal
  on every creation path (`/generate`, `/simulate`, `/overrides/simulate`); a provider that cannot
  describe itself fails closed before scheduling (`500 TRAVEL_PROVIDER_UNIDENTIFIED`), conflicting
  observations discard the result (`500 ROUTING_SNAPSHOT_INCONSISTENT`), and any write failure
  rolls back proposal + snapshot + success audit row together (`500 PERSISTENCE_FAILED`).
  **Historical replay**: `dispatch_api.services.replay.replay_proposal` (service + developer CLI
  `scripts/replay_proposal.py`, no HTTP endpoint) runs the unmodified pipeline against a
  snapshot-backed provider that holds no client/config/key, re-validates the stored schedule
  independently against those same legs, compares fingerprint and metrics, and reports
  `REPRODUCED`/`DIVERGED`; pre-migration proposals return the explicit
  `ROUTING_SNAPSHOT_UNAVAILABLE` outcome and are never backfilled from current vendor data;
  corrupt rows fail closed. **Fingerprints**: `input_fingerprint` and `proposal_fingerprint`
  unchanged byte-for-byte; the new routing identity sits beside them so same-input +
  different-snapshot (provider drift) is distinguishable from same-input + same-snapshot +
  different-result (implementation change). **Retrieval**: `GET /v1/schedules/{proposal_id}`
  (persisted assignments/exceptions/explanations, derived metrics, validation invariant, approval,
  exports, override lineage, snapshot summary, audit linkage) and bounded `GET /v1/schedules`
  (`operating_day`, `limit` <= 200, `truncated`); no optimization, no provider dependency, no
  write, pinned by a static tripwire. **Not done, on purpose**: approval binding semantics
  unchanged (exports manifests keep `routing_snapshot_bound: false`), frontend history/reopen UI
  deferred to its own proposal, access control untouched (`actor_id` still `NULL`). Verification
  counts are recorded in `docs/PROJECT_DECISIONS.md`'s "Proposal history" section. **The frontend
  follow-up ("Frontend proposal history + reopen", approved separately, same spec section 12) is
  also complete**: `apps/web` regenerated its API types, added typed `listProposals`/
  `getProposal` clients, a Previous proposals card (newest-first as returned, Reopen/Current),
  `?proposal=<id>` URL addressing via the History API, a Stored proposal facts block (created,
  metrics, routing-snapshot summary or "Historical routing snapshot unavailable", lineage,
  exports), and not-found/unavailable states. Reopen is `GET` by id only; the refresh-hydration
  acceptance test proves zero generation calls; no browser storage of operational data; approval,
  export, override, and comparison flows are unchanged and work on a reopened proposal. Verified
  in a real browser against real HTTP servers with the synthetic provider (no Google call).
- The `access-control` stage (`docs/specs/access-control.md`) is complete. Anonymous, global
  data access was the primary product-safety gap once persisted proposals became reopenable, so
  this stage adds exactly: an `organizations` table and an `api_credentials` table (SHA-256
  hash of a `dsk_` bearer token, actor label, disabled state); migration `0006`, which assigns
  every pre-existing request, proposal, idempotency record and audit event to the one designated
  `legacy-development` organization (never several), re-keys `scheduling_requests` to
  `(organization_id, input_fingerprint)` and `idempotency_records` to `(organization_id,
  idempotency_key, endpoint)`, and downgrades cleanly (verified on SQLite and a live PostgreSQL
  17); one FastAPI dependency turning `Authorization: Bearer` into a typed `CallerContext`
  (organization, actor, credential) with a single uniform `401 UNAUTHENTICATED` for every failure
  mode and `WWW-Authenticate: Bearer`; organization-scoped repository reads for every route
  (list, GET by id, compare inputs, override baseline, approval/export lookups, routing snapshot,
  replay loader/CLI) where a foreign row is byte-for-byte indistinguishable from a missing one;
  caller organization and actor stamped on every write (approvals, overrides, exports, every
  audit event); organization-scoped idempotency keys; and five static tripwires (caller
  dependency on every route, no direct session access in routers, `organization_id` on every
  repository read, no organization/actor in any DTO or route parameter, router writes pass
  `caller.organization_id` literally). `scripts/bootstrap_api_credential.py` prints a new token
  exactly once; no API ever returns one; a full database dump contains no raw token. The operator
  UI authenticates through a server-side Next.js route handler (`/api/*`) that attaches a
  server-only credential -- one actor per UI deployment, truthfully a pilot mechanism, not a
  login system; the browser never sees the token. Verified by a two-organization test matrix,
  authentication failure tests, secret-handling tests, a legacy-data migration test, the opt-in
  live PostgreSQL suite, and a manual two-credential flow over real HTTP servers (evidence in
  the spec's implementation record). Deliberately not built: SSO, OAuth, SCIM, RBAC, roles,
  permission matrices, admin dashboards, passwords, invitations, billing, user-management UI,
  MFA, rate limits, credential rotation UI, audit of reads.

## Master checklist

Checkboxes represent repository reality, not aspiration. A later-stage checkbox cannot begin
without its own approved spec and the workflow approval gate.

### Foundation and deterministic scheduling

- [x] Phase 0: repository, tooling, rules, product, architecture, and workflow.
- [x] Phase 1: bounded supervisor workflow.
- [x] Phase 2: continuous epic execution with protected decisions.
- [x] Phase 3A: typed scheduling domain.
- [x] Phase 3B: deterministic input validation with structured errors.
- [x] Phase 3C: HC1-HC13, travel abstraction, and sequence evaluation.
- [x] Phase 3D Slice 1: deterministic CP-SAT solver with SO1 maximum scheduled trips.
- [x] Phase 3D Slice 2: lexicographic SO2 appointment-lateness minimization.
- [x] Wrote and approved the Phase 3D/optimization-quality spec
  (`docs/specs/phase3d-optimization-quality.md`). No SO3, no HC semantic changes, no
  agent-facing abstractions.
- [x] Benchmarked representative problem sizes (5/2, 20/4, 60/10 trips/pairings, synthetic and
  deterministic) and documented solve-time/optimality acceptance ceilings in
  `apps/api/tests/test_optimizer_benchmark.py` and `docs/ARCHITECTURE.md`'s decision log.
- [x] Phase 3D closed: the approved SO1/SO2 objective set, deterministic behavior,
  invariant-failure handling (both branches now runtime-tested), and full scheduler tests
  (151 passed, 4 benchmark tests passed explicitly) are accepted for the current MVP.

### Explainability and independent correctness

- [x] Produce typed deterministic explanation facts for every assignment and unscheduled trip
  (`dispatch_api.explanations.explain_result`, `docs/specs/explanations.md`).
- [x] Keep natural-language rendering downstream from facts; no LLM-generated reason becomes a
  source of scheduling truth. No rendering layer exists yet -- deliberately deferred to a future
  stage (see the explanations spec's section 6), not built or stubbed now.
- [x] Add clearly labelled representative synthetic datasets with internally reviewed and measured
  expected results.
- [x] Build an independent validator that does not trust solver variables or objective code
  (`dispatch_api.independent_validator`, `docs/specs/independent-validator.md`).
- [x] Provide a fail-loud independent-validation mechanism for hard-constraint or result-integrity
  violations (`validate_schedule_or_raise` / `ScheduleValidationError`).
- [x] Add the approved production travel provider behind `TravelTimeProvider`, including timeout,
  unavailable-route, caching, and provenance behavior
  (`dispatch_api.production_travel.GoogleRoutesTravelTimeProvider`,
  `docs/specs/travel-provider.md`). Mocked-transport and optimizer-regression tests only -- see the
  MVP pilot gate for the still-unchecked live-verification requirement.

### Shared product capabilities (agent-ready foundation, not an agent layer)

- [x] Define typed commands, results, and errors for validate input, generate schedule, validate
  result, and explain exception, simulate change (`dispatch_api.services` — `ScheduleCommand`,
  `GenerateScheduleResult`, `SimulationResult`, and the `ApplicationServiceError` hierarchy). No
  general public contract-version field exists (only the fingerprint format is explicitly
  versioned, `FINGERPRINT_SCHEMA_VERSION`) — see `docs/specs/application-services.md` decision D7.
- [x] Define typed commands/results for compare proposals (`dispatch_api.services.comparison_types`
  — `ProposalLike`, `ProposalComparison`, `ProposalCompatibility`, `ProposalMetrics`/
  `ProposalMetricsDelta`, `ObjectivePreferenceResult`, `AssignmentChange`, `ExceptionChange`, and
  their typed codes; see `docs/specs/simulation-comparison.md`).
- [x] Define typed commands/results for request approval (`dispatch_api.services.approval_types` —
  `ApprovalId`, `ApprovalFact`, `ApprovalMismatchCode`, `ProposalApprovalCheck`; built in the
  `approval-workflow` stage). Proves only that a human approved an exact persisted proposal —
  no typed execution-outcome command/result exists, since no execution capability exists yet.
- [x] Add small application services around those use cases (`dispatch_api.services`). Services
  orchestrate only — HC1-HC13, SO1/SO2, routing-vendor detail, and explanation generation all stay
  exactly where they already lived; no business logic moved into this layer.
- [x] Add correlation/request IDs and caller context without coupling the core to HTTP or MCP
  (`CorrelationId`, UUID4 by default, caller-overridable, propagated onto every success and error).
- [x] Add side-effect-free simulation/dry-run returning proposed changes (`schedule`) and
  validation results (`validation`) (`dispatch_api.services.simulate_schedule`). Explicit
  "assumptions"/"warnings" fields were not added as separate concepts this stage — the returned
  `explanation` carries the deterministic facts a caller needs, and no untruthful placeholder field
  was added merely to match this bullet's original wording literally.
- [x] Add proposal comparison using deterministic metrics and facts
  (`dispatch_api.services.compare_proposals`, `docs/specs/simulation-comparison.md`). Pure,
  side-effect-free, independent of `simulate_schedule`/`generate_schedule`; objective preference is
  withheld (`NOT_COMPARABLE`) unless the two proposals are fully comparable.
- [x] Prove in tests that simulation makes no product or external-system writes
  (`test_simulation_has_no_side_effects_and_is_repeatable`; structurally true regardless, since no
  persistence/write code exists anywhere in `dispatch_api.services`).
- [x] Wire independent validation into every consequential schedule-generation workflow **at the
  application-service boundary** so an invalid schedule cannot proceed past this layer
  (`dispatch_api.services.generate_schedule`/`simulate_schedule` call
  `independent_validator.validate_schedule_or_raise` unconditionally, before explanations, before
  any result can be constructed). Approval/persistence/export do not exist yet, so "cannot proceed
  to approval, persistence, export" is not yet a literal claim about those systems — it is a claim
  about this boundary, which is now the only one that exists and is fully gated.
- [x] The first real product-facing caller, `dispatch_api.api` (the `api` stage), calls
  `dispatch_api.services` rather than `dispatch_api.optimizer.schedule()` directly, with
  architecture/integration coverage that prevents an accidental bypass
  (`apps/api/tests/api/test_controller_boundary_tripwire.py`, a static AST-based check —
  `docs/specs/application-services.md` section 12, decision D10). Future callers (CSV import,
  frontend, agent/MCP adapters) must continue to satisfy this same policy when they are built.

### API, persistence, and auditability

- [x] Expose the shared services through a versioned typed scheduling API (`POST
  /v1/schedules/generate`/`simulate`/`compare`, `GET /healthz`; `dispatch_api.api`,
  `docs/specs/scheduling-api.md`).
- [x] Keep controllers thin and reject unknown/invalid fields at the boundary (Pydantic
  `extra="forbid"` request DTOs; every route handler calls exactly one `dispatch_api.services.*`
  function, enforced by a static architecture-tripwire test).
- [x] Persist canonical inputs, schedule results, explanation facts, simulations, and proposal
  versions with clear retention/migration rules (`scheduling_requests`/`proposals` tables; both
  `generate` and `simulate` outcomes persist as immutable, permanently-retained proposal rows
  distinguished by a `kind` column; canonical JSON via the new `dispatch_api.services.canonical`
  module; schema state defined exclusively by Alembic migrations, never runtime `create_all()`,
  now with a permanent `upgrade -> downgrade -> upgrade` regression test
  (`apps/api/tests/api/test_migrations.py`) replacing manual-only verification). Identical input
  fingerprints sharing one immutable `scheduling_requests` row is now directly regression-tested
  (HTTP-level and repository-level two-session), not just designed.
- [x] Record structured audit events for caller type, source IDs, schema/capability version, input
  version, and outcome for every generate/simulate/compare request (`audit_events` table, one row
  per HTTP outcome). `actor_id` is truthfully `NULL` — no authenticated caller identity exists yet —
  and no `approval`/`execution outcome` fact is recorded, since neither capability exists yet.
- [ ] Record approval and execution-outcome audit facts, and distinguish approval/execution IDs from
  request/operation IDs — the approval half is now satisfied (`proposal_approved` `audit_events`
  rows, keyed by the distinct `approval_id`, built in the `approval-workflow` stage); this item
  stays unchecked because the execution-outcome half still has no capability to audit.
- [x] Make generate/simulate retries idempotent (`Idempotency-Key` header; the database's own unique
  constraint and a conditional settlement update are the sole concurrency authority, verified on
  SQLite and a real local PostgreSQL instance) and keep request identity (`Correlation-ID`) fully
  distinct from operation identity (`Idempotency-Key`). An expired key is now correctly reclaimed
  in place via the same conditional-UPDATE-plus-rowcount authority (fixed a recursive-retry bug
  that previously crashed this path with `RecursionError`/`500`), with permanent settled-expired,
  unsettled-expired, and reclaim-race regression coverage.
- [x] Test contract versioning, invalid input, concurrency, retry, and audit-failure paths
  (`apps/api/tests/api/`: OpenAPI operation-ID stability; structural and IV1-IV9 rejection; the
  idempotency settlement race; unsettled-retry after a simulated persistence failure; best-effort
  audit-write-failure preserving the caller's original response). "Staleness" specifically means a
  proposal/approval going stale after a later change — not yet a meaningful test target, since no
  approval-workflow exists for anything to go stale against.

### Existing-system connectors and human operator workflow

- [x] Implement CSV import as the first inbound connector; map external columns to canonical typed
  models and return row-level validation errors without contaminating the core with CSV concepts
  (`dispatch_api.connectors.csv.import_csv_bundle`, `docs/specs/csv-import.md`).
- [x] Preserve external source IDs and import provenance for later reconciliation **in the
  connector's own result contract** — every `import_csv_bundle` call returns typed
  `ImportProvenance`/`RowProvenance` (source filenames, row numbers, source entity IDs, per-file
  and bundle content hashes, import identity/timestamp). This is **not** durable database
  persistence — no persisted-provenance table or upload workflow exists yet; see the new unchecked
  item immediately below.
- [ ] Durably persist connector-produced `ImportProvenance`/`RowProvenance` (or an equivalent
  lossless representation of source references) once a persistent CSV upload/import workflow is
  introduced, so that provenance is not discarded before reconciliation or downstream operational
  use. Owned by whichever future stage adds a real caller (HTTP endpoint, UI, or CLI) to
  `import_csv_bundle` — not built by the `csv-import` connector stage itself.
- [x] Add an HTTP/UI upload workflow for CSV import (`POST /v1/imports/csv`,
  `operation_id="importCsvV1"`, `dispatch_api/api/routers/imports.py`) — a thin adapter over
  `import_csv_bundle` reproducing no CSV validation itself, plus `apps/web`'s `ImportPanel` as the
  operator-facing upload UI. Connector-decided outcomes (valid or malformed data alike) always
  return `200`; only a malformed HTTP request, a request-size violation, or a real internal defect
  uses a non-200 status.
- [ ] Support XLSX or other non-CSV spreadsheet import formats, if a real operator need justifies
  it — not built in the CSV-only V1 connector.
- [ ] Globally namespace imported entity identity beyond request/bundle scope, if a future
  multi-operator reconciliation model requires it — not needed under the current, approved
  request-scoped `TripId`/`VehicleId`/`DriverId` semantics (`docs/PROJECT_DECISIONS.md`'s "CSV
  import connector" section, ID scope decision).
- [x] Mitigate CSV/XLSX formula injection at the export/rendering boundary before any approved-
  schedule export or spreadsheet re-rendering feature ships. Implemented in the `exports` stage
  (`dispatch_api.services.exports_csv`): a string-typed CSV cell whose first character is
  `=`/`+`/`-`/`@` is prefixed with a leading apostrophe in the rendered `schedule.csv`/
  `exceptions.csv` bytes only -- canonical persisted data is never mutated, and typed numeric
  fields (latitude/longitude/lateness) are never escaped regardless of sign. The CSV import
  connector still never mutates inbound values, unchanged.
- [ ] Before increasing the supported operator/import scale beyond the currently benchmarked and
  pilot-validated range, reconcile CSV connector row/file limits, scheduling API request-body
  limits, optimizer scale limits, and frontend messaging so a bundle accepted by the import
  workflow cannot subsequently fail solely because the generated `SchedulingRequest` exceeds the
  scheduling API payload ceiling. A measured, narrow mismatch exists today at the connector's own
  theoretical maximum (5,000 trips/vehicles/drivers simultaneously, ~5.08MB JSON, marginally over
  the unwidened 5MB `/generate`/`/simulate` limit); every realistic tested scale has no mismatch
  (up to 500 trips/50 vehicles/50 drivers measured at ~0.28MB, roughly 18x under the limit). That
  theoretical connector maximum must never be represented as a supported or pilot-validated
  scheduling scale, and neither existing scheduling-API limit was widened to accommodate it.
- [x] Build the operator UI on the same application services used by the API (`apps/web`, over
  `dispatch_api.api`, which itself remains the only caller of `dispatch_api.services` — the UI
  never bypasses the API to call services or the deterministic core directly).
- [x] Let operators generate, inspect, simulate, compare, and revise schedules. "Revise" means
  re-importing a modified CSV bundle only (`apps/web`'s simulation flow) — there is no in-app
  field editing, trip CRUD, or general revision capability; see the now-complete manual-overrides
  item immediately below for that broader capability.
- [x] Add proposal history/retrieval so an operator can reopen a specific past proposal across
  sessions (`proposal-history` stage and its frontend follow-up): `GET /v1/schedules/{proposal_id}`
  and bounded `GET /v1/schedules` return persisted facts only; `apps/web` shows a Previous
  proposals panel with Reopen, names the inspected proposal as `?proposal=<id>`, and re-fetches
  it by id on refresh, direct link, or back/forward — never regenerating, never from browser
  storage. Import state is still session-local by design (section 17 of the frontend spec).
- [x] Implement typed manual overrides followed by deterministic revalidation and re-simulation
  (`dispatch_api.overrides.apply_manual_overrides`, `POST /v1/schedules/{proposal_id}/overrides/
  simulate`; see the manual-overrides closeout above and `docs/PROJECT_DECISIONS.md`'s "Manual
  overrides" section). Forced driver/vehicle assignment, locked assignment, and exact-pickup-time
  locks were analyzed and explicitly left unsupported (`422 OVERRIDE_UNSUPPORTED`) -- they need new
  solver-side logic, not just a `SchedulingRequest` field change, and are not approved here. Adding
  them later requires its own approved spec.
- [x] Require explicit human approval for the exact proposal and data version
  (`POST /v1/schedules/{proposal_id}/approve`, requiring both `expected_proposal_fingerprint` and
  `expected_input_fingerprint` to match the canonical persisted proposal; see the approval-workflow
  closeout above). Proves only exact proposal approval -- never operational/execution readiness;
  see the still-unchecked item immediately below for what remains open.
- [x] Invalidate approval when a proposal or relevant source data changes -- satisfied
  structurally, not by a revoke/mutation mechanism: `approvals.proposal_id` is `UNIQUE` and scoped
  to one immutable proposal, and every proposal derived from changed input (a new `/generate`/
  `/simulate` call, a manual override's resulting simulation, a CSV-re-import-driven regeneration)
  mints a fresh `proposal_id` with no approval of its own by construction -- directly
  regression-tested. No approval row is ever mutated or deleted merely because something newer
  exists.
- [ ] Bind every persisted/approved operational proposal to its exact `proposal_fingerprint` and the
  relevant persisted input/external-data/routing-snapshot versions so approval cannot be reused
  after the proposal or underlying operational data changes. `proposal_fingerprint` and
  `input_fingerprint` are now durably bound to an immutable human-approval record
  (`approvals`, the approval-workflow stage). **The routing snapshot half now exists** (the
  `proposal-history` stage): every proposal persisted since migration `0005` owns an immutable
  `routing_snapshots` row with a `routing_snapshot_fingerprint`, so "what routing did this
  approved proposal assume" is answerable from persisted facts. **The binding half does not**:
  approval still binds to `(proposal_id, proposal_version, proposal_fingerprint,
  input_fingerprint)` only, by explicit decision (proposal-history D9); no freshness/staleness
  policy exists. The historical text below is preserved as written at the approval-workflow
  closeout: complete external-data/routing-version binding did not exist then -- no persisted
  routing snapshot, `TravelEstimate` snapshot, provider cache state, or vendor response
  provenance was captured anywhere. `proposal_fingerprint` identifies
  the computed schedule, not the external routing inputs that produced it -- identical
  `SchedulingRequest` content could still produce a different proposal later if travel estimates
  change. Current fingerprints and approvals must not be described as complete operational
  reproducibility, execution-readiness, or audit proof until this binding exists. Before any
  approved proposal or export can drive consequential operational execution/write-back, define and
  enforce the required external-data/routing freshness or persisted snapshot binding so exact
  human approval/export is not misrepresented as proof that the underlying routing conditions
  remain current. The `exports` stage confirmed this explicitly rather than leaving it ambiguous:
  a human-downloaded, human-reviewed export file is not itself autonomous consequential
  execution/write-back, so it does not need this binding to exist before producing that file --
  but the export's own manifest carries `routing_snapshot_bound: false`/`operational_readiness:
  false` and a factual caveat precisely so it is never mistaken for proof that this item is
  satisfied. This item stays unchecked and is not closed by the `exports` stage.
- [x] Export approved schedules and exception reports in an operator-usable format
  (`dispatch_api.services.exports`, `POST /v1/schedules/{proposal_id}/exports`; see the exports
  closeout above and `docs/PROJECT_DECISIONS.md`'s "Exports" section). One deterministic ZIP --
  `schedule.csv`, `exceptions.csv`, `manifest.json` -- gated on `require_exact_proposal_approval()`
  for the exact proposal being exported; proves only that an exact, human-approved proposal was
  exported, never operational/execution readiness (see the item immediately above).
- [x] Define, but do not yet connect, a guarded outbound connector port that accepts only approved
  commands and returns typed execution/reconciliation results
  (`ApprovedScheduleWritebackPort`/`ApprovedScheduleWritebackCommand`,
  `dispatch_api/connectors/outbound.py`) -- a contract-only `Protocol` structurally requiring an
  already-gated approved artifact, never a raw `SchedulingResult`. Zero implementations, zero
  production callers, proven by a static AST tripwire -- not connected to anything, per this
  item's own "do not yet connect" requirement.

### MVP pilot gate

**Checkpoint, not a stage closeout** (`docs/specs/pilot-readiness.md`, `docs/PILOT_READINESS.md`,
tested commit `7f4033e`/`b7417c9`, live-provider item closed at `0f4f0f9`): 5 of 7 items below are
now demonstrably satisfied -- four by local technical verification against the representative
`pilot` synthetic dataset (23 trips, 6 pairings) run through the real HTTP/API/application/
persistence stack, including a real PostgreSQL instance (29/29 `live_db` tests), and the
live-provider item by a real Google Routes run on 2026-09-04. The remaining 2 items require
genuine external resources (real operator data, a real dispatcher) this environment does not
have, and stay unchecked. Overall classification: **CONDITIONALLY READY FOR SUPERVISED
PILOT -- EXTERNAL VALIDATION REMAINING**, never the unconditional "ready" tier -- see
`docs/PILOT_READINESS.md` for full evidence. `current_stage` remains `pilot`; this checkpoint does
not close the stage.

- [ ] Compare representative/synthetic sample datasets and their scheduling assumptions against
  anonymized real operator data, actual operator workflows, or direct dispatcher/operator review.
  Internally reviewed synthetic datasets (see the sample-datasets closeout above) are not a
  substitute for this validation. **Status: still open, external dependency.** The new `pilot`
  dataset (23 trips/6 pairings) provides representative *synthetic technical rehearsal* evidence
  only -- explicitly not operator-reviewed, real-world validated, or a substitute for this item.
  Exact remaining procedure: obtain anonymized/minimized representative operator data; import it
  through the existing `dispatch_api.connectors.csv` connector; compare canonical
  fields/constraints/workflow assumptions against the real source; review the resulting
  schedule/exceptions with an actual dispatcher/operator; record mismatches/model gaps; resolve
  any pilot-blocking discrepancies. No real operator PII may enter this repository.
- [x] Run the complete human workflow on representative and pilot data. Proven end to end on the
  representative *synthetic* `pilot` dataset (23 trips, 6 pairings -- 4 AMBULATORY, 2 WHEELCHAIR;
  22/23 scheduled, 1 legitimate unscheduled trip, one `return_trip_id` relationship; ~0.28-0.30s
  generation) through the real HTTP/API/application/persistence stack and a real PostgreSQL
  instance: CSV import -> canonical request -> generate -> independent validation -> deterministic
  explanations -> manual override -> simulation -> comparison -> explicit candidate approval ->
  approved export -> persistence/audit continuity -> idempotent retries
  (`apps/api/tests/api/test_pilot_e2e.py`, `apps/api/tests/api/live_db/test_pilot_e2e_postgres.py`).
  This is representative **synthetic** pilot data, explicitly not real operator validation -- see
  the still-open item immediately above for that distinction.
- [x] Confirm zero independently validated hard-constraint violations. `validate_schedule()` run
  directly against the pilot dataset's real generated proposal reports zero violations. HC1-HC6 and
  HC8-HC12 were applicable and passed against the actual pilot proposal; HC7 (no trip sets
  `dropoff_window`) and HC13 (no trip sets `max_ride_minutes`) were not applicable to this specific
  dataset, with their own correctness still covered by `apps/api/tests/test_constraints.py`'s
  existing dedicated valid/invalid regression tests -- not every HC was triggered by the pilot
  dataset itself, and this item does not claim otherwise.
- [ ] Confirm every assignment and exception is understandable to a dispatcher. **Status: still
  open, external dependency -- not partially checked.** The automated *structural* sub-gate
  passed: every unscheduled trip has deterministic reason code(s), structured facts exist,
  deterministic explanation text is present where expected, the UI/backend/export agree exactly,
  and no fabricated causal claim was found. The literal requirement -- "understandable to a
  dispatcher" -- requires actual human dispatcher/operator review, which this environment cannot
  supply; see the still-open real-operator-data item above for the same dependency.
- [x] Confirm no consequential action occurs without human approval and a complete audit trail.
  Proven directly against the pilot workflow: an unapproved proposal cannot export (`409
  PROPOSAL_NOT_APPROVED`, checked both before and after a sibling proposal's approval, proving no
  leakage); approval is exact-proposal-bound; a candidate derived from an approved baseline does
  not inherit its approval; override/approval/export each have a durable audit/persistence path,
  verified end to end on real PostgreSQL. `ApprovedScheduleWritebackPort` has zero concrete
  implementations and zero production callers (re-verified via the existing static AST tripwire);
  no external mutation/write-back path exists anywhere in the codebase (direct inspection); the one
  outbound HTTP call in the entire codebase (`production_travel/client.py`) is a read-only Google
  Routes routing lookup, never a consequential write-back. No execution capability is implied to
  exist.
- [x] Confirm the operator can import, review, adjust, approve, and export without hidden repair.
  Proven end to end through the real product interfaces/application paths (backend HTTP
  integration test plus the existing `apps/web` `Workspace.test.tsx` integration suite exercising
  the identical UI flow): import, review, generate, inspect, manually override, simulate, compare,
  approve, export -- no hidden repair occurred at any step. **Important limitation, not glossed
  over**: a real browser click-through (`gstack`'s `browse` skill, genuinely connected tooling)
  reached CSV import successfully live, but schedule generation was blocked by the intentionally
  required, currently-missing Google Routes credential (see the still-open item below) -- workflow
  *correctness* is proven through integration/API/frontend automated coverage; a complete
  live-browser click-through against the real production travel provider remains blocked by
  pilot-gate item 7, and is not claimed to have passed.
- [x] Run the opt-in live Google Routes provider smoke test with an authorized API key and confirm
  real request/response compatibility before any pilot or production workflow relies on
  `GoogleRoutesTravelTimeProvider`. Mocked-transport coverage (29 tests) and optimizer-regression
  coverage (5 tests) are complete; live-provider verification is still pending -- the absence of a
  locally configured API key during the travel-provider stage is not, and must never be represented
  as, successful live validation. This remains true through the frontend and pilot-readiness
  stages: `apps/web`'s Next.js rewrite proxy was verified live against a real running FastAPI
  backend (real `/healthz` and a real multipart CSV import), and the pilot-readiness checkpoint's
  own real browser session confirmed the exact boundary again -- CSV import succeeded, "Generate"
  reached the real `GoogleRoutesTravelTimeProvider` composition path and raised
  `MissingApiKeyError` safely (a generic operator-facing error, no secret/internal detail leaked,
  no fallback or fabricated travel estimate used) -- this is correct, intended product behavior,
  **not** a passed live-provider smoke test. **Status: BLOCKED -- external credential unavailable**
  (`DISPATCH_GOOGLE_ROUTES_API_KEY` is not set in this environment). Do not re-run this item
  without a valid key. **Update (2026-09-01 / 2026-09-04):** with a key configured, the 1x1 smoke
  test passed against the live API, and running the `pilot` dataset through the real provider
  exposed four product-side problems -- identity-pair responses (proto3 zero-value omission of
  `distanceMeters`) failed to parse, one malformed cell negative-cached a whole chunk, one
  synthetic pickup coordinate was in Lake Ontario, and the batch request order depended on the
  process hash seed (two fresh-process runs returned different schedules). All four are fixed
  at HEAD with regression tests (`docs/PILOT_READINESS.md`, "Follow-up (2026-09-04)"). The
  re-run command is `uv run pytest tests/test_pilot_live_provider.py -v -m live_provider -s`
  from `apps/api` with the key exported (`docs/SHADOW_PILOT.md`). **Closed 2026-09-04:** that
  command and the 1x1 smoke test were run against the live API at `0f4f0f9` with the key
  present only in the shell environment: both passed, the
  independent validator reported zero violations against real routing, provenance was
  truthful (`google-routes-v1` / `TRAFFIC_UNAWARE`), two fresh processes produced the same
  proposal fingerprint, and a byte-level sweep found no key material in any artifact. The
  `pilot` dataset's live baseline is 21 scheduled / 2 unresolved (`docs/PILOT_READINESS.md`,
  "Live Google Routes verification (2026-09-04)"). **Re-measured 2026-09-07** at `d2a3c51` after
  the solver-configuration stages: PASS, still 21 / 2, validator valid, `STANDARD_EXACT`,
  fingerprint `507eaf90…` recorded as versioned baseline v2 next to the unchanged 2026-09-04
  record; a control run of the `0f4f0f9` code against the same-day estimates returns the same
  `507eaf90…`, attributing the movement to Google's routing data, not to the product
  (`docs/PILOT_READINESS.md`, "Live Google Routes verification v2 (2026-09-07)").

### Post-MVP external agent access

- [ ] Add authentication and scoped authorization for external clients; separate read/simulate from
  propose/execute permissions and prevent a caller from approving its own consequential proposal.
- [ ] Publish a versioned, allowlisted tool catalog over the existing API contracts.
- [ ] Add a thin MCP-compatible adapter that calls the same application services. Do not duplicate
  business logic, call the optimizer directly, or expose database/connector internals.
- [ ] Treat LLM/tool arguments as untrusted input and apply normal validation, authorization,
  idempotency, approval, and audit rules.
- [ ] Test prompt/tool injection boundaries, schema rejection, permission denial, stale approval,
  replay, rate limiting, and audit completeness.
- [ ] Add vendor API connectors only for a real pilot/customer need, one adapter at a time, with
  source mapping, retries, idempotency, reconciliation, and human-gated write-back.

## What does not change now

- `dispatch_api.optimizer`, HC1-HC13, objective semantics, fixed pairings, and current tests remain
  the Phase 3 focus.
- No LLM, agent SDK, tool registry, MCP dependency, external API, database, or connector framework
  is added to optimizer work.
- Existing scheduling models and public contracts are not redesigned merely to anticipate tools.
- The next implementation still requires an approved Phase 3 spec and normal human gate.

## Explicitly not in scope for the current stage

The `api`, `database`, `csv-import`, `frontend`, `manual-overrides`, `approval-workflow`, and
`exports` stages are complete. Persistence exists for `scheduling_requests`/`proposals`/
`idempotency_records`/`audit_events` (`docs/specs/database-persistence-completion.md`) plus
`manual_overrides` (`docs/specs/manual-overrides.md`), `approvals`
(`docs/specs/approval-workflow.md`), and `exports` (`docs/specs/exports.md`); the first inbound
connector, `dispatch_api.connectors.csv`, maps a fixed-schema CSV bundle into the existing
canonical `SchedulingRequest` with typed row/import errors and typed (not yet durably persisted)
provenance (`docs/specs/csv-import.md`); `apps/web` is a single-page operator workspace over the
existing `dispatch_api.api` contracts, with one new thin adapter endpoint (`POST /v1/imports/csv`),
a "Simulate change" manual-override form, a deliberate "Approve this proposal" confirmation, an
"Export" action shown only for an approved proposal, and no proposal history/retrieval UI
(`docs/specs/frontend.md`, `docs/specs/manual-overrides.md`, `docs/specs/approval-workflow.md`,
`docs/specs/exports.md`). A contract-only, unconnected `ApprovedScheduleWritebackPort` Protocol
exists (`dispatch_api/connectors/outbound.py`) with zero implementations and zero callers. The
active `pilot` stage's scope is defined by the approved `docs/specs/pilot-readiness.md`: a
readiness/verification stage (representative dataset, end-to-end verification tests, the
readiness report, and only the smallest fix for a genuine defect found during verification), never
feature development. The following remain out of scope regardless of stage:

- Forced driver/vehicle assignment, locked assignment, exact-pickup-time locks, location editing,
  pairing-level overrides, new-trip creation, drag/drop, or spreadsheet-style inline table editing,
  beyond the now-complete nine-type manual-overrides workflow
  (`docs/PROJECT_DECISIONS.md`'s "Manual overrides" section).
- Anything beyond the now-built proposal history/reopen slice: search, filtering, sorting,
  cursor pagination, charts/analytics, proposal deletion or editing, route-per-step navigation.
  (The earlier "no history UI / no `GET` proposal endpoint" exclusion was the previous stage
  boundary; both now exist via the `proposal-history` stage and its frontend follow-up.) No
  `GET`/`PATCH`/`DELETE` surface exists for `manual_overrides`, `approvals`, or `exports` as
  standalone resources (their facts appear inside the proposal detail), and no `PATCH`/`DELETE`
  exists for proposals.
- Approval revocation/unapproval, multi-approver/quorum semantics, or any approval-status state
  machine -- approval-workflow deliberately shipped none of these (`docs/PROJECT_DECISIONS.md`'s
  "Approval workflow" section); revisit only if a future consequential-action stage's real design
  requires it.
- Execution/write-back of any kind, vendor synchronization, or execution-outcome records --
  `ApprovedScheduleWritebackPort` exists as a contract-only typed capability a future stage may
  implement and call, but nothing implements or calls it yet, and doing so alone would still not
  prove operational/execution readiness (see the still-unchecked routing/external-data-freshness
  checklist item above). A human-downloaded export file is not itself execution/write-back and is
  now built (`docs/PROJECT_DECISIONS.md`'s "Exports" section) -- this exclusion is about
  *automated* write-back/execution, not the human file-export capability that now exists.
- Binding approval/export to the routing snapshot, or any routing-freshness/staleness policy. The
  persisted routing snapshot itself now exists (`proposal-history` stage; the earlier "no
  persisted routing/external-data snapshot of any kind" exclusion is superseded for that stage
  only), but `exports` manifests still carry `routing_snapshot_bound: false` because approval and
  export identity were deliberately left unchanged (proposal-history D9).
- XLSX, PDF, or any export format beyond the now-complete CSV/ZIP/JSON-manifest bundle -- not
  built unless a real pilot/operator need and its own approved spec justify it
  (`docs/PROJECT_DECISIONS.md`'s "Exports" section).
- Authorization beyond the now-built minimum (`access-control` stage): bearer-credential
  authentication, organization isolation, and actor attribution exist; roles, permission
  matrices, SSO/OAuth/SCIM, MFA, rate limits, credential rotation/management UI, and per-user
  identity in the operator UI do not, and come only after evidence requires them. `actor_id` is
  `NULL` only on rows persisted before access control existed.
- External agent access, MCP tools, or vendor connectors.
- Live GPS/real-time vehicle tracking, phone/voice AI, or billing.
- Dynamic same-day re-optimization, ride pooling, driver-vehicle pairing optimization, or any new
  optimizer objective or hard constraint.
- Autonomous dispatch, cancellation, reassignment, notification, or live-system write-back.
- Unapproved objective priorities or HC1-HC13 changes.
- Widening either the scheduling-API or CSV-import request-size limits merely to accommodate the
  connector's theoretical (not pilot-validated) maximum scale.

## Development loop

For every checklist slice: write and approve a spec, confirm the active stage, run MVP and
engineering review, pass the human approval gate, implement only approved paths, run focused and
full checks, review/fix, verify, and create focused commits. Protected architecture, public
contract, dependency, autonomy, objective, and stage-order decisions always pause for a human.
