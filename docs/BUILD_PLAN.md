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
  "current_stage": "api",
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

Phase 3D, the optimization-quality closeout, the explanations stage, the sample-datasets stage, the
independent-validator stage, the travel-provider stage, the application-services stage, and the
simulation stage are all complete. `api` is the active build-plan stage. The repository contains
typed models,
IV1-IV9, HC1-HC13, `TravelTimeProvider`, `evaluate_pairing_sequence`,
`dispatch_api.optimizer.schedule`, `dispatch_api.explanations.explain_result`, the `sample_data`
representative-dataset package, `dispatch_api.independent_validator`,
`dispatch_api.production_travel`, and `dispatch_api.services`.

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
- No API, persistence, production connector, UI, audit store, approval store, or agent/MCP surface
  exists.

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
- [ ] Define typed commands/results for request approval — not built this stage; deferred to the
  `approval-workflow` stage.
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
- [ ] When the first real product-facing caller is implemented (HTTP/API, CLI, vendor connector, or
  agent/tool adapter), require it to call `dispatch_api.services` rather than
  `dispatch_api.optimizer.schedule()` directly, and add architecture/integration coverage at that
  point that prevents an accidental bypass — not brittle source-grep enforcement added prematurely
  now, before a real caller exists to test against (`docs/specs/application-services.md` section 12,
  decision D10).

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
- [ ] Bind every persisted/approved operational proposal to its exact `proposal_fingerprint` and the
  relevant persisted input/external-data/routing-snapshot versions so approval cannot be reused
  after the proposal or underlying operational data changes. `proposal_fingerprint`
  (`dispatch_api.services.fingerprint.compute_proposal_fingerprint`) exists now; complete
  external-data/routing-version binding does not — no persisted routing snapshot, provider cache
  state, or vendor response provenance is captured anywhere yet. Current fingerprints must not be
  described as complete operational reproducibility or audit proof until this binding exists.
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
- [ ] Run the opt-in live Google Routes provider smoke test with an authorized API key and confirm
  real request/response compatibility before any pilot or production workflow relies on
  `GoogleRoutesTravelTimeProvider`. Mocked-transport coverage (29 tests) and optimizer-regression
  coverage (5 tests) are complete; live-provider verification is still pending -- the absence of a
  locally configured API key during the travel-provider stage is not, and must never be represented
  as, successful live validation.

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

The active `api` stage may include only what the "API, persistence, and auditability" checklist
section already assigns to it: a versioned typed scheduling HTTP API, thin controllers that reject
unsupported/untrusted input at the boundary, the persistence and auditability the API stage itself
requires, idempotency/retry handling the API stage itself requires, and contract/versioning/
error-path tests. Everything else remains out of scope for this stage:

- Frontend, CSV import, or any other inbound/outbound connector.
- Authentication or authorization beyond whatever minimal caller/actor representation the approved
  API spec may later require -- full authentication, scoped authorization, and credential lifecycle
  remain separately scoped to the `access-control` stage.
- External agent access, MCP tools, or vendor connectors.
- Live GPS/real-time vehicle tracking, phone/voice AI, or billing.
- Dynamic same-day re-optimization, ride pooling, driver-vehicle pairing optimization, or any new
  optimizer objective.
- Autonomous dispatch, cancellation, reassignment, notification, or live-system write-back.
- Unapproved objective priorities or HC1-HC13 changes.

## Development loop

For every checklist slice: write and approve a spec, confirm the active stage, run MVP and
engineering review, pass the human approval gate, implement only approved paths, run focused and
full checks, review/fix, verify, and create focused commits. Protected architecture, public
contract, dependency, autonomy, objective, and stage-order decisions always pause for a human.
