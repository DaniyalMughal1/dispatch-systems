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
  "current_stage": "travel-provider",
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
    {"id": "travel-provider", "title": "Production travel provider", "status": "planned", "summary": "Implement the approved real travel-time provider behind the existing abstraction."},
    {"id": "application-services", "title": "Typed application services", "status": "planned", "summary": "Expose validated scheduling use cases through typed services shared by UI, API, and future tool adapters."},
    {"id": "simulation", "title": "Simulation and comparison", "status": "planned", "summary": "Add side-effect-free dry-run and comparison operations with typed impact and validation results."},
    {"id": "api", "title": "Scheduling API", "status": "planned", "summary": "Expose the approved services through versioned typed HTTP contracts; controllers contain no business logic."},
    {"id": "database", "title": "Persistence and audit records", "status": "planned", "summary": "Persist scheduling inputs, outputs, proposals, caller identity, versions, approvals, and execution outcomes."},
    {"id": "csv-import", "title": "CSV import connector", "status": "planned", "summary": "Map trips, drivers, and vehicles into canonical models with source IDs and explicit validation feedback."},
    {"id": "frontend", "title": "Operator frontend", "status": "planned", "summary": "Let an operator import data, generate or simulate a schedule, compare results, and inspect explanations."},
    {"id": "manual-overrides", "title": "Manual overrides", "status": "planned", "summary": "Allow typed, traceable operator changes followed by revalidation and re-simulation."},
    {"id": "approval-workflow", "title": "Operational approval", "status": "planned", "summary": "Bind explicit human approval to the exact proposal and input/data version before any consequential action."},
    {"id": "exports", "title": "Exports and approved write-back port", "status": "planned", "summary": "Export approved schedules and define the guarded connector port for later system write-back."},
    {"id": "pilot", "title": "MVP pilot readiness", "status": "planned", "summary": "Verify the human workflow end to end with representative or pilot operator data and acceptance criteria."},
    {"id": "access-control", "title": "External client access control", "status": "planned", "summary": "Add authentication, scoped authorization, tenant isolation as required, rate limits, and credential lifecycle for non-UI callers."},
    {"id": "external-agent-access", "title": "External agent and MCP-compatible tools", "status": "planned", "summary": "Expose an allowlisted subset of the same typed services through the versioned API and a thin MCP-compatible adapter."},
    {"id": "vendor-connectors", "title": "Pilot-driven vendor connectors", "status": "planned", "summary": "Add only customer-justified vendor adapters with mapping, idempotency, retries, reconciliation, and guarded write-back."}
  ]
}
```

## Current status

Phase 3D, the optimization-quality closeout, the explanations stage, the sample-datasets stage, and
the independent-validator stage are all complete. `travel-provider` is the active build-plan stage.
The repository contains typed models, IV1-IV9, HC1-HC13, `TravelTimeProvider`,
`evaluate_pairing_sequence`, `dispatch_api.optimizer.schedule`,
`dispatch_api.explanations.explain_result`, the `sample_data` representative-dataset package, and
`dispatch_api.independent_validator`.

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
- No API, persistence, production connector, UI, application-service layer, simulation service,
  audit store, approval store, or agent/MCP surface exists.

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
- [ ] Add the approved production travel provider behind `TravelTimeProvider`, including timeout,
  unavailable-route, caching, and provenance behavior.

### Shared product capabilities (agent-ready foundation, not an agent layer)

- [ ] Define versioned typed commands, results, and errors for validate input, generate schedule,
  validate result, explain exception, simulate change, compare proposals, and request approval.
- [ ] Add small application services around those use cases only when the first API/UI caller is
  implemented. Services orchestrate; the deterministic core still decides.
- [ ] Add correlation/request IDs and caller context without coupling the core to HTTP or MCP.
- [ ] Add side-effect-free simulation/dry-run returning proposed changes, affected records,
  assumptions, warnings, and validation results.
- [ ] Add proposal comparison using deterministic metrics and facts.
- [ ] Prove in tests that simulation makes no product or external-system writes.
- [ ] Wire independent validation into every consequential schedule-generation workflow so an
  invalid schedule cannot proceed to approval, persistence, export, or operational use
  (`dispatch_api.independent_validator.validate_schedule_or_raise`, not yet wired into any caller —
  see the independent-validator closeout above).

### API, persistence, and auditability

- [ ] Expose the shared services through a versioned typed scheduling API.
- [ ] Keep controllers thin and reject unknown/invalid fields at the boundary.
- [ ] Persist canonical inputs, schedule results, explanation facts, simulations, and proposal
  versions with clear retention/migration rules.
- [ ] Record structured audit events for caller type, actor, source IDs, schema/capability version,
  input version, result, approval, execution outcome, and timestamps.
- [ ] Make retries idempotent and distinguish request, simulation, approval, and execution IDs.
- [ ] Test contract versioning, invalid input, concurrency/staleness, retry, and audit-failure paths.

### Existing-system connectors and human operator workflow

- [ ] Implement CSV import as the first inbound connector; map external columns to canonical typed
  models and return row-level validation errors without contaminating the core with CSV concepts.
- [ ] Preserve external source IDs and import provenance for later reconciliation.
- [ ] Build the operator UI on the same application services used by the API.
- [ ] Let operators generate, inspect, simulate, compare, and revise schedules.
- [ ] Implement typed manual overrides followed by deterministic revalidation and re-simulation.
- [ ] Require explicit human approval for the exact proposal and data version.
- [ ] Invalidate approval when a proposal or relevant source data changes.
- [ ] Export approved schedules and exception reports in an operator-usable format.
- [ ] Define, but do not yet connect, a guarded outbound connector port that accepts only approved
  commands and returns typed execution/reconciliation results.

### MVP pilot gate

- [ ] Compare representative/synthetic sample datasets and their scheduling assumptions against
  anonymized real operator data, actual operator workflows, or direct dispatcher/operator review.
  Internally reviewed synthetic datasets (see the sample-datasets closeout above) are not a
  substitute for this validation.
- [ ] Run the complete human workflow on representative and pilot data.
- [ ] Confirm zero independently validated hard-constraint violations.
- [ ] Confirm every assignment and exception is understandable to a dispatcher.
- [ ] Confirm no consequential action occurs without human approval and a complete audit trail.
- [ ] Confirm the operator can import, review, adjust, approve, and export without hidden repair.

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

- Application services, HTTP endpoints, persistence, frontend, connectors, approval execution,
  external agent access, or MCP tools.
- Autonomous dispatch, cancellation, reassignment, notification, or live-system write-back.
- Unapproved objective priorities or HC1-HC13 changes.
- Dynamic same-day re-optimization, ride pooling, or driver-vehicle pairing optimization.

## Development loop

For every checklist slice: write and approve a spec, confirm the active stage, run MVP and
engineering review, pass the human approval gate, implement only approved paths, run focused and
full checks, review/fix, verify, and create focused commits. Protected architecture, public
contract, dependency, autonomy, objective, and stage-order decisions always pause for a human.
