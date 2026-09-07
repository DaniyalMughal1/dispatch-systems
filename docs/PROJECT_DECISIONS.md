# Dispatch Systems Project Decisions

This file records settled product and engineering decisions. The supervisor loads it before
planning. These decisions are binding unless a human explicitly changes this file.

```json supervisor-project-decisions
{
  "version": 1,
  "decisions": [
    {
      "id": "scheduling-engine",
      "section": "Scheduling",
      "decision": "Use Google OR-Tools CP-SAT as the scheduling optimization engine.",
      "rationale": "Scheduling must remain deterministic and constraint-driven."
    },
    {
      "id": "fixed-driver-vehicle-pairings",
      "section": "Scheduling",
      "decision": "Treat DriverVehiclePairing values as fixed validated input.",
      "rationale": "Phase 3D schedules trips onto approved pairings rather than creating pairings."
    },
    {
      "id": "phase-3d-slice-1-objective",
      "section": "Scheduling",
      "decision": "Phase 3D Slice 1 has one objective: maximize the number of scheduled trips; do not add a secondary objective.",
      "rationale": "Optimization quality improvements belong to later build stages."
    },
    {
      "id": "deterministic-equal-optima",
      "section": "Scheduling",
      "decision": "For identical input, model build, and dependency version, deterministic input and model order plus a single worker and fixed seed are sufficient; equal optima do not require a canonical secondary objective.",
      "rationale": "Reproducibility must not silently change the approved optimization objective."
    },
    {
      "id": "reuse-domain-models",
      "section": "Scheduling",
      "decision": "Reuse existing scheduling models and public contracts; do not invent a new public API when an existing contract can be used.",
      "rationale": "Phase 3D extends the existing typed scheduling foundation."
    },
    {
      "id": "unscheduled-trip-exceptions",
      "section": "Scheduling",
      "decision": "Represent unscheduled trips as SchedulingException values using existing constraint violations.",
      "rationale": "Every scheduling failure must remain explainable without a second decision system."
    },
    {
      "id": "validated-solver-input",
      "section": "Scheduling",
      "decision": "The solver accepts a SchedulingRequest that has already passed request validation.",
      "rationale": "Validation and optimization remain separate layers."
    },
    {
      "id": "phase-3d-slice-2-objective",
      "section": "Scheduling",
      "decision": "Phase 3D Slice 2 fixes the SO1 maximum scheduled-trip count, then minimizes total appointment lateness as SO2.",
      "rationale": "Schedule quality improves without trading away the approved primary objective."
    },
    {
      "id": "agent-ready-shared-services",
      "section": "Agent-ready architecture",
      "decision": "Human UI, typed API, connectors, and future API/MCP tools call the same typed application services around the deterministic core.",
      "rationale": "One business-capability layer prevents human and agent paths from drifting or duplicating scheduling logic."
    },
    {
      "id": "agent-ready-no-llm-decisions",
      "section": "Agent-ready architecture",
      "decision": "No LLM or agent may determine feasibility, hard-constraint satisfaction, or optimizer objectives.",
      "rationale": "The optimizer, constraint checks, and independent validator remain the inspectable decision authority."
    },
    {
      "id": "side-effect-free-simulation",
      "section": "Operational safety",
      "decision": "Every consequential operational change has a side-effect-free simulation or dry-run before execution.",
      "rationale": "A dispatcher must be able to inspect affected records, warnings, assumptions, and validation results before state changes."
    },
    {
      "id": "proposal-bound-human-approval",
      "section": "Operational safety",
      "decision": "Consequential execution requires explicit human approval bound to the exact proposal and input/data version; stale or changed proposals require new approval.",
      "rationale": "Approval of one plan must never silently authorize a materially different action."
    },
    {
      "id": "structured-operation-audit",
      "section": "Operational safety",
      "decision": "Meaningful operations record structured caller, request/source, input/version, capability, result, approval, execution outcome, and timestamp facts without storing hidden chain-of-thought.",
      "rationale": "Humans must be able to reconstruct what was requested, decided deterministically, approved, and executed across UI, connector, API, and future agent callers."
    },
    {
      "id": "connector-boundary",
      "section": "Integrations",
      "decision": "CSV, Excel, and vendor connectors translate external schemas at the boundary and remain separate from optimizer and validator code.",
      "rationale": "The deterministic core must remain vendor-neutral and operate only on canonical typed models."
    },
    {
      "id": "external-agent-access-later",
      "section": "Agent-ready architecture",
      "decision": "External agent access is post-MVP and is exposed only through a versioned API and thin MCP-compatible adapter after services, simulation, audit, approval, authentication, and authorization exist.",
      "rationale": "This preserves the optimizer-first MVP while making later tools safe, auditable, and consistent with the human product."
    },
    {
      "id": "sample-data-canonical-directory",
      "section": "Sample datasets",
      "decision": "The repository-root sample-data/ directory remains the canonical, repository-level named identity for representative datasets; backend builder code lives under apps/api/sample_data/ for import ergonomics only.",
      "rationale": "Preserves the pre-existing repository structure's intended human/demo/CLI entry point instead of silently relocating dataset identity into an app-internal directory."
    },
    {
      "id": "sample-data-no-tests-dependency",
      "section": "Sample datasets",
      "decision": "Sample-data code under apps/api/sample_data/ must never import from apps/api/tests/; tests may import sample-data code, never the reverse.",
      "rationale": "Keeps test-only fixtures and doubles (e.g. tests/fakes.py) from becoming a hidden production dependency; enforced by a static test tripwire."
    },
    {
      "id": "sample-data-typed-builders",
      "section": "Sample datasets",
      "decision": "Representative datasets are typed Python builder functions returning a SampleDataset bundle (request, deterministic travel-time provider, DatasetExpectation); no JSON/YAML/CSV serialization format is introduced for this stage.",
      "rationale": "Every dataset exposes a complete, immediately runnable scenario with zero risk of a hand-maintained schema drifting from the real domain model; real serialization is deferred to the future CSV-import stage."
    },
    {
      "id": "sample-data-synthetic-only",
      "section": "Sample datasets",
      "decision": "All five datasets (tiny, normal, wheelchair_heavy, impossible, stress) are explicitly labelled SYNTHETIC, use fictional identifiers/locations, and contain no real PII or operator data.",
      "rationale": "Prevents any synthetic engineering fixture from being mistaken for or presented as real operator data."
    },
    {
      "id": "sample-data-not-operator-reviewed",
      "section": "Sample datasets",
      "decision": "Sample-dataset expected outcomes are internally reviewed and measured against the real optimizer, not operator-reviewed. No external transportation operator or dispatcher has evaluated these datasets. Comparison against anonymized real operator data, actual operator workflows, or direct dispatcher/operator review is a separate, unchecked future requirement in the MVP pilot gate.",
      "rationale": "The project owner's approval is not equivalent to operator validation; the roadmap must not claim external validation that has not happened."
    },
    {
      "id": "sample-data-normal-outcome",
      "section": "Sample datasets",
      "decision": "normal's measured outcome (30 trips/6 pairings, fixed seed 20260302) is 30/30 scheduled with zero exceptions -- a genuine measured result, not a forced or guaranteed-by-construction count.",
      "rationale": "Per the approved sample-datasets spec's decision D4: never distort a dataset to force a predetermined unscheduled count."
    },
    {
      "id": "sample-data-wheelchair-heavy-outcome",
      "section": "Sample datasets",
      "decision": "wheelchair_heavy's measured outcome (20 trips/4 pairings) is 16 scheduled / 4 unscheduled, exactly matching the provable pigeonhole lower bound; it exercises deterministic wheelchair-capacity contention (GLOBAL_SCHEDULING_CONTENTION) and static over-capacity infeasibility (INSUFFICIENT_WHEELCHAIR_CAPACITY).",
      "rationale": "A pigeonhole argument on 5 simultaneous wheelchair trips against 2 wheelchair-capable pairings guarantees the bound independent of solver tie-breaking."
    },
    {
      "id": "sample-data-impossible-outcome",
      "section": "Sample datasets",
      "decision": "impossible's measured outcome (7 trips/4 pairings) is 1 scheduled / 6 unscheduled, and all nine current UnscheduledReasonCode values are confirmed present in its explanation output.",
      "rationale": "Satisfies the approved sample-datasets spec's decision D6 truthfulness requirement: full reason-code coverage achieved only with realistic, understandable cases, no invented fields or exploited solver quirks."
    },
    {
      "id": "sample-data-stress-opt-in",
      "section": "Sample datasets",
      "decision": "The stress dataset is opt-in only, reusing the existing pytest benchmark marker; no new marker was introduced.",
      "rationale": "Matches the existing Phase 3D benchmark suite's opt-in mechanism (decision D5); keeps default uv run pytest fast."
    },
    {
      "id": "sample-data-stress-sizing",
      "section": "Sample datasets",
      "decision": "The originally-attempted 100-trip/20-pairing stress candidate did not reach OPTIMAL within the existing per-phase MAX_SOLVE_SECONDS=30.0 guard (~31s, FEASIBLE only). 80/16, 70/14, and 65/13 were also measured and found unsuitable (~52s, ~41s, ~39s respectively). 60 trips/12 pairings was retained as the committed stress default, reliably reaching OPTIMAL in roughly 18 seconds. MAX_SOLVE_SECONDS remains 30.0, unchanged, and no 150-trip/30-pairing attempt was made.",
      "rationale": "Per the approved sample-datasets spec's decision D3 safety rule: never raise MAX_SOLVE_SECONDS to force a larger size to fit; reduce the committed size instead and report the measurement."
    },
    {
      "id": "validator-no-optimizer-dependency",
      "section": "Independent validator",
      "decision": "dispatch_api.independent_validator never imports dispatch_api.optimizer or ortools.",
      "rationale": "The validator must be a genuinely separate second line of defense against optimizer transcription/modeling bugs, not a wrapper around the code it is meant to check."
    },
    {
      "id": "validator-hc-formulas-stay-authoritative",
      "section": "Independent validator",
      "decision": "HC1-HC13 formulas remain authoritative in dispatch_api.constraints; the validator reuses check_hc1 through check_hc13/check_trip_max_ride_time_feasibility directly rather than re-implementing the arithmetic a second time.",
      "rationale": "A parallel reimplementation of the same business rule would trade an acceptable, documented risk (a latent formula bug is not independently caught) for a worse one: two hand-maintained copies that can silently drift. No HC formula was reimplemented merely to create artificial code independence."
    },
    {
      "id": "validator-independent-orchestration",
      "section": "Independent validator",
      "decision": "The validator independently reconstructs route/assignment orchestration (grouping SchedulingResult.assignments by vehicle_id/driver_id, sorting, determining first/previous/next/last position) rather than reusing evaluate_pairing_sequence.",
      "rationale": "optimizer.py's own _assemble_result already calls evaluate_pairing_sequence once per pairing before returning a result; calling it again the same way would only have that code agree with itself. Independent orchestration catches wiring/transcription bugs the shared call cannot."
    },
    {
      "id": "validator-independent-integrity-checks",
      "section": "Independent validator",
      "decision": "Assignment identity/referential integrity, scheduled/unscheduled partition consistency, vehicle/driver double-booking, and single-assignment timing sanity are independently implemented in dispatch_api.independent_validator -- no existing helper anywhere covers these.",
      "rationale": "These are the first and only implementation of these checks, so there is no formula-drift risk to accept; they catch a distinct bug class (corrupted bookkeeping/wiring) HC1-HC13's own arithmetic was never designed to catch."
    },
    {
      "id": "validator-feasibility-not-optimality",
      "section": "Independent validator",
      "decision": "The validator proves schedule integrity, feasibility, and hard-constraint compliance -- never SO1/SO2 optimality. It never invokes the optimizer again to determine whether a better schedule exists.",
      "rationale": "Re-proving optimality would require re-solving, which is explicitly out of scope for a lightweight, always-fast post-solve check; docs/BUILD_PLAN.md's own wording (\"does not trust solver variables or objective code\") points the same direction."
    },
    {
      "id": "validator-explanations-not-a-source-of-truth",
      "section": "Independent validator",
      "decision": "The validator does not depend on or cross-check dispatch_api.explanations; explanations are presentation facts, never a source of scheduling truth.",
      "rationale": "The validator must work correctly whether explanations have been generated or not, keeping the two downstream concerns fully decoupled."
    },
    {
      "id": "validator-pure-and-raising-contract",
      "section": "Independent validator",
      "decision": "validate_schedule() is pure and non-raising for ordinary invalid schedules; validate_schedule_or_raise() is a thin wrapper that raises ScheduleValidationError for a caller that requires a valid schedule.",
      "rationale": "A caller that wants to inspect every violation should not be forced to catch an exception, while a caller that requires fail-loud behavior still has one available."
    },
    {
      "id": "validator-violation-source-violation-optional",
      "section": "Independent validator",
      "decision": "ValidationViolation.source_violation is optional (ConstraintViolation | None) and message is optional (str | None) -- neither is fabricated for an integrity/partition/overlap finding that is not an HC violation at all.",
      "rationale": "Many validator failures (unknown IDs, duplicate assignment, partition inconsistency, double-booking) are not HC violations; forcing a fabricated ConstraintViolation onto them would misrepresent their origin."
    },
    {
      "id": "validator-deterministic-ordering",
      "section": "Independent validator",
      "decision": "Violation ordering is deterministic: every internal iteration walks request.trips / request.pairings / request.drivers / result.assignments / result.exceptions in list order, never a dict/set order.",
      "rationale": "Identical inputs must produce an identical ValidationResult, including violation order, so tests and any future caller never receive arbitrary ordering."
    },
    {
      "id": "validator-end-location-none-no-fake-requirement",
      "section": "Independent validator",
      "decision": "end_location=None never creates a fake return-to-depot requirement in the validator; it reuses check_hc10_end_of_day_reachability directly, which already no-ops when pairing.end_location is None.",
      "rationale": "Matches constraints.py's existing, already-correct HC10 semantics -- the 2026-08-27 end_location=None bug lived entirely in optimizer.py's CP-SAT arc construction, never in HC10's formula."
    },
    {
      "id": "validator-operational-wiring-deferred",
      "section": "Independent validator",
      "decision": "validate_schedule_or_raise() is not wired into optimizer.schedule() or any operational workflow during this stage. Automatic wiring is intentionally deferred until an application-service/CLI/API orchestration layer exists.",
      "rationale": "There is currently no caller layer in which to enforce optimizer.schedule() -> independent_validator.validate_schedule_or_raise() -> explanations/persistence/presentation; forcing that coupling into schedule() itself merely to satisfy roadmap wording would be premature and would blur the intended separation between schedule generation, independent correctness validation, and downstream presentation."
    },
    {
      "id": "travel-provider-google-routes-chosen",
      "section": "Travel provider",
      "decision": "Google Routes API Compute Route Matrix is the first production TravelTimeProvider implementation, using TRAFFIC_UNAWARE (static) routing for V1.",
      "rationale": "Chosen for product/engineering fit, mature routing infrastructure, and Canadian suitability -- explicitly not because it is cheaper. Mapbox was documented as materially cheaper at evaluation time (100,000 vs. 10,000 free elements/month; $2/1,000 vs. $5/1,000 past the free tier). Both vendors' pricing/quota figures are time-sensitive and must be re-verified before production use; neither is encoded into product logic."
    },
    {
      "id": "travel-provider-contracts-unchanged",
      "section": "Travel provider",
      "decision": "TravelTimeProvider, TravelEstimate, and TravelTimeUnavailableError remain unchanged. BatchTravelTimeProvider is a new, additive Protocol. All vendor-specific request/response detail stays isolated inside apps/api/src/dispatch_api/production_travel/.",
      "rationale": "No Google-specific type crosses the provider's public surface; the optimizer/validator continue depending only on the pre-existing internal abstraction, keeping the vendor choice replaceable."
    },
    {
      "id": "travel-provider-batching-design",
      "section": "Travel provider",
      "decision": "optimizer.py receives only a narrow, additive prefetch hook (_enumerate_travel_pairs plus one isinstance(travel_time_provider, BatchTravelTimeProvider)-gated prefetch() call in _precompute_travel_arcs) -- no change to HC1-HC13, SO1/SO2, or schedule()'s public signature. Existing non-batch providers (FakeTravelTimeProvider, SampleTravelTimeProvider) are unaffected; schedule() output is proven byte-identical with and without a batch-capable provider.",
      "rationale": "Cache-only deduplication was judged insufficient for a production provider given the measured distinct-pair counts (see travel-provider-measured-batching); true matrix batching was required without coupling the optimizer to any specific vendor."
    },
    {
      "id": "travel-provider-measured-batching",
      "section": "Travel provider",
      "decision": "Measured, not estimated: normal (30 trips/6 pairings) needs 767 distinct pairs, batched into 66 matrix requests (~36x fewer round-trips than 2,392 unbatched calls). stress (60 trips/12 pairings) needs 5,040 distinct pairs, batched into 132 matrix requests (~334x fewer than 44,110 unbatched calls). This permanently corrects the travel-provider spec's original ~9-request estimate for stress, which assumed ideal origin-packing; the real algorithm's pair space is fragmented across many origins with moderate destination counts each, not concentrated in a few large groups. 132 is the number of record.",
      "rationale": "The spec's own principle (measure, don't optimize blindly) applies to its own estimates too -- an unverified back-of-envelope number does not get to stand once the real implementation contradicts it."
    },
    {
      "id": "travel-provider-rate-scale",
      "section": "Travel provider",
      "decision": "Batching is bounded sequential/paced, never concurrent -- no async/concurrency subsystem was introduced. Google's documented 3,000-elements-per-minute rate limit and 625-element-per-request cap are treated as time-sensitive vendor facts requiring re-verification, not permanent guarantees. Real operator-scale routing cost/latency remains unproven. The underlying optimizer-side O(trips^2)-style pair growth (docs/PROJECT_DECISIONS.md's sample-datasets Discoveries section) is not solved by this stage -- batching reduces HTTP round-trips for a given pair count, it does not reduce the pair count itself.",
      "rationale": "Honest scope boundary: this stage makes routing lookups cheap and fast for a given schedule size; it does not make the scheduling architecture scale to arbitrarily large operator fleets."
    },
    {
      "id": "travel-provider-cache-design",
      "section": "Travel provider",
      "decision": "In-process, provider-instance-scoped cache only -- no Redis or persistent cache. Positive TTL 24h, negative TTL 5min (unavailable routes ARE negatively cached). Cache key: origin/destination coordinates, routing mode, provider version. Departure time is intentionally absent from the key because V1 uses static/TRAFFIC_UNAWARE routing only.",
      "rationale": "Matches the measured redundancy this stage found (repeated identical pair lookups across pairings within one schedule() run) without adding distributed-cache infrastructure no current deployment needs."
    },
    {
      "id": "travel-provider-failure-handling",
      "section": "Travel provider",
      "decision": "Every failure mode -- timeout, transient provider failure (5xx/connection error), 429 rate-limit exhaustion, permanent 4xx, no route found, missing/failed matrix cell, malformed response, and exhausted prefetch operation budget -- becomes the existing, unmodified TravelTimeUnavailableError. No travel time is ever fabricated.",
      "rationale": "Preserves the single coherent 'could not produce an estimate' failure contract constraints.py/optimizer.py/independent_validator.py/explanations.py already rely on -- confirmed to require zero downstream code changes."
    },
    {
      "id": "travel-provider-timeout-retry-bounds",
      "section": "Travel provider",
      "decision": "10s per-request timeout (3s connect), up to 3 attempts with capped exponential backoff (Retry-After honored but capped at 10s), and a 120s overall prefetch() operation deadline (DISPATCH_TRAVEL_PROVIDER_MAX_OPERATION_SECONDS) beyond which unresolved pairs are negatively cached rather than awaited further.",
      "rationale": "Guarantees a per-request timeout x retry count x many chunks can never compose into an effectively unbounded schedule-generation wait."
    },
    {
      "id": "travel-provider-security-config",
      "section": "Travel provider",
      "decision": "DISPATCH_GOOGLE_ROUTES_API_KEY is required and fails loudly (MissingApiKeyError) at provider construction if unset. No real key is committed anywhere; .env.example carries only the empty variable name. The key is never logged, including in error messages.",
      "rationale": "Matches CLAUDE.md's no-fake-functionality principle -- the provider never silently falls back to a fake/degraded mode when misconfigured."
    },
    {
      "id": "travel-provider-not-live-verified",
      "section": "Travel provider",
      "decision": "GoogleRoutesTravelTimeProvider is implemented and tested against mocked HTTP behavior only (29 production-travel tests, 5 optimizer batching-regression tests, full backend suite 258 passed/9 deselected, opt-in benchmark suite 8/8 passed). It has NOT been live-verified against the real Google Routes API -- no DISPATCH_GOOGLE_ROUTES_API_KEY was configured during this stage, so the opt-in live_provider-marked smoke test skipped rather than passed. It must not be described as live-verified, production-proven, or pilot-ready.",
      "rationale": "The absence of a locally configured API key is not evidence of successful live validation; claiming otherwise would misrepresent what was actually tested. Live verification is recorded as a new, explicitly unchecked MVP-pilot-gate requirement."
    },
    {
      "id": "app-services-is-the-orchestration-boundary",
      "section": "Application services",
      "decision": "dispatch_api.services is the product-facing orchestration boundary for consequential scheduling workflows. Future HTTP/API, CLI, vendor-connector, and agent/tool-adapter callers must use it rather than reproducing input-validation -> optimizer -> independent-validator -> explanations sequencing independently.",
      "rationale": "One orchestration path prevents human and future agent/tool paths from drifting or duplicating sequencing logic, matching the project's existing agent-ready-shared-services decision."
    },
    {
      "id": "app-services-shared-command-distinct-results",
      "section": "Application services",
      "decision": "ScheduleCommand is shared by generate_schedule and simulate_schedule (their input data is identical). GenerateScheduleResult and SimulationResult remain distinct public types sharing only a private base -- never merged into one type with a boolean flag.",
      "rationale": "A future approval/execution workflow must never be able to accidentally treat a simulation result as an operationally generated proposal; the type distinction enforces that by construction, not convention."
    },
    {
      "id": "app-services-generate-and-simulate-mechanically-equivalent",
      "section": "Application services",
      "decision": "generate_schedule and simulate_schedule currently execute the identical pipeline, because no persistence/execution layer exists yet for them to diverge on. No fake write layers, fake transaction objects, or no-op dry_run flags were added to manufacture a difference that doesn't exist yet.",
      "rationale": "The type-level distinction (see app-services-shared-command-distinct-results) is what lets future execution/approval flows evolve safely; inventing runtime behavior differences now would be complexity with nothing real to justify it."
    },
    {
      "id": "app-services-validation-gate-order",
      "section": "Application services",
      "decision": "Both generate_schedule and simulate_schedule follow one fixed order: resolve correlation ID, IV1-IV9 input validation (before the optimizer runs), optimizer.schedule(), independent_validator.validate_schedule_or_raise() (unconditional -- no successful result can exist after a validation failure), explanations.explain_result() (only reached after validation succeeds), then metadata/fingerprint assembly.",
      "rationale": "Explanations must never run on a schedule that failed independent validation; making this a structural property of the pipeline (not a caller convention) satisfies the carried-forward independent-validation-gate requirement at the application-service boundary."
    },
    {
      "id": "app-services-explanations-downstream-only",
      "section": "Application services",
      "decision": "dispatch_api.services never generates, modifies, or supplements an explanation fact itself -- it only calls the existing, unmodified explain_result() and passes its output through unchanged.",
      "rationale": "Matches explanations.py's own established rule that it is strictly downstream of schedule() and never a source of scheduling truth."
    },
    {
      "id": "app-services-provider-injected-not-constructed",
      "section": "Application services",
      "decision": "TravelTimeProvider is passed into generate_schedule/simulate_schedule as an explicit function argument. No concrete provider, including GoogleRoutesTravelTimeProvider, is ever constructed inside dispatch_api.services.",
      "rationale": "Provider/config composition belongs to a future bootstrap/API/dependency-injection boundary, not business/service logic; keeps this layer vendor-agnostic exactly like optimizer.py/constraints.py already are."
    },
    {
      "id": "app-services-direct-optimizer-call-policy",
      "section": "Application services",
      "decision": "Direct optimizer.schedule() calls remain allowed in optimizer unit tests, benchmarks, and other explicitly internal deterministic-core testing. Future product-facing callers (HTTP/API routes, CLI product workflows, UI backend operations, vendor-connector-triggered workflows, agent/MCP/tool adapters) must call dispatch_api.services instead. No source-grep/static enforcement test was added this stage, since no real product-facing caller exists yet to test against.",
      "rationale": "A bypass-prevention test with no real target would test a hypothetical, not actual code; enforcement is added when the first real caller is built, per docs/specs/application-services.md decision D10."
    },
    {
      "id": "app-services-no-idempotency-yet",
      "section": "Application services",
      "decision": "No idempotency keys were added this stage. Neither generate_schedule nor simulate_schedule writes anything, so both are already idempotent by construction (identical input produces identical output).",
      "rationale": "Idempotency keys guard against duplicate application of a write on retry; deferred to the future persistence/API stage where an actual write operation will need one."
    },
    {
      "id": "app-services-no-general-contract-version",
      "section": "Application services",
      "decision": "No general contract_version field was added to ScheduleCommand/GenerateScheduleResult/SimulationResult. Only the fingerprint canonicalization format itself carries an explicit internal version (FINGERPRINT_SCHEMA_VERSION), independent of any public contract-version concern.",
      "rationale": "Nothing consumes a general contract-version field yet; the service types can evolve under normal versioned API work later. Fingerprints needed their own explicit version now because they may be persisted or used for approval binding, a narrower and more concrete need."
    },
    {
      "id": "app-services-correlation-id-rules",
      "section": "Application services",
      "decision": "CorrelationId defaults to a random UUID4, generated at the very start of the service call. A caller-supplied value is accepted if non-blank; a blank/whitespace-only value is rejected before any other pipeline step. Every application-level error and every successful result carries it. It never affects deterministic scheduling and never affects input/proposal fingerprints -- neither fingerprint function accepts it as an input.",
      "rationale": "Correlation IDs identify one invocation, not one input's content; conflating the two would make it impossible to tell a repeated identical request from a single call, and would make caching/dedup keys unstable across otherwise-identical calls."
    },
    {
      "id": "app-services-input-fingerprint-semantics",
      "section": "Application services",
      "decision": "compute_input_fingerprint is a SHA-256 digest over an explicit canonical serialization of SchedulingRequest content only -- stable across processes and dict/set iteration order, independent of correlation_id and generated_at. It is NOT a complete external \"data version\": it does not bind a persisted routing snapshot, provider cache contents, vendor response provenance, or external database versioning, because none of that infrastructure exists yet.",
      "rationale": "Python's hash()/repr()/pickle are not stable across processes; an explicit canonical serialization is required for a fingerprint meant to be compared across separate runs. The limitation is stated honestly rather than letting the fingerprint imply more completeness than it has."
    },
    {
      "id": "app-services-proposal-fingerprint-semantics",
      "section": "Application services",
      "decision": "compute_proposal_fingerprint binds, at minimum: the fingerprint schema version, input_fingerprint, the accepted objective-set identifier, and canonical SchedulingResult content. It excludes correlation_id, generated_at, and any transient logging metadata. It is a content-identity mechanism only -- not a digital signature, tamper evidence, authentication, or authorization, and is not cryptographically signed this stage.",
      "rationale": "The same request producing the same schedule under the same objective semantics must always yield the same proposal fingerprint, and any changed assignment/timing/exception must change it -- exactly what a future approval-binding mechanism needs, without overclaiming security properties it doesn't have."
    },
    {
      "id": "app-services-fingerprint-schema-version",
      "section": "Application services",
      "decision": "FINGERPRINT_SCHEMA_VERSION = \"v1\" is included in both fingerprints' preimages.",
      "rationale": "If canonicalization ever changes, an old and a new fingerprint must never silently claim the same semantics -- an explicit version guarantees that regardless of any other contract-versioning decision."
    },
    {
      "id": "app-services-objective-set-identifier",
      "section": "Application services",
      "decision": "OBJECTIVE_SET_IDENTIFIER = \"dispatch-scheduling-so1-so2-v1\" truthfully identifies the current, only accepted objective set (SO1 maximum scheduled trips, SO2 minimum appointment lateness -- no SO3) and participates in proposal-fingerprint identity.",
      "rationale": "A stable, specific identifier (rather than a loose label like \"SO1+SO2\") is required because it is part of what the proposal fingerprint binds; changing the accepted objective semantics later requires a new identifier, never silently reusing this one."
    },
    {
      "id": "comparison-pure-independent-boundary",
      "section": "Proposal comparison",
      "decision": "compare_proposals(baseline: GenerateScheduleResult | SimulationResult, candidate: GenerateScheduleResult | SimulationResult) -> ProposalComparison is pure, deterministic, and side-effect-free. It never re-runs optimizer.schedule(), never mutates either input, and never recomputes or regenerates a fingerprint. It is independent of simulate_schedule/generate_schedule -- no combined simulate_and_compare service was added; callers compose generate_schedule/simulate_schedule with compare_proposals themselves.",
      "rationale": "A comparison operation must never become a second place scheduling decisions are made or proposals are silently altered; keeping it a pure function over already-produced results preserves the deterministic core's single-source-of-truth boundary."
    },
    {
      "id": "comparison-validation-trust-boundary",
      "section": "Proposal comparison",
      "decision": "compare_proposals never re-runs independent_validator.validate_schedule. It defensively raises InvalidProposalForComparisonError only when either input's retained validation.valid is False -- structurally unreachable through normal typed usage, since GenerateScheduleResult/SimulationResult are only constructible after passing that gate at the application-service boundary.",
      "rationale": "Re-running independent validation here would duplicate real validation logic for no benefit; the type boundary established by the application-services stage already proves the result passed it."
    },
    {
      "id": "comparison-facts-vs-preference-separation",
      "section": "Proposal comparison",
      "decision": "Factual metric deltas and typed assignment/exception change facts are always computed and returned, even for proposals built from different underlying SchedulingRequest content. Only objective (SO1/SO2) preference is withheld when the two proposals are not comparable.",
      "rationale": "Comparing genuinely different inputs (e.g. a what-if proposal against the current real one) is a legitimate, intended use case; blocking factual output entirely on any mismatch would defeat much of the capability's purpose."
    },
    {
      "id": "comparison-comparability-gate",
      "section": "Proposal comparison",
      "decision": "ProposalCompatibility.comparable_for_objective_preference requires all four: same_input_fingerprint, same_objective_set, same_operating_day, and same_fingerprint_schema_version. Any mismatch yields ProposalPreference.NOT_COMPARABLE with typed ComparisonCompatibilityCode reasons -- a different-input comparison is never described as an SO1/SO2 win.",
      "rationale": "A silent apples-to-oranges preference judgment would be actively misleading to a dispatcher or future agent caller; withholding preference (while still returning factual deltas) is the honest behavior."
    },
    {
      "id": "comparison-so1-so2-lexicographic-order",
      "section": "Proposal comparison",
      "decision": "When comparable, SO1 (scheduled_count, higher preferred) is decided first; SO2 (total_appointment_lateness_seconds, lower preferred) is consulted only when SO1 is exactly tied; OBJECTIVE_TIE otherwise. No other metric (vehicle count, driver count, elapsed time, exception count) ever breaks the tie, and no SO3 is introduced.",
      "rationale": "Must exactly match the only currently accepted objective set (see phase-3d-slice-2-objective and app-services-objective-set-identifier); an unapproved tie-breaker or a new SO3 would silently change accepted scheduling semantics from a comparison layer that is supposed to be strictly downstream of them."
    },
    {
      "id": "comparison-metric-set",
      "section": "Proposal comparison",
      "decision": "Supported factual metrics: scheduled_count, unscheduled_count, total_trip_count, coverage_percent, total_appointment_lateness_seconds, max_appointment_lateness_seconds, late_trip_count, vehicles_used_count, drivers_used_count, total_assignment_elapsed_seconds. total_assignment_elapsed_seconds is sum(scheduled_dropoff_time - scheduled_pickup_time) across assignments and may include dwell/service time; it must never be described as travel time, driving time, loaded kilometres/time, or deadhead. No distance, deadhead, fleet-utilization, overtime, cost, or emissions metric was added -- none of that data is truthfully computable from data retained on GenerateScheduleResult/SimulationResult.",
      "rationale": "Every metric must be honestly derivable from already-retained result data alone; a mislabeled or fabricated metric would mislead a future dispatcher, UI, or agent reader relying on it as fact."
    },
    {
      "id": "comparison-change-models",
      "section": "Proposal comparison",
      "decision": "Assignment changes use typed, deterministic AssignmentChangeCode facts (UNCHANGED, VEHICLE_CHANGED, DRIVER_CHANGED, PICKUP_TIME_CHANGED, DROPOFF_TIME_CHANGED, SCHEDULED_TO_UNSCHEDULED, UNSCHEDULED_TO_SCHEDULED, STILL_UNSCHEDULED); multiple codes may co-occur on one trip, always returned in fixed declaration order. Exception changes (scoped only to trips unscheduled in both proposals) use ExceptionReasonChangeCode (UNCHANGED_REASON, REASON_ADDED, REASON_REMOVED, REASON_SET_CHANGED) derived from UnscheduledReasonCode sets, never from human-readable prose. Neither model infers or claims causality. Both change lists are sorted by trip_id for deterministic ordering.",
      "rationale": "Matches dispatch_api.explanations' own established no-causality, typed-fact convention; deterministic ordering is required so identical inputs always produce an identical, testable ProposalComparison."
    },
    {
      "id": "comparison-identity-fields-copied-not-recomputed",
      "section": "Proposal comparison",
      "decision": "ProposalComparison carries COMPARISON_SCHEMA_VERSION = \"v1\" plus baseline/candidate input_fingerprint, proposal_fingerprint, objective_set, and correlation_id -- every one copied verbatim from each input's own metadata, never recomputed or regenerated. compare_proposals mints no new correlation ID for the comparison call itself.",
      "rationale": "Matches the application-services stage's fingerprint semantics (content-identity only, established once at proposal-generation time, never mutated after the fact); a pure comparison call has no independent request identity worth inventing."
    },
    {
      "id": "comparison-no-llm-summary-yet",
      "section": "Proposal comparison",
      "decision": "compare_proposals returns only typed facts -- no natural-language or LLM-generated comparison summary is produced this stage. Turning these facts into a sentence a human or agent reads is explicitly deferred to a future presentation/UI/agent layer.",
      "rationale": "Matches the project's no-LLM-scheduling-decision principle (agent-ready-no-llm-decisions) and dispatch_api.explanations' existing 'downstream only' precedent."
    },
    {
      "id": "api-http-versioning",
      "section": "Scheduling API",
      "decision": "/v1/... path versioning is the HTTP contract version only, independent of FINGERPRINT_SCHEMA_VERSION, COMPARISON_SCHEMA_VERSION, OBJECTIVE_SET_IDENTIFIER, and the Alembic migration revision. All may coincide by accident, never by coupling.",
      "rationale": "An HTTP breaking change, a canonicalization change, a comparison-shape change, and a new accepted objective set are four unrelated events; conflating their version identifiers would make an unrelated change look like a breaking one, or vice versa."
    },
    {
      "id": "api-approved-endpoints",
      "section": "Scheduling API",
      "decision": "Exactly four endpoints this stage: POST /v1/schedules/generate, POST /v1/schedules/simulate, POST /v1/schedules/compare, GET /healthz. No GET-by-id proposal read-back endpoint and no readiness/deep-dependency probe were added.",
      "rationale": "Matches docs/BUILD_PLAN.md's api-stage checklist exactly; a read-back endpoint and deep health probing were judged premature without a demonstrated need."
    },
    {
      "id": "api-controllers-transport-only",
      "section": "Scheduling API",
      "decision": "dispatch_api.api controllers are transport-only: each route handler calls exactly one dispatch_api.services function (or, for /healthz, nothing) and never imports dispatch_api.optimizer or calls independent_validator.validate_schedule*/explanations.explain_result directly -- enforced by a static AST-based tripwire test. HTTP DTOs, domain models (dispatch_api.models), application-service types (dispatch_api.services.types), and persistence ORM models (dispatch_api.api.persistence.models) are four separate layers, never fused into one.",
      "rationale": "This is the first real product-facing caller dispatch_api.services was built for; the tripwire is the concrete enforcement docs/specs/application-services.md section 12 (decision D10) deferred to 'the first API/CLI stage.' Plain typed-data imports (ValidationResult, SchedulingExplanation, etc.) from independent_validator/explanations remain allowed -- dispatch_api.services.types itself imports the same types for its own field annotations, so reconstructing/serializing that same already-approved contract is not a boundary violation; only invoking the core's orchestration functions from a controller is."
    },
    {
      "id": "api-immutable-proposals",
      "section": "Scheduling API",
      "decision": "A successful generate/simulate call creates one new, immutable, permanently-retained proposals row and returns 201. No mutable 'schedule' aggregate or version-increment concept exists yet -- proposal_version is a constant 1 this stage, present on every row so a future revision system does not require a schema migration to introduce it.",
      "rationale": "That concept -- typed, traceable operator changes to an existing schedule followed by revalidation/re-simulation -- is docs/BUILD_PLAN.md's own later manual-overrides stage, not this one; inventing it now would be premature."
    },
    {
      "id": "api-compare-trust-boundary",
      "section": "Scheduling API",
      "decision": "POST /v1/schedules/compare accepts only server-issued proposal IDs (baseline_proposal_id, candidate_proposal_id). The server loads both canonical persisted proposals, reconstructs trusted GenerateScheduleResult/SimulationResult objects from that storage, and calls dispatch_api.services.compare_proposals() -- a client-submitted SchedulingResult/SchedulingExplanation payload is never accepted or trusted as proposal fact. Unknown proposal IDs return 404 PROPOSAL_NOT_FOUND. Comparison results are computed on demand and are not persisted; only an audit_events row records that the comparison happened.",
      "rationale": "Accepting inline client-supplied schedule/explanation data would let a caller fabricate a 'genuine-looking' comparison (e.g. forged appointment-lateness figures); reconstructing from the server's own canonical storage preserves compare_proposals' deterministic trust boundary. No comparisons table was added since nothing yet reads a past comparison back by id."
    },
    {
      "id": "api-persistence-schema",
      "section": "Scheduling API",
      "decision": "Four tables only: scheduling_requests, proposals, idempotency_records, audit_events. No users/companies/fleet/trips CRUD tables. Persisted payloads use canonical JSON-compatible serialization (never pickle). Identical input fingerprints may share one immutable scheduling_requests row (dedup keyed by input_fingerprint; never overwritten in place). PostgreSQL is the production database; SQLAlchemy 2.x plus Alembic is the persistence/migration stack; SQLModel is not used, keeping ORM models independent of HTTP DTOs.",
      "rationale": "Minimum canonical scope for what this stage's checklist actually requires; a full CRUD schema for entities no current caller needs would be exactly the premature abstraction CLAUDE.md forbids. SQLModel was declined specifically to keep storage and HTTP-contract concerns separable, matching the project's existing layering discipline."
    },
    {
      "id": "api-canonical-serialization-shared",
      "section": "Scheduling API",
      "decision": "Canonicalization logic (previously private inside fingerprint.py) now lives in a new internal module, dispatch_api.services.canonical (canonicalize/canonical_json/sha256_hex) -- not exported from dispatch_api.services.__init__. fingerprint.py and dispatch_api.api.persistence both use it, so there is exactly one canonical serialization definition. A regression test proves compute_input_fingerprint/compute_proposal_fingerprint produce byte-identical output, on fixed sample inputs, before and after the refactor.",
      "rationale": "Persisted payloads must always match exactly what was fingerprinted, with no drift between 'what we hashed' and 'what we stored' -- reusing the one existing definition guarantees that. Kept internal rather than a public services export since no genuine external caller needs it yet."
    },
    {
      "id": "api-idempotency-race-safety",
      "section": "Scheduling API",
      "decision": "Idempotency-Key is a separate, optional HTTP header (distinct from Correlation-ID) for /generate and /simulate only. Same key + same canonical request (compute_input_fingerprint) replays the original successful response with no recomputation; same key + a different request returns 409 IDEMPOTENCY_KEY_CONFLICT. The (idempotency_key, endpoint) primary key plus a conditional UPDATE ... WHERE settled = false are the sole concurrency authority -- never an in-memory check -- so two concurrent requests with the same key can never both create independent proposals. Retention is 24 hours with lazy expiry; no cron/background worker/cleanup daemon was added.",
      "rationale": "A process-local guard would not hold across multiple workers/processes; the database's own constraint and row-level locking are the only authority that does. 24h/lazy-expiry is an explicit MVP operational choice, not a permanent retention policy -- revisiting it later needs only a different constant, not an architecture change."
    },
    {
      "id": "api-correlation-id-mechanism",
      "section": "Scheduling API",
      "decision": "Correlation-ID is the one canonical HTTP header (both request and response use the same name -- no separate X-prefixed response-only variant). If supplied and non-blank, it is passed into ScheduleCommand.correlation_id for generate/simulate; if absent, the HTTP layer never mints its own UUID4 for these two endpoints -- the service layer's own existing default applies. compare_proposals has no correlation_id parameter (unchanged); a request-level Correlation-ID is still resolved for its audit event and response header, but is never passed into compare_proposals() itself. Idempotency-Key and Correlation-ID remain fully independent concepts.",
      "rationale": "Duplicating ID-generation logic across the HTTP layer and the already-approved service layer (app-services-correlation-id-rules) would create two competing sources of truth for the same value; passing None through preserves the service layer's existing default as the single source of truth."
    },
    {
      "id": "api-audit-and-transaction-atomicity",
      "section": "Scheduling API",
      "decision": "One durable audit_events row per HTTP operation outcome is sufficient this stage. caller_type is always \"http_api\"; actor_id is always NULL (no authenticated identity is fabricated -- the column exists, nullable, for a future access-control stage to populate). Successful proposal persistence + audit row + idempotency settlement commit atomically in one transaction; if any required write fails, the whole transaction rolls back and the response is 500 PERSISTENCE_FAILED -- a client is never told \"proposal created\" when the canonical record did not durably commit. Failure-observation auditing (recording that a definitive client/service error already happened) is best-effort: if that audit write itself fails, the caller still receives the original, already-determined error unchanged, never a misleading 500 substituted for a valid 422.",
      "rationale": "These are two different rules and must not be conflated: a successful write must never be reported without its audit trail durably existing (matches docs/ARCHITECTURE.md's auditability requirement literally), while an already-failed operation's own audit record is a nice-to-have observability fact, not something worth corrupting the caller's real response over."
    },
    {
      "id": "api-error-envelope-and-security",
      "section": "Scheduling API",
      "decision": "One stable, typed error envelope ({\"error\": {code, message, correlation_id, details}}) with a fixed table of machine-readable codes. No stack trace, SQL statement, httpx/Google Routes internal, credential, or raw str(exc)/repr(exc) of an untyped exception is ever exposed -- continuing docs/specs/application-services.md section 11's existing guarantee at the HTTP layer. A 5MB request-body cap is enforced by ASGI-level middleware before any route handler, service call, or database work runs. Every request DTO rejects unknown fields (Pydantic extra=\"forbid\"). No authentication, user, or API-key scheme was invented this stage.",
      "rationale": "A caller must never learn more about internal failure detail than the six typed dispatch_api.services errors already expose; fabricating auth/users before the access-control stage's own approved spec would be exactly the premature, unapproved capability CLAUDE.md forbids."
    },
    {
      "id": "api-travel-provider-composition",
      "section": "Scheduling API",
      "decision": "GoogleRoutesTravelTimeProvider is constructed exactly once, at a single application-startup composition root (dispatch_api.api.dependencies), and injected into every request handler via FastAPI's Depends -- never constructed inside a route handler's own business code. Every test in apps/api/tests/api/ injects FakeTravelTimeProvider through FastAPI's dependency-override mechanism; the default suite makes no real network call.",
      "rationale": "Matches the already-approved app-services-provider-injected-not-constructed decision: dispatch_api.services itself still only accepts an injected TravelTimeProvider, and the API layer is exactly the 'future bootstrap/dependency-injection boundary' that decision anticipated."
    },
    {
      "id": "database-stage-closes-on-completion-not-new-capability",
      "section": "Database stage persistence completion",
      "decision": "The database stage closes based on repository reality: the api stage already delivered this stage's independently actionable core persistence (PostgreSQL production database, SQLAlchemy 2.x, Alembic migrations, scheduling_requests/proposals/idempotency_records/audit_events, immutable proposal persistence, atomic transaction/audit semantics, PostgreSQL integration coverage). The database stage's own work, found by a dedicated stage-gap analysis (docs/specs/database-persistence-completion.md), was narrowly scoped to fixing and permanently proving what the api stage already committed to -- not a new capability. This closeout does not imply approval persistence, execution persistence, authenticated actor/caller identity, or persisted routing/external-data snapshots exist; none were added.",
      "rationale": "Honest closeout requires distinguishing 'this stage delivered new scope' from 'this stage finished proving scope another stage already delivered' -- conflating the two would misrepresent what was actually built when, and could let approval/execution/identity work get silently pulled into database merely to make the stage look complete."
    },
    {
      "id": "database-idempotency-expiry-state-machine",
      "section": "Database stage persistence completion",
      "decision": "claim_idempotency_key is a non-recursive, three-branch state machine. (A) No existing row: attempt a fresh INSERT; if a concurrent INSERT wins, re-read once (non-recursively) and evaluate the branches below against that authoritative state. (B) Existing, unexpired row: settled + same request fingerprint -> replay; settled + different fingerprint -> IdempotencyConflict (409); unsettled -> proceed without a fresh write (unchanged, pre-existing approved behavior). (C) Existing, expired row: reclaim atomically in place via a conditional UPDATE ... WHERE idempotency_key = ? AND endpoint = ? AND expires_at <= ?; affected-row-count decides the winner; the losing caller re-reads authoritative DB state once and applies branch (B)'s logic to it -- never a second write attempt of its own, never recursion. On a successful reclaim: request_input_fingerprint -> the new request's fingerprint, settled -> false, response_status -> NULL, response_body_json -> NULL, proposal_id -> NULL, created_at -> now, expires_at -> a fresh 24h window. idempotency_key and endpoint are never touched -- the same physical row is reused, not delete-then-insert. No stale response or proposal state survives reuse.",
      "rationale": "Fixes a genuine bug (docs/specs/database-persistence-completion.md section 1): the prior implementation fell through to an INSERT against a still-existing expired primary key, raising IntegrityError on every attempt and recursing into the identical state until RecursionError, surfacing as 500 INTERNAL_ERROR instead of the already-approved contract ('after expiry, a reused key is treated as brand new'). The fix is scoped to exactly this one function; unexpired-row semantics (branch B) are structurally unchanged."
    },
    {
      "id": "database-idempotency-expiry-concurrency",
      "section": "Database stage persistence completion",
      "decision": "The database remains the sole concurrency authority for expired-key reclaim -- no in-memory lock exists. Two concurrent reclaim attempts against the same expired row cannot both believe they independently own the fresh claim: the conditional UPDATE ... WHERE expires_at <= now plus affected-row-count winner detection is the same mechanism shape already established and verified for settle_idempotency_key's own WHERE settled = false pattern. Implementation detail discovered while delivering the fix, not a new product capability: SQLAlchemy's default synchronize_session=\"evaluate\" mode re-evaluates a bulk UPDATE's WHERE clause in Python against session-tracked objects, which hit the same naive-vs-aware datetime mismatch this file's existing _as_aware_utc helper already works around for reads (SQLite's dialect does not round-trip tzinfo). Fixed with execution_options={\"synchronize_session\": False} on that one statement -- the real SQL-level comparison, executed by the database engine against actual column values, was never affected; every caller already re-reads fresh state immediately afterward, so no in-session object synchronization was ever needed there.",
      "rationale": "Reusing the exact mechanism shape already proven for settlement avoids inventing a second concurrency pattern for a structurally identical problem. The synchronize_session fix is the smallest change that resolves the Python-side re-evaluation obstacle without altering the real database-level guarantee the design depends on."
    },
    {
      "id": "database-migration-regression-coverage",
      "section": "Database stage persistence completion",
      "decision": "apps/api/tests/api/test_migrations.py permanently verifies, against a throwaway SQLite database: alembic upgrade head (asserting the actual current head revision and that all four tables exist), alembic downgrade -1 (asserting no head revision and that none of the four tables exist -- the only migration's down_revision is None, so downgrading it fully reverts to the pre-migration state), then alembic upgrade head again (asserting head/table state once more). This is the file the original docs/specs/scheduling-api.md file plan named but never created; it replaces reliance on manual-only migration verification. The existing opt-in PostgreSQL live_db migration coverage (test_migration_applies_cleanly_to_a_clean_postgres_database) is unchanged and was re-run successfully against a real local PostgreSQL 17 instance during this stage.",
      "rationale": "A permanent, automated regression test catches a future migration silently breaking the downgrade path; manual verification (as performed at api-stage closeout) proves a point in time, not an ongoing guarantee."
    },
    {
      "id": "database-scheduling-request-dedup-coverage",
      "section": "Database stage persistence completion",
      "decision": "Two distinct generate operations with byte-identical SchedulingRequest content (no shared Idempotency-Key) are now directly regression-tested to produce exactly one scheduling_requests row and two distinct proposals rows, both referencing that same input_fingerprint -- proven at the HTTP level and, separately, via a repository-level two-session interleaving test of upsert_scheduling_request. No new dedup mechanism was introduced: the existing SAVEPOINT + primary-key-uniqueness design was already correct and is reused unchanged.",
      "rationale": "The database-stage gap analysis found this guarantee was already true by design and exercised only as a side effect of other tests, never asserted directly -- closing that direct-proof gap does not require redesigning a mechanism that was already sound."
    },
    {
      "id": "csv-import-stage-closes-on-connector-boundary-only",
      "section": "CSV import connector",
      "decision": "The csv-import stage closes on the strength of the connector boundary it delivers, not on durable persistence. dispatch_api.connectors.csv.import_csv_bundle satisfies 'preserve external source IDs and import provenance for later reconciliation' by returning typed ImportProvenance/RowProvenance on every call -- this is preservation through the connector's own result contract, not durable database storage. No persisted-provenance table, upload endpoint, or other caller was added this stage, and none is claimed to exist.",
      "rationale": "Adding persistence without a real caller to write through would create premature schema/workflow coupling (the same reasoning already applied at the api/database stages to approval/execution persistence). The connector boundary is the independently actionable, testable unit this stage owns; durable storage is owned by whichever future stage adds an actual upload/import workflow."
    },
    {
      "id": "csv-import-connector-boundary",
      "section": "CSV import connector",
      "decision": "CSV is an inbound adapter only. CSV-specific concepts (rows, headers, filenames, line numbers, parsing errors) never enter the optimizer, constraints, independent validator, explanations, or dispatch_api.services -- enforced by a static tripwire test that dispatch_api/connectors/csv/*.py never imports dispatch_api.optimizer or dispatch_api.services (or any LLM SDK). The connector's only successful output is the existing, unmodified SchedulingRequest.",
      "rationale": "Matches the already-approved docs/ARCHITECTURE.md 'Existing-system connectors' principle exactly; a connector that could reach the deterministic core outside dispatch_api.services would reopen the bypass the application-services and api stages already closed off."
    },
    {
      "id": "csv-import-bundle-format",
      "section": "CSV import connector",
      "decision": "V1 CSV import is multiple fixed-schema files, not a ZIP, multi-section CSV, or XLSX. Required: metadata.csv, trips.csv, vehicles.csv, drivers.csv, pairings.csv. Optional: vehicle_type_compatibility.csv. Column names are exact-match, case-sensitive, documented in docs/specs/csv-import.md section 3 -- no fuzzy matching, no AI column inference, no user-configurable mapping UI.",
      "rationale": "Operators already tend to hold trip/vehicle/driver data as separate spreadsheets; one file per entity type needs no custom bundling format and keeps the connector's dependency surface to stdlib csv only. XLSX/ZIP were explicitly out of scope for the smallest useful first import workflow."
    },
    {
      "id": "csv-import-parsing",
      "section": "CSV import connector",
      "decision": "Parsing uses Python's stdlib csv module only -- no pandas/openpyxl/polars/pyarrow was added. Every import runs two ordered passes: a structural pass (primitive parsing, coordinate range, enum/datetime validation, duplicate-ID and reference detection, field-length checks) across every file, accumulating every error found; only if that pass is completely clean does a canonical pass construct one SchedulingRequest and call the existing, unmodified dispatch_api.validation.validate_scheduling_request() -- IV1-IV9 logic is never reimplemented inside the connector. Each canonical InputValidationError is mapped back to its exact source row via an internal id-to-provenance table built during the structural pass; a violation with no current InputValidationError branch lacking an attached trip_id/vehicle_id/driver_id would need a genuinely request-level report, never a fabricated row number -- a static test proves every existing branch attaches one of those three IDs today.",
      "rationale": "Separating structural from canonical validation, and running canonical validation only once structural parsing is fully trustworthy, prevents the same underlying problem from being reported twice and keeps the connector from ever duplicating IV1-IV9's authoritative logic."
    },
    {
      "id": "csv-import-failure-semantics",
      "section": "CSV import connector",
      "decision": "Import is all-or-nothing. The importer accumulates as many deterministic row-level and import-level errors as it safely can in one pass, but CsvImportResult.scheduling_request is None whenever any structural or canonical error exists -- no bad trip/vehicle/driver/pairing row is ever silently dropped in favor of scheduling the remainder, and no partial SchedulingRequest is ever returned.",
      "rationale": "Silently dropping a malformed row and proceeding with the rest is dangerous in transportation operations (a missing trip is a missed pickup) -- the smaller failure mode is rejecting the whole import with full diagnostic detail, not guessing which rows are safe to keep."
    },
    {
      "id": "csv-import-datetime-rules",
      "section": "CSV import connector",
      "decision": "Every CSV datetime column requires full ISO-8601 with an explicit UTC offset (e.g. 2026-08-28T09:30:00-04:00 or the Z suffix); a naive result (Python's datetime.fromisoformat parses an offset-less string successfully, but naive) is explicitly rejected via a tzinfo-is-None check before ever reaching Trip/Vehicle/Driver construction. No timezone is inferred from host machine, operator locale, operating_day, filename, or deployment environment. metadata.csv's operating_day additionally requires a strict YYYY-MM-DD regex prefilter before calling date.fromisoformat, because Python 3.11+'s date.fromisoformat is more lenient than the approved contract (it also accepts compact YYYYMMDD) and would otherwise silently accept an undocumented format.",
      "rationale": "Matches the domain model's actual, unconditional requirement that every Trip/Vehicle/Driver datetime field be timezone-aware (_to_aware_utc raises ValueError on a naive value) -- the connector must catch this itself to produce a clean row-level error instead of an unhandled construction-time exception. The date prefilter closes a real leniency gap discovered during implementation, not a design change to the approved YYYY-MM-DD contract."
    },
    {
      "id": "csv-import-coordinate-validation",
      "section": "CSV import connector",
      "decision": "Every latitude/longitude CSV cell is validated in two steps: it must parse as a float, and the parsed value must fall within a physically valid range (-90.0 to 90.0 latitude, -180.0 to 180.0 longitude). Either failure is INVALID_COORDINATE. This is primitive geographic-data validity at the connector boundary only -- no geocoding, address validation, road-network validation, country bounding boxes, zero-coordinate rejection, or GPS-precision rule was added, and core domain/optimizer validation is unchanged.",
      "rationale": "Modifies the original spec proposal (parse-only) per explicit approval: a successfully-parsed but physically impossible coordinate (e.g. latitude 200) is still bad data worth catching deterministically at import time, without inventing any new domain-level Location validation rule that doesn't exist elsewhere in the codebase."
    },
    {
      "id": "csv-import-source-id-strategy",
      "section": "CSV import connector",
      "decision": "CSV source IDs are used directly as canonical TripId/VehicleId/DriverId -- no hashing, UUID-wrapping, or namespacing. These IDs are identities within the imported SchedulingRequest/bundle only. They are explicitly not claimed to be globally unique across different operators, different imports, or different operating days, and are not claimed to be durable cross-system identities. External identity/provenance remains separately represented by RowProvenance.source_entity_id, never folded into the canonical ID itself.",
      "rationale": "TripId/VehicleId/DriverId are unconstrained NewType(str) values that nothing in the codebase treats as globally unique across different SchedulingRequests -- they are only ever compared within one request/result. Direct reuse is therefore safe under current architecture and avoids inventing an internal-ID indirection layer with no current caller. A future multi-operator reconciliation model requiring globally namespaced identity is out of scope and would need its own separately approved change."
    },
    {
      "id": "csv-import-provenance-contract",
      "section": "CSV import connector",
      "decision": "ImportProvenance and RowProvenance are typed connector outputs only, returned on every import_csv_bundle call (including failed imports, whenever files could be read and hashed) -- they are not persisted to any database table this stage. import_id (UUID4 by default, injectable) and imported_at (injectable via now_fn) are operation/provenance metadata identifying the import event, not the content -- neither affects the canonical SchedulingRequest built from that content, nor any downstream application-service input_fingerprint. Two imports of byte-identical CSV bytes therefore produce the same bundle_fingerprint and the same resulting SchedulingRequest, but a different import_id and imported_at each time; this is expected, not a defect. The first persistent CSV import/upload workflow must durably store the connector-produced import provenance and source references so they are not discarded before reconciliation or downstream operational use -- that remains a separate, unchecked requirement (docs/BUILD_PLAN.md's master checklist), owned by whichever future stage adds a real caller.",
      "rationale": "Establishes the provenance contract a future persistence layer must store, without inventing persistence ahead of a real caller -- matches the already-established pattern (approval/execution persistence deferred at api/database stages until their owning capability exists)."
    },
    {
      "id": "csv-import-fingerprint-semantics",
      "section": "CSV import connector",
      "decision": "ImportProvenance.file_hashes holds one SHA-256 hex digest per submitted file; bundle_fingerprint is a deterministic SHA-256 over all file bytes concatenated in a fixed, documented order (filenames sorted alphabetically). These are content identity/integrity digests only -- they prove a given set of bytes was submitted together as one import and let two imports be compared for byte-identical content. They are explicitly not described or used as authentication, a signature, proof of uploader identity, or tamper-proof provenance of any kind; no key or signing identity is involved.",
      "rationale": "Mirrors the already-approved pattern for compute_input_fingerprint/compute_proposal_fingerprint in the application-services stage: content-identity digests are useful for dedup/reconciliation and must never be overstated as a security or authentication mechanism."
    },
    {
      "id": "csv-import-compatibility-file",
      "section": "CSV import connector",
      "decision": "vehicle_type_compatibility.csv is optional. Absent: compatibility defaults to identity-only, auto-derived from the distinct VehicleType values actually used in vehicles.csv (each type compatible only with itself) -- matching every existing sample dataset's behavior and vacuously satisfying IV8. Present: the file is the complete compatibility definition for the imported bundle -- it is never unioned with the identity default or any other hidden default. The mapping is keyed by a vehicle's actual vehicle_type (compatibility[vehicle_type]), whose value set holds every Trip.required_vehicle_type that vehicle type may serve, verified against constraints.check_hc3_vehicle_type_compatibility's exact contract -- it is not assumed symmetric, and no reverse/mirror row is added automatically. Malformed, duplicate, or unknown vehicle-type values each produce a deterministic structural error (INVALID_ENUM, DUPLICATE_SOURCE_ID).",
      "rationale": "Defaulting to the only compatibility mapping ever used in this codebase keeps the common case simple, while the optional override file gives an operator an honest, explicit escape hatch for real cross-type compatibility (e.g. a wheelchair vehicle also serving ambulatory trips) without forcing complexity onto every import or silently assuming symmetry the canonical model does not require."
    },
    {
      "id": "csv-import-limits",
      "section": "CSV import connector",
      "decision": "File/row/field limits are plain connector-owned constants, not environment or config-file infrastructure: 5 MB per file, 5,000 data rows per file, 2,000 characters per field. A limit violation fails the whole import with a typed CsvImportError/CsvRowError (FILE_TOO_LARGE, TOO_MANY_ROWS, FIELD_TOO_LONG), never a partial success. UTF-8 is required; a UTF-8 byte-order mark is accepted and stripped; any other encoding or a decode failure is INVALID_ENCODING.",
      "rationale": "Arbitrary-but-reasonable defaults for 'a few hundred trips,' the smallest useful V1 import scale -- kept as simple constants since no current requirement justifies configurable infrastructure, and they are easy to raise later if real operator data needs it."
    },
    {
      "id": "frontend-stack",
      "section": "Operator frontend",
      "decision": "apps/web uses Next.js (App Router) and TypeScript, client-rendered, package-managed with pnpm; exact pinned versions installed: Next.js 16.3.3, React/React DOM 19.2.8, TypeScript 5.9.3, pnpm 11.24.0, Tailwind CSS 4.3.3, TanStack Query 5.102.8, @radix-ui/react-tabs 1.1.21, openapi-typescript 7.13.0, Vitest 4.1.11 with React Testing Library and jest-axe, ESLint 9.39.5. Next.js/App Router is the architectural choice recorded here, not a permanent commitment to major version 16 -- the specific release is an implementation-time detail, pinned in package.json/pnpm-lock.yaml and reported at closeout, not re-litigated on every dependency bump. ESLint is intentionally pinned at 9.39.5, not the newly released 10.x: eslint-plugin-react (pulled in transitively by eslint-config-next) declares a hard peer cap of eslint <9.8 and does not run under ESLint 10 in the verified environment (a real crash: 'contextOrFilename.getFilename is not a function'). This is a current upstream ecosystem gap, not a Dispatch Systems product defect, and is not framed as one.",
      "rationale": "A concrete, versioned stack decision (not a vague 'use Next.js') is required so a later contributor knows exactly what was installed and why any deviation (e.g. an ESLint pin) exists -- conflating a genuine ecosystem incompatibility with a project defect would misdirect future debugging effort."
    },
    {
      "id": "frontend-workflow-and-routing",
      "section": "Operator frontend",
      "decision": "The entire MVP workflow lives on one route, /. Progressive sections, not route-per-step navigation: import -> review validity -> generate -> inspect schedule/unscheduled explanations -> re-import modified CSV -> simulate -> compare. No /schedules/[proposalId] or other per-proposal route exists, and no proposal history/retrieval UI was built.",
      "rationale": "No GET-by-proposal-ID endpoint exists on the backend, so a route-per-step design would only ever work immediately after a client-side navigation and would break (404 or render empty) on a direct visit or refresh -- a single in-page workspace with no such route avoids implying a capability that does not exist."
    },
    {
      "id": "frontend-state-is-ephemeral",
      "section": "Operator frontend",
      "decision": "Workspace operational state (imported SchedulingRequest, held proposals, comparison results, explanations) lives only in in-memory React state (a Context-backed reducer). No localStorage/sessionStorage mirror of any operational or scheduling data exists anywhere in apps/web. A browser refresh returns to the empty starting workspace state; nothing is silently recovered, and no 'restoring your session' message is shown, because there is genuinely nothing to restore. Existing backend proposals rows remain durably persisted server-side and are unaffected by this decision -- the frontend simply has no retrieval/history UI to reach them yet.",
      "rationale": "There is no authentication or history/retrieval semantics in this product yet, and browser-side persistence of transportation operational data is not justified for an MVP stage with neither a security model for that storage nor a demonstrated need for it. Do not imply refresh recovery exists where it does not."
    },
    {
      "id": "frontend-csv-import-endpoint",
      "section": "Operator frontend",
      "decision": "POST /v1/imports/csv (operation_id=importCsvV1) is a thin HTTP adapter over the already-approved dispatch_api.connectors.csv.import_csv_bundle() -- it reproduces no CSV validation logic itself. Request: multipart/form-data, five required CSV parts plus one optional vehicle_type_compatibility part, each an independently optional UploadFile at the FastAPI parameter level (the connector, not the controller, decides what is missing). Response/status contract: every connector-decided outcome (valid or malformed data alike) returns 200 with a typed CsvImportResponseDTO mirroring CsvImportResult exactly; a genuinely malformed HTTP request returns 422 via FastAPI's existing RequestValidationError handling; a request-size violation returns 413; a genuine internal defect returns 500 -- malformed CSV data is never a 4xx/5xx. A new scheduling_request_dto() function (the reverse of the pre-existing SchedulingRequestDTO.to_domain()) serializes the connector's output SchedulingRequest into the exact same shape POST /v1/schedules/generate and /simulate already accept, so the frontend submits an imported request unchanged. No import history, GET endpoint, persisted import record, or background job was added.",
      "rationale": "The CSV connector cannot be reached from a browser and must not be duplicated in TypeScript -- a thin adapter over the existing connector is the only viable smallest-correct bridge. Matching CsvImportResult's own never-raises-for-malformed-data contract at the HTTP layer (200 for connector-decided outcomes) keeps the endpoint's semantics identical to the connector's, rather than inventing a second notion of success/failure."
    },
    {
      "id": "frontend-request-size-limits",
      "section": "Operator frontend",
      "decision": "PayloadSizeLimitMiddleware is now path-aware. Every existing /v1/schedules/* route (generate/simulate/compare) keeps its original, byte-for-byte unchanged 5MB request-body limit -- MAX_REQUEST_BODY_BYTES was not touched. POST /v1/imports/csv alone gets a new, separate MAX_IMPORT_REQUEST_BODY_BYTES = 32 MiB (33,554,432 bytes) limit, derived from 6 files x the CSV connector's own approved 5 MiB-per-file ceiling (docs/specs/csv-import.md) = 30 MiB connector-valid worst case, plus a ~2 MiB margin for multipart framing overhead. The connector's own per-file 5MB validation remains fully authoritative and unchanged for individual files within that aggregate request. Global request-size protection was narrowed to apply per-route, never removed from any route.",
      "rationale": "The CSV connector independently permits up to 5MB per file across up to 6 files, so a connector-valid bundle can legitimately exceed the pre-existing 5MB whole-request limit and would otherwise be incorrectly rejected at the transport layer before ever reaching the connector. Widening the limit only for the one route whose connector-approved input shape can exceed 5MB, while leaving every other route's limit untouched, fixes the real mismatch without loosening protection anywhere it wasn't needed."
    },
    {
      "id": "frontend-scale-mismatch-not-a-blocker",
      "section": "Operator frontend",
      "decision": "A connector-valid SchedulingRequest can, in principle, exceed the existing (unwidened) 5MB /generate//simulate request-body limit -- measured, not assumed. Serializing SchedulingRequestDTO as JSON: 30 trips/6 vehicles/6 drivers = 0.018MB; 150/20/20 = 0.087MB; 500/50/50 = 0.281MB (roughly 18x under the 5MB limit); the CSV connector's own theoretical maximum, 5,000 trips AND 5,000 vehicles AND 5,000 drivers simultaneously (each at its own independent 5,000-row-per-file ceiling), produces ~5.081MB of JSON -- marginally over 5MB. A single file alone at its 5,000-row cap with small companion files (5,000 trips/50 vehicles/50 drivers) produces only 2.601MB -- the mismatch requires all three entity types to be simultaneously maxed, not any one alone. Neither the /generate//simulate 5MB limit nor the CSV connector's per-file limits were changed to accommodate this. This is explicitly NOT a blocker for the frontend stage's closeout: realistic MVP/pilot-sized inputs (tested up to 500 trips/50 vehicles/50 drivers) remain safely below the limit with wide margin, and the mismatch appears only at scales (thousands of trips, vehicles, and drivers for one operating day) already far beyond the optimizer's currently benchmarked and pilot-validated envelope. The connector's theoretical maximum must never be represented as a supported or pilot-validated scheduling scale.",
      "rationale": "Changing a closed API boundary (the already-approved scheduling API's request-size contract) merely to accommodate a theoretical connector maximum would imply a supported operational scale the product does not actually have and has never benchmarked. The correct response to a measured mismatch at an unrealistic edge case is to record it precisely and defer reconciliation to whichever future stage actually needs to support that scale -- not to silently widen an already-closed contract, and not to pretend the mismatch does not exist."
    },
    {
      "id": "frontend-openapi-type-generation",
      "section": "Operator frontend",
      "decision": "TypeScript types for the frontend are generated from the backend's real, live FastAPI OpenAPI schema, never hand-duplicated. apps/api/scripts/export_openapi.py deterministically dumps app.openapi() to a committed apps/api/openapi.json (no running server or network call required). apps/web's `pnpm gen:api-types` script shells out to the openapi-typescript CLI against that static file, writing a committed src/lib/api/types.ts. No runtime client/hooks are generated (rejecting orval/openapi-generator-cli) -- only types; one small hand-written fetch client is layered on top so the existing {error:{code,message,correlation_id,details}} envelope gets full, explicit, typed handling a generic codegen tool would model awkwardly.",
      "rationale": "Generating types from the real schema eliminates an entire class of hand-maintained-DTO drift bugs without adopting a heavyweight codegen platform; committing the output lets a fresh checkout typecheck without needing the Python backend running or importable."
    },
    {
      "id": "frontend-http-boundary",
      "section": "Operator frontend",
      "decision": "lib/api/client.ts's apiRequest() is the only fetch() call site anywhere in apps/web -- enforced by a static test that greps every other source file for a direct fetch( call. Small per-domain wrapper modules (imports.ts, schedules.ts, health.ts) expose exactly importCsvBundle, generateSchedule, simulateSchedule, compareSchedules, checkHealth -- no UI component calls fetch or these wrappers' underlying HTTP details directly beyond calling the exposed functions. Every browser request hits same-origin /api/..., proxied by next.config.ts's rewrites() to a server-only BACKEND_URL (never a NEXT_PUBLIC_* variable) -- no CORS middleware was added to FastAPI, and the backend's real URL, Google Routes credentials, and any database credentials never reach the browser. Typed ApiError (code/message/correlationId/details) is thrown for any non-2xx envelope response and is never collapsed into a generic string; a distinct NetworkUnavailableError covers a genuine network failure or a non-enveloped response, the one place a non-typed fallback message is shown.",
      "rationale": "Centralizing the HTTP boundary in one module makes the typed-error/same-origin-proxy/no-secrets-in-the-browser guarantees mechanically checkable rather than merely conventions to remember -- a static test fails immediately if a future component bypasses the client."
    },
    {
      "id": "frontend-simulation-semantics",
      "section": "Operator frontend",
      "decision": "Simulation candidates are created only by re-importing a modified CSV bundle through the same ImportPanel used for the initial import -- the new import replaces currentSchedulingRequest in workspace state (never merges/patches it), and Simulate submits that replaced request to /v1/schedules/simulate. No in-app field editing, trip CRUD, inline table editing, or drag/drop was added -- there is no general editing API or UI capability anywhere in the backend today, and inventing one for this stage would be premature scope. A simulated proposal is visibly marked 'Simulation -- not executed' (ProposalBadge), distinct from a solid 'Generated' badge for a generated proposal -- never colored red/green to imply good/bad. No Approve/Live/Dispatched/Executed language exists anywhere in the UI, because those workflows do not exist yet.",
      "rationale": "Re-import is the only currently honest way to produce a changed SchedulingRequest -- every alternative (narrow editable fields, a client-side patch mechanism) would require the frontend to construct a request shape the backend has not already validated through the exact same path as a fresh import."
    },
    {
      "id": "frontend-schedule-and-explanation-views",
      "section": "Operator frontend",
      "decision": "The schedule view is one operational table grouped by driver/vehicle pairing, ordered by scheduled pickup time within each group, showing trip/source ID, pickup/dropoff time, and appointment lateness (rendered only when an APPOINTMENT_LATENESS fact exists for that trip) plus an expandable disclosure of the raw ScheduledFactCode values -- no timeline/gantt view, no drag/drop dispatch board. The unscheduled view shows every UnscheduledTripReason's exact backend code, mapped through a small, static, frontend-owned code->label lookup table (lib/labels/unscheduledReasons.ts) that performs zero inference: it never combines codes, ranks severity, or suggests a fix, and no LLM is used anywhere in the frontend.",
      "rationale": "The simplest view that is operationally useful ('what is this driver doing today') satisfies the stage's requirement without building dispatch-board complexity BUILD_PLAN does not yet call for; a fixed label lookup keeps the frontend from ever inventing an explanation the backend did not already produce as structured data."
    },
    {
      "id": "frontend-comparison-semantics",
      "section": "Operator frontend",
      "decision": "ComparisonView renders ProposalComparisonResponseDTO verbatim: compatibility flags/reasons, metric baseline/candidate/delta values, assignment changes, and exception changes are always shown, never re-derived. Metric deltas are always rendered regardless of comparability. When preference.preference is not_comparable, an explicit 'Not directly comparable' banner is shown with the backend's typed reasons, and no 'better'/'worse' language appears anywhere (verified by a static content assertion in tests). When comparable, the backend's exact preference (candidate_preferred/baseline_preferred/objective_tie) and decided_by (SO1/SO2/null) are shown as-is -- no frontend tie-breaker is ever invented.",
      "rationale": "Matches the already-approved simulation-comparison stage's own design intent (docs/PROJECT_DECISIONS.md's 'Proposal comparison' section) at the UI layer -- a comparison result is either the backend's fact or nothing; the frontend adds no opinion of its own."
    },
    {
      "id": "frontend-accessibility",
      "section": "Operator frontend",
      "decision": "Required, not post-MVP polish: every interactive control (file inputs, buttons, Radix-backed tabs) is keyboard-operable; every file-drop slot exposes a real, labeled <input type=\"file\"> reachable by keyboard/screen reader, never drag-and-drop-only; schedule/unscheduled/comparison views use real <table>/<th scope=\"col\"> markup, never <div> grids; every status distinction (generated vs. simulated, comparable vs. not, error severity) pairs a text label with any color used, never color alone; visible focus rings are preserved globally. Desktop-first (dispatchers are workstation users), with tables scrolling horizontally in their own container on a tablet-width viewport rather than breaking page layout -- no mobile-specific workflow was built. 4 jest-axe checks (empty workspace, import-error table, schedule view, comparison view) pass with zero critical violations.",
      "rationale": "Accessibility requirements stated as mandatory in the approved spec are enforced the same way any other approved requirement is -- with an automated, repeatable check (jest-axe), not left to manual review or deferred as future polish."
    },
    {
      "id": "frontend-minimal-backend-change",
      "section": "Operator frontend",
      "decision": "The frontend stage added only the backend capability required to expose the already-approved CSV connector to a browser: POST /v1/imports/csv, its DTO/mapping (csv_import.py, the additive scheduling_request_dto() function), OpenAPI support, and the path-aware request-size change to PayloadSizeLimitMiddleware. It did not add a GET proposal endpoint, mutable schedules, authentication, an approval workflow, exports, or any vendor connector -- every one of those remains owned by its own future stage.",
      "rationale": "Mirrors the same minimal-footprint discipline already established at the csv-import stage (docs/PROJECT_DECISIONS.md's csv-import-stage-closes-on-connector-boundary-only decision) -- a UI-enabling stage adds exactly the one bridge its own UI needs, not speculative capability for stages that have not been scoped yet."
    },
    {
      "id": "manual-overrides-derived-request-not-result",
      "section": "Manual overrides",
      "decision": "A manual override always modifies a DERIVED SchedulingRequest, never a SchedulingResult. Flow: baseline persisted proposal/input -> typed override command -> pure immutable apply_manual_overrides() -> existing canonical validation (validate_scheduling_request, via simulate_schedule) -> simulate_schedule() -> new persisted simulation proposal -> the existing, separate /compare endpoint. The original baseline proposal and its input row are never mutated -- directly regression-tested (byte-identical before/after a successful override).",
      "rationale": "Patching a SchedulingResult directly would let an operator override the deterministic core's own output by hand, defeating the entire point of a re-validated, re-simulated, independently-checked schedule; re-deriving the input and re-running the full existing pipeline keeps the deterministic core the sole scheduling decision authority (CLAUDE.md's non-negotiable boundary)."
    },
    {
      "id": "manual-overrides-v1-supported-types",
      "section": "Manual overrides",
      "decision": "Exactly nine V1 override types, each a deterministic modification to an existing SchedulingRequest field: TripPickupWindowOverride, TripDropoffWindowOverride, TripAppointmentTimeOverride, TripRequiredVehicleTypeOverride, TripPassengerCountOverride, TripWheelchairPassengerCountOverride, TripExclusionOverride, VehicleAvailabilityWindowOverride, DriverShiftOverride. Explicitly unsupported (422 OVERRIDE_UNSUPPORTED): forced driver assignment, forced vehicle assignment, locked assignment, exact-pickup-time lock, location editing, pairing-level overrides, new-trip creation, and any new hard constraint/optimizer objective.",
      "rationale": "The unsupported set (Category B/C in the approved spec) needs new solver-side logic (a locked assignment or fixed pickup time) or does not correspond to any real domain-model field (pairing-level availability) -- neither is a SchedulingRequest field change, so neither belongs in a stage scoped to exactly that mechanism."
    },
    {
      "id": "manual-overrides-pure-apply-function",
      "section": "Manual overrides",
      "decision": "dispatch_api.overrides.apply_manual_overrides(baseline, changes) -> OverrideApplicationResult performs no I/O, no optimization, and no call into dispatch_api.services; it applies changes via dataclasses.replace only (never in-place mutation); it checks target existence and intra-command conflicts (two changes of the identical type on one entity, or an exclusion combined with any other change to that trip) but does not duplicate IV1-IV9; any structural error means the whole command is atomic -- derived_request is None and zero changes apply.",
      "rationale": "Mirrors the CSV connector's already-approved two-pass structural-then-canonical design (docs/specs/csv-import.md section 10): a pure structural pass here, canonical (IV1-IV9) validation staying exactly where it already lives in validate_scheduling_request(), reached downstream via the existing, unmodified simulate_schedule()."
    },
    {
      "id": "manual-overrides-trip-exclusion-semantics",
      "section": "Manual overrides",
      "decision": "TripExclusionOverride removes the targeted trip only from the DERIVED candidate request. No active/excluded field was added to the canonical Trip model. A dangling relationship left behind by an exclusion (e.g. another retained trip's return_trip_id referencing the excluded trip) is left for the existing, unmodified validate_scheduling_request() (IV5) to reject -- never silently repaired.",
      "rationale": "Inventing a Trip-level active flag would be a new canonical concept the domain model does not have and no other approved stage needs; silently repairing a dangling reference would hide a real data-consistency problem from the operator instead of surfacing it through the existing, already-trusted validation path."
    },
    {
      "id": "manual-overrides-baseline-reconstruction",
      "section": "Manual overrides",
      "decision": "The baseline SchedulingRequest is reconstructed only from the server's own persisted SchedulingRequestRow.canonical_request_json (via a new scheduling_request_from_json() reconstructor, mirroring dto/schedule_result.py's existing schedule_result_from_json/explanation_from_json pattern) -- never from a client-submitted payload. Proven lossless by a round-trip regression test: scheduling_request_from_json(canonicalize(x)) == x for a request exercising every optional field, set, and nested Location/TimeWindow type.",
      "rationale": "Matches /compare's already-approved trust boundary (D1) applied to a second reconstruction need (input, not just result) -- a client could otherwise submit a SchedulingRequest the server never actually validated/persisted, silently bypassing every prior stage's validation guarantees."
    },
    {
      "id": "manual-overrides-comparison-stays-separate",
      "section": "Manual overrides",
      "decision": "The override endpoint returns only the override result (change facts + new simulation proposal); it does not inline a ProposalComparisonResponseDTO. The frontend makes a separate, already-existing POST /v1/schedules/compare call itself. Because the derived request's content differs from the baseline's, compare_proposals correctly returns NOT_COMPARABLE for objective (SO1/SO2) preference while still returning factual metric/assignment/exception deltas -- proven by a live HTTP test, not just asserted. The existing comparison safety rule (comparison-comparability-gate) was not weakened to accommodate this.",
      "rationale": "compare_proposals already has its own approved, tested contract; inlining a second copy of its response shape into the override endpoint would duplicate an already-well-tested response shape for the sole benefit of saving one HTTP round trip."
    },
    {
      "id": "manual-overrides-persistence-success-only",
      "section": "Manual overrides",
      "decision": "One new manual_overrides table (override_id, baseline_proposal_id, baseline_proposal_fingerprint, resulting_simulation_proposal_id NOT NULL, submitted_at, correlation_id, actor_id always NULL, reason, override_command_json, outcome, error_code). A row is written ONLY for a successful override (structural pass clean, simulate_schedule() succeeds, persistence commits) -- narrower than the originally drafted spec, which proposed tracing every attempt with a nullable resulting_simulation_proposal_id. A rejected attempt (structural error, stale baseline, IV1-IV9 rejection, optimizer/validation/explanation failure, persistence failure) gets no manual_overrides row, only a best-effort manual_override_failed audit_events row.",
      "rationale": "The smallest truthful model: BUILD_PLAN's 'typed, traceable operator changes' requirement is satisfied by durably tracing what actually happened (a successful override), without inventing a partial-attempt trace concept nothing else in this schema has (audit_events already exists precisely for recording that a failed attempt occurred)."
    },
    {
      "id": "manual-overrides-audit-reuse",
      "section": "Manual overrides",
      "decision": "audit_events' existing schema is unchanged -- no new column. Two new event_type values only: manual_override_simulated (success) and manual_override_failed (any failure), using the existing insert_audit_event() function and existing columns exactly as /generate/simulate/compare already populate them. actor_id remains NULL (no authenticated caller identity exists yet).",
      "rationale": "Confirmed as originally recommended (Q3): joining back to the fuller manual_overrides row via correlation_id when needed avoids adding baseline_proposal_id/override_id columns to audit_events for a join-free-querying convenience that was not demonstrated to be needed yet."
    },
    {
      "id": "manual-overrides-idempotency-required",
      "section": "Manual overrides",
      "decision": "Idempotency-Key is REQUIRED on POST /v1/schedules/{proposal_id}/overrides/simulate -- modified from the originally drafted spec's recommendation that it stay optional like /generate/simulate. A missing header returns 422 REQUEST_SCHEMA_INVALID (FastAPI's own required-header validation). The idempotency fingerprint covers baseline proposal id, baseline proposal fingerprint, canonical override changes, and reason. Same key + identical command replays the stored response with no duplicate manual_overrides row or simulation proposal; same key + a materially different command returns 409 IDEMPOTENCY_KEY_CONFLICT. Uses the existing database-authoritative claim_idempotency_key/settle_idempotency_key mechanism unchanged -- no second idempotency system.",
      "rationale": "This operation creates a durable manual_overrides trace, a persisted simulation proposal, and a success audit record in one call -- a client/network retry without a supplied key could otherwise silently create a second override trace and a second simulation proposal for what was one operator action, unlike /generate/simulate which have no comparable durable-trace side effect tied to caller-omitted retries."
    },
    {
      "id": "manual-overrides-stale-baseline-fingerprint",
      "section": "Manual overrides",
      "decision": "baseline_proposal_fingerprint is a required request-body field, compared against the stored ProposalRow.proposal_fingerprint for the path's proposal_id. A missing baseline proposal returns 404 BASELINE_PROPOSAL_NOT_FOUND; a fingerprint mismatch returns 409 BASELINE_PROPOSAL_MISMATCH. No HTTP ETag/If-Match mechanism was introduced.",
      "rationale": "Matches this project's existing body-centric DTO style (/compare's baseline_proposal_id/candidate_proposal_id are body fields, not headers) rather than introducing a new HTTP semantics pattern (If-Match) not used anywhere else in this API."
    },
    {
      "id": "manual-overrides-error-code-contract",
      "section": "Manual overrides",
      "decision": "Six new error codes: BASELINE_PROPOSAL_NOT_FOUND (404), BASELINE_PROPOSAL_MISMATCH (409), OVERRIDE_TARGET_NOT_FOUND (422), OVERRIDE_INVALID (422, conflicting/other structural errors), OVERRIDE_UNSUPPORTED (422, unrecognized change_type discriminator), DERIVED_SCHEDULE_COMMAND_INVALID (422, distinct from /generate's SCHEDULE_COMMAND_INVALID). ApiError gained an optional details field (additive; every pre-existing caller still omits it) so structural-error/IV-violation lists can be returned in the response envelope.",
      "rationale": "Distinct codes let a caller (frontend or future agent/tool) programmatically distinguish 'your override command was structurally invalid' from 'your override, once applied, produced a request that fails canonical validation' from 'the override type you asked for isn't supported' -- collapsing all three into one generic code would lose information the typed union already has available."
    },
    {
      "id": "manual-overrides-frontend-ux",
      "section": "Manual overrides",
      "decision": "A small 'Simulate change' form next to the inspected proposal: pick one of the 9 supported types, pick the target entity from the frontend's own known SchedulingRequestDTO (never free-typed against an unknown id), enter the new value, an optional reason, submit. The V1 form submits one change at a time even though the backend union supports multiple changes per command. A client-generated idempotency key is stable across retries of an unchanged command, replaced only when the operator edits a field. On success: the new simulation proposal is added to the workspace with the existing 'Simulation -- not executed' badge, and the existing, separate compareSchedules() call is triggered automatically, rendered by the existing, unmodified ComparisonView. No spreadsheet-style inline editing across the whole schedule table, no drag/drop.",
      "rationale": "Matches the frontend stage's own established minimalism discipline (frontend-simulation-semantics) -- reusing every existing UI primitive (badge, ComparisonView, typed-error Alert) rather than building a new editor surface for a V1 capability."
    },
    {
      "id": "manual-overrides-postgres-verified",
      "section": "Manual overrides",
      "decision": "Verified against a real local PostgreSQL 17 instance (temporary, spun up for verification then torn down), not just SQLite: the 0001 -> 0002 -> downgrade -> 0002 migration cycle; manual_overrides' two foreign keys to proposals are actually enforced (a dangling reference raises IntegrityError, which SQLite's default-off FK enforcement cannot prove); a successful override atomically persists the simulation proposal, manual_overrides row, audit event, and settled idempotency record together; same-key/same-command replay creates no duplicate row; same-key/different-command returns 409 IDEMPOTENCY_KEY_CONFLICT; a forced mid-persistence failure rolls back with no orphan proposal or manual_overrides row, and the idempotency claim itself correctly remains unsettled, allowing a clean retry. 11/11 opt-in live_db tests pass (5 pre-existing + 6 new, narrowly scoped to this verification, sharing the existing schema-reset/migrate harness via a new tests/api/live_db/conftest.py rather than a second integration harness).",
      "rationale": "SQLite (the default fast-test database) does not enforce foreign keys by default and cannot prove real transactional atomicity/rollback semantics the same way a real PostgreSQL instance can -- this verification was explicitly requested before closing the stage, matching the same live_db discipline already established at the api/database stages."
    },
    {
      "id": "manual-overrides-benchmark-flake-not-a-blocker",
      "section": "Manual overrides",
      "decision": "The existing opt-in large-tier (60-trip) optimizer benchmark was flaky during this stage's verification -- two separate runs each failed a different test at the existing solve-time/OPTIMAL ceiling (one a timing miss at 33.12s vs. a 25.0s ceiling, one a non-OPTIMAL CP-SAT status on the identical 60-trip case). This stage changed zero lines of optimizer.py, constraints.py, travel.py, or any sample_data/sample-data file (confirmed by git diff against the pre-stage commit) -- this is the project's already-documented steep/non-linear solver-scaling and machine-load sensitivity at this tier (sample-data-stress-sizing, travel-provider-rate-scale), not a manual-overrides regression. Small/medium benchmark tiers and both deterministic-generation checks were run and pass. This is not described as '8/8 benchmark tests passed' -- it was not run to a clean pass this stage.",
      "rationale": "CLAUDE.md's E2E/benchmark failure blame protocol requires proof, not assertion, that a failure is pre-existing; the proof here is that this stage's diff touches none of the files whose behavior the failing tests exercise, and the failure mode (a different specific test failing each run, at the same known ceiling) matches solver-timing flakiness rather than a functional regression a diff could cause."
    },
    {
      "id": "approval-exact-vs-operational-readiness",
      "section": "Approval workflow",
      "decision": "Two distinct concepts, never blurred in code, docstrings, or docs. EXACT PROPOSAL APPROVAL means: a human explicitly approved this exact persisted proposal and exact persisted SchedulingRequest identity, bound by proposal_id, proposal_version, proposal_fingerprint, input_fingerprint, and an immutable approval record. This is what the approval-workflow stage built. OPERATIONAL / EXECUTION READINESS does not exist yet -- approval does not prove routing conditions remain current, that the original TravelEstimate inputs are still applicable, that live operational data has not changed, that the proposal has been dispatched/executed, or that the proposal is safe to write back to another system.",
      "rationale": "The routing-data gap (approval-routing-gap-confirmed below) means an approved proposal's travel-time inputs could be stale by the time any future stage tries to act on the approval; naming and documenting the boundary explicitly prevents a future stage from misreading 'approved' as 'safe to execute.'"
    },
    {
      "id": "approval-routing-gap-confirmed",
      "section": "Approval workflow",
      "decision": "Confirmed by direct code inspection (not assumed): TravelEstimate values and provider identity (PROVIDER_VERSION, ROUTING_MODE for the Google Routes provider) are never persisted anywhere in this codebase. The approval-workflow stage does not solve this gap -- it persists proposal_fingerprint and input_fingerprint (which cover the SchedulingRequest and SchedulingResult content) but not a routing/external-data snapshot. Option A (approval binds to the exact immutable proposal; routing-snapshot binding deferred) was chosen over routing-snapshot-binding or full operational-readiness alternatives considered during spec drafting.",
      "rationale": "Persisting a full routing snapshot was out of scope for a stage whose approved purpose was 'record that a human approved this exact proposal' -- solving the routing gap requires its own design (snapshot schema, staleness policy, provider-versioning) that has not been reviewed or approved."
    },
    {
      "id": "approval-record-schema",
      "section": "Approval workflow",
      "decision": "One new approvals table: approval_id (PK), proposal_id (UNIQUE, FK to proposals), proposal_version, proposal_fingerprint, input_fingerprint, approved_at, correlation_id, actor_id (nullable, always NULL until access-control), note (nullable). The UNIQUE constraint on proposal_id is the authoritative one-approval-per-proposal enforcement mechanism, not application-level logic alone.",
      "rationale": "Mirrors manual_overrides' precedent of a narrow, purpose-built table rather than a generic polymorphic 'actions' table; the UNIQUE constraint at the database layer means the invariant holds even under concurrent requests, which an application-level check-then-insert could race."
    },
    {
      "id": "approval-binding-semantics",
      "section": "Approval workflow",
      "decision": "approve_proposal() never recomputes, re-runs, or re-derives a proposal's fingerprints from stored data to decide whether to approve -- it compares the caller-supplied expected_proposal_fingerprint and expected_input_fingerprint against the two values already stored on the persisted ProposalRow at approval time, and requires BOTH to match (reversing the spec draft's original recommendation to check only one). A mismatch on either raises ApprovalPreconditionError accumulating all mismatch reasons, never just the first found.",
      "rationale": "Checking only proposal_fingerprint (the original draft recommendation) would let a caller approve a proposal whose underlying SchedulingRequest changed via some future undiscovered path without the proposal_fingerprint necessarily catching it, since proposal_fingerprint is computed over {input_fingerprint, objective_set, canonicalize(result)} and a mismatch there is not guaranteed to be the most informative signal alone; checking both gives the caller (and the accumulated reasons) an unambiguous, complete picture of what changed."
    },
    {
      "id": "approval-service-capability-names",
      "section": "Approval workflow",
      "decision": "Three service-layer functions, each deliberately renamed from the original spec draft to avoid implying execution authorization: approve_proposal() (creates the approval, pure, raises ApprovalPreconditionError on mismatch), check_proposal_approval() (pure, non-raising, mirrors validate_schedule's pattern, returns a ProposalApprovalCheck), require_exact_proposal_approval() (fail-loud wrapper, mirrors validate_schedule_or_raise). Rejected names: require_valid_approval() and check_approval_validity() -- both were judged to misleadingly imply that approval alone proves something is 'valid' for execution.",
      "rationale": "A function named require_valid_approval() invites a future caller to treat its passing as proof of operational readiness; require_exact_proposal_approval() is honest about the narrower guarantee it actually provides, matching the exact-vs-operational-readiness distinction (approval-exact-vs-operational-readiness) throughout its name, not just its docstring."
    },
    {
      "id": "approval-service-layer-required",
      "section": "Approval workflow",
      "decision": "Approval-creation logic lives in an explicit application-service function (approve_proposal() in dispatch_api.services.approval), never inline in the HTTP router. The router (POST /v1/schedules/{proposal_id}/approve) is a thin adapter: it loads the proposal, checks idempotency, calls approve_proposal(), and persists the result -- it contains no fingerprint-comparison logic of its own.",
      "rationale": "Matches CLAUDE.md's controller-thin discipline (also enforced by the existing static tripwire test) and the project's established pattern of keeping business logic testable in isolation from FastAPI/HTTP concerns, as manual-overrides and every prior application service already do."
    },
    {
      "id": "approval-approvable-proposal-types",
      "section": "Approval workflow",
      "decision": "Both generated and simulated proposals are approvable through the identical endpoint and service call -- approval does not change or reinterpret a proposal's kind. A simulated proposal keeps its existing 'Simulation -- not executed' badge after approval; the frontend renders the Approved badge additively alongside the existing kind badge, never replacing it.",
      "rationale": "Restricting approval to only 'generated' proposals would be an arbitrary distinction the domain model does not otherwise draw -- an operator may legitimately want to record sign-off on an exploratory simulation (e.g. one produced via a manual override) without that sign-off falsely implying the simulation was promoted to a live schedule."
    },
    {
      "id": "approval-invalidation-by-construction",
      "section": "Approval workflow",
      "decision": "No explicit revoke/invalidate/unapprove mechanism was built. Invalidation is satisfied structurally: proposals are immutable and every regeneration (re-import, re-generate, re-simulate, or a manual override's resulting simulation) produces a brand-new proposal_id with its own row and no approval, so there is nothing stale to invalidate -- an approval for proposal A never applies to a different proposal B, by construction of the UNIQUE(proposal_id) constraint and the fact that approve_proposal() is always called with one specific proposal_id.",
      "rationale": "Building an explicit revoke/versioning state machine would be speculative infrastructure for a scenario (mutating an already-approved proposal) that cannot occur given the existing immutable-proposal design -- CLAUDE.md's no-speculative-abstraction rule."
    },
    {
      "id": "approval-http-contract",
      "section": "Approval workflow",
      "decision": "Exactly one new endpoint: POST /v1/schedules/{proposal_id}/approve (operation_id approveScheduleV1). No GET (retrieve approval status/history), no revoke/DELETE, no bulk-approve, and no list/history UI -- matching the pre-existing frontend-stage decision (frontend-minimal-backend-change) to add only the minimal capability the current UI needs. Error codes, adopted verbatim from the approved spec's Q8 list: PROPOSAL_NOT_FOUND (404), PROPOSAL_FINGERPRINT_MISMATCH (409), INPUT_FINGERPRINT_MISMATCH (409), PROPOSAL_ALREADY_APPROVED (409), IDEMPOTENCY_KEY_CONFLICT (409), IDEMPOTENCY_KEY_REQUIRED (422), APPROVAL_PERSISTENCE_FAILED (500), INTERNAL_ERROR (500).",
      "rationale": "A GET/history surface was explicitly deferred alongside the frontend stage's own deferred proposal-history UI -- adding one now would be new speculative surface area with no current caller, and the approved spec's exact error-code list was adopted verbatim per explicit user instruction rather than left to implementation judgment."
    },
    {
      "id": "approval-idempotency-required",
      "section": "Approval workflow",
      "decision": "Idempotency-Key is required (422 IDEMPOTENCY_KEY_REQUIRED if missing), matching manual-overrides' precedent (manual-overrides-idempotency-required) rather than /generate/simulate's optional header. The idempotency fingerprint covers {proposal_id, expected_proposal_fingerprint, expected_input_fingerprint, note}. Same key + identical command replays the stored response; same key + a materially different command returns 409 IDEMPOTENCY_KEY_CONFLICT. Uses the existing claim_idempotency_key/settle_idempotency_key mechanism unchanged.",
      "rationale": "Approval creates a durable, one-per-proposal record with real consequences for later stages (a future execution stage may key off approval existing) -- exactly the class of durable-side-effect operation manual-overrides already established requires a mandatory idempotency key to protect against duplicate-creating retries."
    },
    {
      "id": "approval-duplicate-approval-semantics",
      "section": "Approval workflow",
      "decision": "A second approval attempt against an already-approved proposal (different idempotency key, or same key but the row already exists from a separate flow) returns 409 PROPOSAL_ALREADY_APPROVED with the existing approval's identity in the error's details, and writes a best-effort failure audit event -- unlike the 404/IDEMPOTENCY_KEY_REQUIRED paths, which are not audited. The database UNIQUE(proposal_id) constraint is the authoritative enforcement; the router's own get_approval_by_proposal_id() pre-check exists only to return a clean typed error rather than a raw IntegrityError.",
      "rationale": "Auditing a genuine duplicate-approval attempt (a real, meaningful business event -- someone tried to re-approve something) while not auditing a malformed request (missing header) or a not-found lookup matches the same audit-what's-meaningful discipline manual-overrides established (manual-overrides-audit-reuse)."
    },
    {
      "id": "approval-transaction-and-audit-semantics",
      "section": "Approval workflow",
      "decision": "A successful approval atomically commits three things together: the approvals row, a proposal_approved audit_events row (via the existing insert_audit_event(), no new columns), and the settled idempotency record. Any failure during this atomic step rolls back and returns 500 APPROVAL_PERSISTENCE_FAILED, leaving the idempotency claim unsettled so a retry is clean. actor_id remains NULL everywhere on approvals, exactly as on manual_overrides and every other table -- no authenticated caller identity was fabricated to fill it.",
      "rationale": "Matches manual-overrides' already-approved atomic-commit-or-full-rollback pattern (manual-overrides-postgres-verified) and audit-reuse pattern (manual-overrides-audit-reuse) rather than inventing a new transaction or audit approach for a structurally similar durable-write operation."
    },
    {
      "id": "approval-frontend-ux",
      "section": "Approval workflow",
      "decision": "A deliberate two-step confirmation (\"Approve this proposal\" -> a confirmation panel showing the truncated proposal_id, kind, and both fingerprints, plus an optional note -> \"Confirm approval\"/\"Cancel\"), never a single-click action. No \"Executed\"/\"Dispatched\"/\"Live\"/\"Sent\" language anywhere -- the confirmation panel and the post-approval status box both state plainly that the approval applies only to this exact proposal. The Approved badge renders additively next to the existing kind (Generated/Simulation) badge, never replacing it. A client-generated idempotency key is regenerated only when the proposal or note actually changes (useEffect + useRef pattern, since crypto.randomUUID() is impure and cannot run during render).",
      "rationale": "A single-click approve button risks an accidental click having a durable, auditable consequence; the two-step pattern and explicit fingerprint display give the operator the same exact-identity visibility the backend enforces, so the UI cannot silently misrepresent what is being approved."
    },
    {
      "id": "approval-postgres-verified",
      "section": "Approval workflow",
      "decision": "Verified against a real local PostgreSQL 17 instance (temporary, torn down after verification): the 0002 -> 0003 -> downgrade -> 0003 migration cycle; the FK to proposals and the UNIQUE(proposal_id) constraint are both actually enforced (dangling reference and duplicate-proposal insert each raise IntegrityError, proven by direct tests); atomic persistence of approval + audit + settled idempotency; same-key/same-command replay creates no duplicate row; same-key/different-command returns 409 IDEMPOTENCY_KEY_CONFLICT; duplicate-approval returns 409 PROPOSAL_ALREADY_APPROVED; a forced mid-persistence failure rolls back with no orphan row and an unsettled, retryable idempotency claim; check_proposal_approval() correctly evaluated against real persisted PostgreSQL data. 20/20 live_db tests pass total (11 pre-existing + 9 new).",
      "rationale": "Matches the same live_db discipline already established at the api/database and manual-overrides stages (manual-overrides-postgres-verified) -- SQLite's default-off FK enforcement cannot prove the same referential-integrity and constraint guarantees a real PostgreSQL instance can."
    },
    {
      "id": "approval-migration-test-fix-is-maintenance",
      "section": "Approval workflow",
      "decision": "test_migration_0001_to_0002_downgrade_then_upgrade_again in test_manual_overrides_postgres.py previously targeted command.upgrade(config, \"head\")/command.downgrade(config, \"-1\"), which silently assumed head was 0002. Adding migration 0003 broke that assumption (downgrading \"-1\" from a 0003 head lands on 0002, which still has manual_overrides, failing the test's own assertion). Fixed by targeting explicit revision ids (\"0002\" then \"0001\" then \"0002\") instead of relative/head targets, insulating the test from however many later migrations exist. This is ordinary test maintenance caused by normal migration-chain growth -- not a manual-overrides product regression; no manual-overrides production behavior changed.",
      "rationale": "CLAUDE.md's E2E/benchmark failure blame protocol requires distinguishing an actual regression from a test that made an assumption (a fixed head revision) later stages were always going to invalidate; the fix only changes what revision ids the test targets, not any assertion about manual_overrides' own behavior."
    },
    {
      "id": "approval-benchmark-not-run",
      "section": "Approval workflow",
      "decision": "The optimizer/constraint benchmark suite was not run this stage. Approval-workflow introduced no changes to optimizer.py, constraints.py, travel.py, or any sample_data/sample-data file, so no benchmark claim is made either way -- this is explicitly not described as a passing or failing benchmark result.",
      "rationale": "CLAUDE.md requires stating explicitly when a capability or verification was not run, rather than letting its absence be silently read as a pass; a stage that touches none of the benchmarked code paths has no obligation to re-run an unrelated, costly verification, but must say so rather than stay silent."
    },
    {
      "id": "exports-boundary-not-execution-readiness",
      "section": "Exports",
      "decision": "The export boundary is exactly: exact persisted proposal + exact persisted approval + exact proposal/input fingerprints -> deterministic export artifact. An export proves only that this exact, human-approved proposal was exported -- never execution, dispatch, write-back, synchronization, or that external routing conditions remain current. A human-downloaded, human-reviewed file is not autonomous consequential execution/write-back in CLAUDE.md's sense, so the still-open routing-snapshot/external-data-freshness checklist item does not block this capability -- but it also is not closed by it. Every export's manifest carries routing_snapshot_bound=false and operational_readiness=false plus a factual caveat precisely so this distinction cannot be silently lost once the file leaves the app.",
      "rationale": "Mirrors approval-workflow's own exact-approval-vs-operational-readiness distinction (approval-exact-vs-operational-readiness) applied to the one artifact type that leaves the app's context entirely -- a downloaded file has no on-screen badge to carry the caveat, so the file itself must carry it."
    },
    {
      "id": "exports-format-one-zip-bundle",
      "section": "Exports",
      "decision": "One deterministic ZIP bundle containing exactly schedule.csv, exceptions.csv, and manifest.json, always in that member order. No independent per-file operational downloads, no XLSX, no PDF, no general JSON-schedule export -- manifest.json is bundle metadata (about 15 scalar fields), not a serialization of the domain objects.",
      "rationale": "CSV is the format this product already standardized on for spreadsheet interchange (the CSV import connector); bundling all three files atomically means an operator cannot accidentally mix an exception report from one export with a schedule from another, and the routing caveat travels with the artifact even after it is saved and reopened later."
    },
    {
      "id": "exports-schedule-csv-schema",
      "section": "Exports",
      "decision": "schedule.csv columns, one row per scheduled Assignment: trip_id, driver_id, vehicle_id, scheduled_pickup_time, scheduled_dropoff_time, appointment_time, appointment_lateness_seconds, pickup_location_label, pickup_latitude, pickup_longitude, dropoff_location_label, dropoff_latitude, dropoff_longitude. Location/appointment-time data is joined from the reconstructed SchedulingRequest (scheduling_request_from_json against the proposal's own input_fingerprint), since Assignment itself carries only trip_id/driver_id/vehicle_id/scheduled_pickup_time/scheduled_dropoff_time. Proposal-level facts (proposal_id, proposal_kind, approval_id) are not repeated per row -- they live once in manifest.json.",
      "rationale": "Every column is sourced directly from a persisted/reconstructed field, nothing reverse-engineered or guessed; keeping proposal-level identity out of every row avoids the row-level duplication a companion metadata file makes unnecessary."
    },
    {
      "id": "exports-exception-csv-schema",
      "section": "Exports",
      "decision": "exceptions.csv columns, one row per UnscheduledTripReason (per reason, not per trip -- a trip with multiple violated constraints emits multiple rows): trip_id, reason_code, fact_code, fact_details_json, explanation_text. fact_code is source_violation.constraint_type.value when present; fact_details_json is a deterministic, compact JSON object capturing candidate_driver_id/candidate_vehicle_id when at least one is present, else empty; explanation_text is source_violation.message, the same deterministic backend-generated string constraints.py already produces during scheduling -- never a copy of apps/web's frontend-only UNSCHEDULED_REASON_LABELS table. No new explanation text or inference is generated during export.",
      "rationale": "One row per reason keeps every cell a single scalar, matching the backend's own explanation granularity exactly, rather than inventing a multi-value-cell or comma-flattening convention that would lose or blur information."
    },
    {
      "id": "exports-manifest-schema",
      "section": "Exports",
      "decision": "manifest.json fields: export_schema_version, export_id, proposal_id, proposal_version, proposal_kind, proposal_fingerprint, input_fingerprint, approval_id, approved_at, exported_at, schedule_row_count, exception_row_count, routing_snapshot_bound (always false), operational_readiness (always false), routing_caveat. No API secrets, no unrelated database IDs, no raw provider/Google response data, no fabricated actor identity. exported_at is the one generated_at value threaded through the entire build -- reused verbatim on a regenerated idempotent replay, never recomputed.",
      "rationale": "Every field is truthfully derivable from already-loaded ProposalRow/ApprovalRow/built-row-count data; routing_snapshot_bound/operational_readiness/routing_caveat exist specifically so the manifest cannot be misread as proof of execution readiness once separated from the app."
    },
    {
      "id": "exports-approval-gate-with-client-preconditions",
      "section": "Exports",
      "decision": "POST /v1/schedules/{proposal_id}/exports requires the request body to state expected_proposal_fingerprint and expected_input_fingerprint, verified against the canonical persisted proposal_row before anything is built (409 PROPOSAL_FINGERPRINT_MISMATCH / INPUT_FINGERPRINT_MISMATCH on mismatch, reusing /approve's exact error codes and api/errors.py helpers verbatim) -- a deliberate difference from the original draft's server-side-only recommendation. Only after that passes does the router load the exact persisted approval (409 PROPOSAL_NOT_APPROVED if none exists) and call require_exact_proposal_approval() as a final defensive integrity self-check (500 EXPORT_INVALID_APPROVAL_STATE if it somehow fails, which should be structurally unreachable since proposals/approvals are immutable).",
      "rationale": "Even though proposals are immutable, the explicit client-stated precondition protects against stale frontend state the same way /approve's does -- the human is requesting an artifact for the exact proposal they currently believe they are viewing, and the server should not silently substitute a different (if still valid) understanding of that."
    },
    {
      "id": "exports-simulation-export-semantics",
      "section": "Exports",
      "decision": "An approved simulation may be exported exactly like an approved generated proposal -- the gate is identical (require_exact_proposal_approval(), regardless of kind). manifest.json always carries proposal_kind verbatim; export never changes or reinterprets kind. The frontend's existing 'Simulation -- not executed' badge stays visible unmodified when a simulated proposal is exported; the Export panel deliberately does not re-render the proposal's kind a second time, avoiding a duplicate, potentially-stale second source of truth for the same fact.",
      "rationale": "Restricting export to only generated proposals would be an arbitrary distinction the domain model does not otherwise draw, matching the same reasoning already settled for approval (approval-approvable-proposal-types)."
    },
    {
      "id": "exports-persistence-metadata-only",
      "section": "Exports",
      "decision": "One new exports table: export_id (PK), proposal_id (FK -> proposals), approval_id (FK -> approvals), export_type, export_schema_version, generated_at, correlation_id, content_sha256, outcome. No UNIQUE(proposal_id) -- an operator may export the same approved proposal more than once. No file bytes are persisted anywhere, no object storage; the artifact is regenerated deterministically on demand from the persisted proposal/approval plus this row's own generated_at.",
      "rationale": "audit_events has no column for export_id/export_type/content_sha256 and no generic details column to carry them -- the same reasoning that produced a dedicated approvals table rather than overloading audit_events (approval-record-schema) applies identically here; the file itself is trivially regenerable from already-durable data, so persisting bytes would be pure redundancy."
    },
    {
      "id": "exports-idempotency-required-regenerate-not-replay",
      "section": "Exports",
      "decision": "Idempotency-Key is required (422 IDEMPOTENCY_KEY_REQUIRED if missing) -- reversing the original draft's recommendation that export needs none, once persistence was added (export now creates a durable exports row and a success audit event, the same class of operation as /approve/manual-overrides). Same key + identical command REGENERATES byte-identical bytes from the persisted exports row's own export_id/generated_at (the stored idempotency response_body_json is a minimal {\"export_id\": ...} pointer, never the raw ZIP bytes) rather than replaying stored binary content -- no duplicate exports row, no duplicate success audit event. Same key + a different command returns 409 IDEMPOTENCY_KEY_CONFLICT. Uses the existing claim_idempotency_key/settle_idempotency_key mechanism unchanged.",
      "rationale": "Storing raw ZIP bytes in the idempotency table's JSON column would require base64 encoding and a second persistence concept; regenerating from the row's own generated_at achieves byte-identical replay for free once ZIP determinism (exports-deterministic-zip-bytes) is guaranteed, with zero additional storage."
    },
    {
      "id": "exports-deterministic-zip-bytes",
      "section": "Exports",
      "decision": "For the same proposal + approval + export schema version + generated_at, schedule.csv/exceptions.csv/manifest.json/the final ZIP are byte-identical. Every ZIP entry uses an explicit ZipInfo with date_time derived from the one generated_at value (never the wall-clock/filesystem-metadata default zipfile would otherwise use), a fixed external_attr, and ZIP_STORED (no compression, removing any cross-platform/cross-zlib-version compressed-byte risk for these small files). generated_at is always supplied by the caller into the pure builders -- fresh (datetime.now(UTC)) on first generation, the persisted exports row's own value on a regenerated replay -- never computed inside the builders themselves.",
      "rationale": "Idempotent replay (exports-idempotency-required-regenerate-not-replay) and the exact-content-hash audit guarantee both depend on this; letting any wall-clock or filesystem-metadata value leak into ZIP bytes would silently break both."
    },
    {
      "id": "exports-timezone-normalization-bug-fix",
      "section": "Exports",
      "decision": "A real determinism bug was found and fixed during this stage: a regenerated (idempotent-replay) export was not byte-identical across SQLite and PostgreSQL. SQLite drops tzinfo entirely on DateTime(timezone=True) read (this codebase's own already-documented limitation); PostgreSQL preserves an aware timestamp but may report it in the connection's session timezone rather than UTC -- the same absolute instant, different year/month/day/hour/minute/second components. A normalization that only tagged a naive value as UTC (correct for the SQLite case alone, via .replace(tzinfo=UTC)) left the Postgres case silently wrong, since that call only tags a value, it does not convert one. Fixed by converting the already-aware case to canonical UTC via .astimezone(UTC) instead, applied to every timestamp read back from persistence before it is threaded into a manifest or ZIP entry.",
      "rationale": "This was a genuine bug in this stage's own new determinism-dependent code, not a scheduling-core regression and not present in any previously-closed stage -- proven and fixed via a determinism test asserting identical bytes across repeated builds, directly exercised against both SQLite and a real local PostgreSQL instance."
    },
    {
      "id": "exports-content-hash-identity-only",
      "section": "Exports",
      "decision": "content_sha256 is SHA-256 of the exact final ZIP bytes returned to the caller, persisted on the exports row. It proves content identity only (\"was this the file we actually sent/regenerated\") -- never a signature, authentication, or tamper-proof provenance claim.",
      "rationale": "Matches the same content-identity-only framing already established for proposal_fingerprint/input_fingerprint (application-services stage) -- a hash proves what, never who or that it wasn't altered by someone with write access to the database."
    },
    {
      "id": "exports-formula-injection-mitigation",
      "section": "Exports",
      "decision": "Implemented at the export/rendering boundary, deferred here from csv-import per that stage's own Q6 decision: a CSV cell whose source field's canonical type is string/text and whose first character is one of = + - @ is prefixed with a single leading apostrophe in the rendered bytes only -- canonical persisted data is never mutated. The check is applied by source field type, never by inspecting a rendered numeric string, so a negative latitude/longitude/lateness value is never mistaken for an injection prefix and stays numeric. Both CSV files are written UTF-8 with a BOM (utf-8-sig) for Excel compatibility on the realistic Windows operator environment.",
      "rationale": "Matches OWASP's standard CSV-injection mitigation (a leading apostrophe is trivially reversible by a human reader and deletes no character); typing the escape check by source field rather than by string inspection is what specifically prevents a legitimate negative numeric value from being incorrectly escaped."
    },
    {
      "id": "exports-outbound-port-contract-only",
      "section": "Exports",
      "decision": "ApprovedScheduleWritebackCommand/WritebackResult/ApprovedScheduleWritebackPort (dispatch_api/connectors/outbound.py) satisfy BUILD_PLAN's 'define, but do not yet connect, a guarded outbound connector port' requirement as a contract-only Protocol: zero implementations, zero production callers, calls nothing itself (no optimizer, no approval service, no Google Routes). The command type structurally requires an already-gated approved artifact (proposal_id, approval_id, export_id, content_sha256, the already-built typed export rows) -- it cannot be constructed from a raw SchedulingResult alone. Proven disconnected by a static AST tripwire (test_outbound_port_no_connection.py), not just asserted in prose.",
      "rationale": "A bare type declaration satisfies BUILD_PLAN's literal wording without expanding this stage's real scope; requiring the command to carry only already-gated identity (never raw scheduling data) means a future implementer cannot accidentally bypass the approval/export gate merely by having schedule data in hand."
    },
    {
      "id": "exports-migration-test-fix-is-maintenance",
      "section": "Exports",
      "decision": "Adding migration 0004 exposed the same class of pre-existing head/-1-relative-targeting assumption in test_approval_postgres.py's own migration test that migration 0003 previously exposed in test_manual_overrides_postgres.py's. Fixed the same established way: targeting explicit revision ids (0003/0002/0003) instead of head/-1, insulating the test from however many later migrations exist. This is ordinary test maintenance caused by normal migration-chain growth -- not an exports-stage or approval-stage product regression.",
      "rationale": "Matches the identical precedent and reasoning already recorded for the analogous manual-overrides fix (approval-migration-test-fix-is-maintenance) -- a test that hard-assumed a fixed head revision was always going to need this fix once any later stage added another migration."
    },
    {
      "id": "exports-benchmark-not-run",
      "section": "Exports",
      "decision": "The optimizer/constraint benchmark suite was not run this stage. Exports introduced no changes to optimizer.py, constraints.py, travel.py, independent_validator.py, or explanations.py (confirmed by git status against the pre-stage commit), so no benchmark claim is made either way.",
      "rationale": "Matches the same explicit-absence-over-silence discipline already applied at the approval-workflow stage (approval-benchmark-not-run) -- a stage touching none of the benchmarked code paths has no obligation to re-run an unrelated, costly verification, but must say so rather than stay silent."
    },
    {
      "id": "pilot-synthetic-not-substitute-for-real-operator-validation",
      "section": "Pilot readiness",
      "decision": "Representative synthetic pilot-dataset verification (the pilot dataset, 23 trips/6 pairings) proves TECHNICAL PILOT READINESS only -- it is never described as operator-reviewed, real-world validated, or a substitute for MVP pilot-gate item 1 (anonymized real operator data / actual operator workflows / direct dispatcher review). That item stays open until real, anonymized/minimized operator data is imported through the existing CSV connector and reviewed by an actual dispatcher/operator, with discrepancies and required model changes recorded as their own follow-up decision(s).",
      "rationale": "Synthetic engineering data, however representative and technically rigorous, cannot prove that this project's domain assumptions (vehicle-type taxonomy, capacity ranges, realistic trip volume/timing distribution) match a real operator's actual data -- only real data and real human review can, and CLAUDE.md's no-fake-functionality principle forbids presenting the former as proof of the latter."
    },
    {
      "id": "pilot-automated-completeness-not-substitute-for-dispatcher-comprehension",
      "section": "Pilot readiness",
      "decision": "Automated structural verification (every unscheduled trip has deterministic reason codes, structured facts exist, deterministic explanation text is present where expected, UI/backend/export agree exactly, no fabricated causal claim found) proves only that explanations are structurally complete -- it does not, and cannot, prove MVP pilot-gate item 4's literal requirement that every assignment/exception is \"understandable to a dispatcher.\" That requires an actual human dispatcher/operator review and stays open regardless of how thorough the automated evidence is.",
      "rationale": "\"Understandable\" is inherently a human-comprehension claim; a machine can verify that data exists and is not fabricated, but only a human can judge whether the resulting text is actually clear to the audience it is written for."
    },
    {
      "id": "pilot-live-provider-credential-gate-stays-open",
      "section": "Pilot readiness",
      "decision": "MVP pilot-gate item 7 (live Google Routes provider smoke test) remains open, classified BLOCKED -- external credential unavailable, because DISPATCH_GOOGLE_ROUTES_API_KEY is not configured in this environment. A real browser session during the pilot-readiness checkpoint confirmed this exact boundary directly: CSV import succeeded live, schedule generation reached the real GoogleRoutesTravelTimeProvider composition root and raised MissingApiKeyError safely (a generic operator-facing error, no secret or internal detail leaked, no fallback or fabricated travel estimate used) -- correct, intended product behavior, not a passed live-provider smoke test and not a product defect. No fake/mocked live-provider verification was substituted. No API key is ever committed or stored in this repository.",
      "rationale": "The provider's own design deliberately never falls back to a fake/silent estimate when unconfigured (docs/PROJECT_DECISIONS.md's travel-provider decisions) -- observing that safety behavior fire correctly is itself confirming evidence the product is safe, not evidence the live-provider gate is satisfied; conflating the two would misrepresent an unmet external dependency as a completed verification."
    },
    {
      "id": "pilot-classification-is-conditional-technical-readiness",
      "section": "Pilot readiness",
      "decision": "The product's current classification is CONDITIONALLY READY FOR SUPERVISED PILOT -- EXTERNAL VALIDATION REMAINING, not READY FOR SUPERVISED PILOT and not FULL MVP PILOT GATE COMPLETE. TECHNICAL PILOT READINESS is achieved (4 of 7 literal BUILD_PLAN pilot-gate items are now satisfied by local verification: items 2, 3, 5, 6). SUPERVISED PILOT READINESS is reached only conditionally because three explicit external dependencies remain open (items 1, 4's human half, and 7) -- none of them are product defects. FULL MVP PILOT GATE COMPLETE requires all seven items satisfied, which this environment cannot achieve alone.",
      "rationale": "Matches this project's own three-tier pilot-readiness hierarchy (docs/specs/pilot-readiness.md section 2) and CLAUDE.md's no-fake-functionality principle -- collapsing a partial, evidence-backed technical readiness into an unconditional \"ready\" verdict would misrepresent what was actually proven."
    },
    {
      "id": "pilot-scale-envelope-evidenced-not-architectural-limit",
      "section": "Pilot readiness",
      "decision": "The currently evidenced supervised-pilot working range is approximately 20-30 trips with roughly 5-7 fixed driver-vehicle pairings -- the pilot dataset (23 trips/6 pairings) performs comfortably (~0.28-0.30s) well inside this range, and the small/medium optimizer benchmark tiers (5/2 and 20/4 trips/pairings) both pass. This is the currently evidenced range, not a hard architectural maximum. The 60-trip large benchmark tier has documented non-linear/flaky solve-time and OPTIMAL-status behavior in this environment (recorded during the manual-overrides stage's own PostgreSQL verification) and was deliberately not re-run during pilot verification -- no 100-150-trip production-scale claim is made, and optimizer behavior/limits were not changed to enlarge any scale claim.",
      "rationale": "Reporting only what has actually been measured, and explicitly declining to re-chase a known-flaky benchmark result merely to produce a more favorable-looking pilot report, matches CLAUDE.md's E2E/benchmark failure blame protocol and no-fake-functionality principle."
    },
    {
      "id": "pilot-stage-remains-active-pending-three-external-gates",
      "section": "Pilot readiness",
      "decision": "The `pilot` BUILD_PLAN stage remains the active stage (current_stage unchanged, stage status unchanged from \"planned\") after this checkpoint. Only a partial pilot-gate checklist update was made (items 2, 3, 5, 6 checked; items 1, 4, 7 remain unchecked). The stage will close only once its three remaining external requirements -- real operator/dispatcher review (item 1, also closing item 4's human half) and live Google Routes verification (item 7) -- are actually satisfied, not merely locally simulated or asserted.",
      "rationale": "A BUILD_PLAN stage closeout is supposed to reflect repository reality, not aspiration (the same discipline already stated at the top of the master checklist) -- checking off items that require external resources this environment does not have would misrepresent the stage as closeable when three of its own literal requirements are still open."
    },
    {
      "id": "solver-profile-structural-selection",
      "section": "Scheduling",
      "decision": "CP-SAT runs one of two explicit, named, exact parameter profiles: STANDARD_EXACT (linearization_level=1, the previously inherited OR-Tools default now stated) and DENSE_EXACT (linearization_level=2); both single worker, fixed seed, same 30 s guard, same model, same HC1-HC13 / SO1 / SO2 semantics, OPTIMAL-only. The profile is selected before the first solve by select_solver_profile from one structural property of the reduced model, the share of candidate pairs that remain order-feasible in both directions (mutual_pair_ratio >= 0.09 -> DENSE_EXACT). The threshold is the midpoint of the gap measured on the 2026-09-06 benchmark ladder (docs/STRESS_TEST_MATRIX.md section 11) and is re-derived from evidence, never nudged. Selection never depends on elapsed time, a first attempt, partial solution quality or randomness; there is no runtime fallback, no solver race, no adaptive budget and no FEASIBLE acceptance.",
      "rationale": "Global linearization_level=2 closes the dense same-window cases (Manhattan 16/4, 20/4, synthetic dense 25/5) but costs spread 60 and Cordeau a8-96 their optimality proofs; the structural selection keeps every previously closing case and adds the dense ones. Keeping every parameter explicit means an OR-Tools upgrade cannot silently change the search."
    },
    {
      "id": "tie-break-contract-version-scoped",
      "section": "Scheduling",
      "decision": "Confirmed reading of deterministic-equal-optima and the fingerprint specs: determinism is guaranteed within one code version, model build, configuration and dependency version (identical request -> identical proposal fingerprint, in-process and across fresh processes). It is NOT a promise of one canonical proposal across implementation versions: the objective set imposes no total order over equally optimal schedules, so a model reduction or solver-parameter change may return a different equally optimal schedule and a different proposal fingerprint with identical SO1, SO2, validator and explanation results. Recorded fingerprints of tie-heavy datasets (including live pilot baselines) are therefore re-recorded as new versioned records after such a change, never edited in place.",
      "rationale": "Reading the authoritative spec/tests rather than assuming: a canonical cross-version proposal identity would require a new secondary objective or tie-break layer, which deterministic-equal-optima explicitly declines; adding one silently would change the approved optimization objective."
    },
    {
      "id": "proposal-history-stage-inserted",
      "section": "Proposal history",
      "decision": "A bounded engineering stage `proposal-history` was inserted after `pilot` and before `access-control` and closed in 2026-09 (docs/specs/proposal-history.md, decisions D1-D12). For that stage only, it supersedes docs/specs/scheduling-api.md section 7's \"no routing-snapshot table\"/D7 \"no GET-by-id\" and docs/BUILD_PLAN.md's matching exclusions; those texts stay in place as the previous stage boundary. It is not permission for general CRUD, frontend expansion, access control, or broader persistence work.",
      "rationale": "The 2026-09-07 live Google Routes baseline v2 proved that identical code, dataset and provider produced a different proposal fingerprint because Google's estimates changed, and nothing persisted could reconstruct or re-validate the 2026-09-04 proposal. Historical reproducibility had to be solved before expanding the product further."
    },
    {
      "id": "routing-snapshot-one-per-proposal",
      "section": "Proposal history",
      "decision": "Every proposal persisted since migration 0005 owns exactly one immutable routing_snapshots row (UNIQUE(proposal_id), FK to proposals, no existing table or column changed). The row records only normalized facts the deterministic core consumed: canonical origin/destination coordinates, availability, duration, distance, unavailable reason, provider name/version/routing mode, resolved_at, routing_snapshot_schema_version, and a separately versioned routing_snapshot_fingerprint. Never API keys, auth headers, raw vendor payloads, request headers, unrelated provider metadata, or Location.label. No content deduplication and no cache/archive subsystem. Pre-migration proposals have no row and are never backfilled from current vendor data.",
      "rationale": "Simplicity and explicit audit ownership outrank storage deduplication (a content-keyed shared table was proposed and declined). Legs are recorded by a wrapper around the injected provider at the HTTP boundary, so the snapshot is exactly what the optimizer, independent validator and explanation re-solves consumed, not a re-fetch."
    },
    {
      "id": "described-travel-provider-fail-closed",
      "section": "Proposal history",
      "decision": "Provider identity comes from an additive, optional DescribedTravelTimeProvider.describe() Protocol (TravelProviderIdentity: provider_name/provider_version/routing_mode). TravelTimeProvider.get_travel_estimate and TravelEstimate are unchanged (travel-provider D1 stands). GoogleRoutesTravelTimeProvider reports google-routes/google-routes-v1/TRAFFIC_UNAWARE from its existing constants; FakeTravelTimeProvider and SampleTravelTimeProvider report themselves truthfully as STRAIGHT_LINE test doubles. Every proposal-creation path fails closed with 500 TRAVEL_PROVIDER_UNIDENTIFIED before any scheduling work if the injected provider cannot describe itself; conflicting leg observations within one generation discard the result with 500 ROUTING_SNAPSHOT_INCONSISTENT.",
      "rationale": "A snapshot that says \"provider unknown\" would be fabricated provenance (CLAUDE.md section 13). The additive-Protocol shape is the same precedent as BatchTravelTimeProvider."
    },
    {
      "id": "routing-snapshot-transaction-atomic",
      "section": "Proposal history",
      "decision": "Proposal + routing snapshot + success audit event + idempotency settlement commit in one transaction on /generate, /simulate and /overrides/simulate. If the snapshot write (or any other write) fails, the whole transaction rolls back, no success audit row survives, and the client gets the existing PERSISTENCE_FAILED semantics. A static tripwire asserts every router function that inserts a proposal also inserts its snapshot.",
      "rationale": "A proposal must never be reported as persisted without the snapshot required to reproduce it (proposal-history D6), preserving the existing fail-closed transaction philosophy rather than adding a second, weaker one."
    },
    {
      "id": "historical-replay-service-and-cli-only",
      "section": "Proposal history",
      "decision": "Historical replay is dispatch_api.services.replay.replay_proposal (pure) plus the developer CLI scripts/replay_proposal.py, loading rows through dispatch_api.api.replay.load_replay_record. It runs the unmodified simulate_schedule pipeline against SnapshotTravelTimeProvider (holds no client, config or key; never implements prefetch; records legs the snapshot lacks as missing), re-validates the stored schedule independently against the same legs, compares proposal fingerprint and ProposalMetrics, and reports REPRODUCED or DIVERGED. It persists nothing and mints no proposal. Legacy proposals return the explicit ROUTING_SNAPSHOT_UNAVAILABLE outcome; a snapshot whose legs do not hash to its stored fingerprint, or whose counts disagree, is ROUTING_SNAPSHOT_CORRUPT; a request that does not hash to its input_fingerprint is PERSISTED_RECORD_INCONSISTENT. No public HTTP replay endpoint. Fresh generation/simulation keeps using the live provider and mints a new proposal with its own snapshot; nothing ever refreshes or overwrites a stored snapshot.",
      "rationale": "Replay answers \"given the exact inputs used at generation time, does the current implementation reproduce and validate what was produced\" -- an audit/engineering question, not an operator-workflow step. Structural inability to reach a live provider (no import of production_travel, pinned by a tripwire) is stronger than a policy."
    },
    {
      "id": "three-fingerprint-identities",
      "section": "Proposal history",
      "decision": "compute_input_fingerprint and compute_proposal_fingerprint are unchanged in preimage, value and semantics; the canonical fingerprint regression test still pins them. routing_snapshot_fingerprint (ROUTING_SNAPSHOT_SCHEMA_VERSION v1; sha256 over schema version + provider identity + sorted legs by canonical coordinates, availability, duration, distance -- unavailable_reason text excluded) is persisted on the snapshot row and exposed only on the new GET DTOs; no existing POST response DTO gained a field and no Location header was added. Approval identity is unchanged (proposal_id, proposal_version, proposal_fingerprint, input_fingerprint) and exports manifests keep routing_snapshot_bound=false.",
      "rationale": "Same input + different routing snapshot + different proposal is provider drift (the 2026-09-04 -> 2026-09-07 case); same input + same routing snapshot + different proposal is an implementation change. Extending the proposal fingerprint preimage would have changed an approved public contract and invalidated the pilot baseline records without adding information."
    },
    {
      "id": "proposal-retrieval-read-only",
      "section": "Proposal history",
      "decision": "GET /v1/schedules/{proposal_id} (operation getScheduleProposalV1) returns the persisted proposal: id/version/kind/created_at/operating_day/api_version/fingerprint_schema_version, metadata (generated_at is the row's created_at, as /compare already reconstructs), assignments, exceptions, explanations, the validation invariant, derived ProposalMetrics (the same pure computation /compare uses), approval, exports, override lineage, routing-snapshot summary (no individual legs) and audit events; 404 PROPOSAL_NOT_FOUND otherwise. GET /v1/schedules (listScheduleProposalsV1) returns newest-first summaries with optional operating_day, limit 1..200 (default 50) and a truncated flag. Neither route depends on a travel provider, imports a services orchestration function, or imports any write primitive (static tripwire); reads change no row and write no audit event. No cursor, search, filter/sort DSL, PATCH/DELETE, or trip/vehicle/driver CRUD.",
      "rationale": "The smallest production-shaped retrieval surface for reopening a persisted proposal, exposing only already-persisted facts. Auditing reads is deferred to the access-control stage, when an actor identity exists to record."
    },
    {
      "id": "proposal-history-frontend-deferred",
      "section": "Proposal history",
      "decision": "No apps/web change in the proposal-history stage. apps/api/openapi.json was regenerated (it documents the new GET routes); apps/web/src/lib/api/types.ts was deliberately not regenerated so the frontend stays byte-identical until the history/reopen UI slice is separately approved.",
      "rationale": "Approved stage boundary: finish and validate snapshot persistence, replay, GET-by-id and the bounded list first, then propose the minimal UI slice on its own."
    },
    {
      "id": "proposal-history-frontend-reopen",
      "section": "Proposal history",
      "decision": "Supersedes proposal-history-frontend-deferred once the backend stage was validated: apps/web gains the smallest slice that makes persisted proposals usable across refresh/restart. Regenerated API types (pnpm gen:api-types, additive only); typed listProposals/getProposal clients over the existing apiRequest boundary; a Previous proposals card rendering the backend's newest-first summaries in the order returned with a Reopen action; reopen places the exact GET-by-id record (field-by-field projection) into the existing proposal view and seeds approval state from the persisted approval; a Stored proposal facts block (created, metrics, routing-snapshot summary or 'Historical routing snapshot unavailable', lineage, exports; never individual legs); the inspected proposal is named as ?proposal=<id> via the History API on the existing single page (useSyncExternalStore), and refresh, direct links and back/forward re-fetch it by id. Unknown/malformed ids show Proposal not found with Back to workspace. No localStorage/sessionStorage/IndexedDB of operational data (static test). No new routing framework, search, filter, sort, cursor, charts, CRUD, redesign, or access control. Approval, export, override and comparison semantics unchanged; the existing components are reused unmodified. History and reopen errors are isolated from the import/generate panels.",
      "rationale": "The objective was one persistent workspace, not a history app: a user can generate, refresh or reopen the browser, find the persisted proposal, and continue reviewing the exact stored proposal without recomputation. Reopen being GET-only (proven by the refresh-hydration test and by the browser network log in manual verification) is what makes a reopened proposal historical persisted truth."
    },
    {
      "id": "access-control-organization-ownership",
      "section": "Access control",
      "decision": "Every operational row belongs to exactly one organization. Direct organization_id columns on scheduling_requests (key becomes (organization_id, input_fingerprint): identical content deduplicates per organization, nothing is shared across the boundary), proposals, idempotency_records (key becomes (organization_id, idempotency_key, endpoint)) and audit_events; routing_snapshots, approvals, exports and manual_overrides prove ownership through their proposal. Migration 0006 assigns all pre-existing rows to the single designated legacy-development organization (11111111-1111-4111-8111-111111111111) and creates no credential for it; downgrade restores the original keys and keeps the data.",
      "rationale": "Ownership at the authoritative parent with explicit columns only where a child has no proposal to inherit from (audit failure rows) or where the row itself carries operational data reachable without a proposal (requests, idempotency bodies). One legacy tenant, never fabricated tenants, per the approved stage decision."
    },
    {
      "id": "access-control-bearer-credentials",
      "section": "Access control",
      "decision": "API credentials are dsk_ + secrets.token_urlsafe(32) bearer tokens bound to exactly one organization and one actor label; only the SHA-256 hex is stored (unique), compared in constant time; disabled_at revokes. One FastAPI dependency (dispatch_api.api.auth.get_caller_context, HTTPBearer) resolves Authorization: Bearer into CallerContext(organization_id, actor_id, credential_id). Missing header, wrong scheme, empty/blank/wrong-prefix/unknown/disabled tokens all return the identical 401 UNAUTHENTICATED envelope with WWW-Authenticate: Bearer; no audit row is written for an unauthenticated request; the token is never logged or echoed. Every /v1 route depends on it; /healthz stays open. No password authentication, no new dependency.",
      "rationale": "A random 256-bit secret needs no salted KDF and SHA-256 keeps the lookup an indexed equality; uniform failures reveal nothing about which tokens or organizations exist. Standard-library only, matching the no-new-dependency rule."
    },
    {
      "id": "access-control-repository-enforcement",
      "section": "Access control",
      "decision": "Organization isolation is enforced in the repository, never in routers: every read of an owned table is keyword-scoped by organization_id (directly or by joining proposals) and returns None for a foreign row exactly as for a missing one; every write of an owned row takes the caller's organization and actor. Routers pass caller.organization_id / caller.actor_id literally and never read either from a body, path, or query. Five static tripwires in tests/api/test_access_control_tripwires.py pin this; the replay loader and CLI take an explicit organization.",
      "rationale": "A single enforcement layer with mypy-required parameters plus AST tripwires means a future route cannot accidentally query without scope, persist without the caller's organization, or trust a client-supplied organization identifier -- the boundary trace in the spec has no untrusted entry point."
    },
    {
      "id": "access-control-actor-attribution",
      "section": "Access control",
      "decision": "approvals.actor_id, manual_overrides.actor_id, the new exports.actor_id, and every audit_events row record the acting credential's actor_id; audit_events also carries organization_id. approve_proposal() gained an additive keyword actor_id (default None for pure unit tests; the router always passes the caller's). correlation_id stays the separate per-request trace. Proposal, routing-snapshot and approval fingerprint/binding semantics are unchanged.",
      "rationale": "Answers who did what, for which organization, to which proposal, without redefining any identity the earlier stages established; NULL actors remain only on legacy rows because an unknown actor is never fabricated."
    },
    {
      "id": "access-control-frontend-proxy",
      "section": "Access control",
      "decision": "The operator UI authenticates through a Next.js route handler (src/app/api/[...path]/route.ts) that replaces the header-less rewrites() proxy and attaches Authorization: Bearer from the server-only DISPATCH_API_BEARER_TOKEN; it forwards only content type, idempotency key, correlation id and accept, passes status/body/Content-Disposition/Correlation-ID back unchanged, and returns a typed 503 when no credential is configured. The browser never sees the token (static checks); no login screen, no per-user identity: one credential authenticates the UI deployment as one actor.",
      "rationale": "The smallest current-environment mechanism that exercises the authenticated API without exposing a long-lived secret to browser JavaScript or storage, per the approved stage direction; a real login/account experience is a separate, unapproved decision."
    }
  ]
}
```

## Scheduling

- CP-SAT is the optimization engine.
- Driver and vehicle pairings are fixed validated input.
- Phase 3D Slice 1 maximizes scheduled-trip count and has no secondary objective.
- Determinism comes from canonical ordering, one worker, and a fixed seed.
- Existing models and contracts are reused.
- Unscheduled trips become `SchedulingException` values.
- Solver input is validated before execution.
- Slice 2 preserves SO1 and minimizes appointment lateness as SO2.

## Agent-ready architecture

- The deterministic core remains the only scheduling decision authority; no LLM or agent decides
  feasibility or hard constraints.
- Human UI, API controllers, connectors, and future API/MCP tools share typed application services.
- Simulation is side-effect-free. Consequential execution requires human approval bound to the
  exact proposal and data version.
- Audit records identify the caller, inputs/versions, capability, result, approval, and execution
  outcome using structured facts rather than hidden chain-of-thought.
- Connectors translate external schemas outside the core.
- External agent access comes after the MVP pilot and required access-control foundations.

## Sample datasets

- The repository-root `sample-data/` directory is the canonical named identity for representative
  datasets; typed Python builders live under `apps/api/sample_data/` for import ergonomics.
- `apps/api/sample_data/` code must never import from `apps/api/tests/`; tests may import
  sample-data code, never the reverse (enforced by a static test).
- Datasets are typed Python builders returning a `SampleDataset` bundle (request, deterministic
  travel-time provider, `DatasetExpectation`) -- no JSON/YAML/CSV serialization was introduced.
- All five datasets are explicitly labelled SYNTHETIC, use fictional identifiers/locations, and
  contain no real PII or operator data.
- **Expected outcomes are internally reviewed and measured against the real optimizer, not
  operator-reviewed.** No external transportation operator or dispatcher has evaluated these
  datasets, and the project owner's approval is not equivalent to operator validation. Comparing
  these datasets and their assumptions against anonymized real operator data, actual operator
  workflows, or direct dispatcher/operator review is a separate, unchecked future requirement (see
  the MVP pilot gate in `docs/BUILD_PLAN.md`).
- Measured outcomes: `normal` (30 trips/6 pairings) is 30/30 scheduled, zero exceptions;
  `wheelchair_heavy` (20 trips/4 pairings) is 16 scheduled/4 unscheduled, exactly the provable
  pigeonhole minimum, exercising `GLOBAL_SCHEDULING_CONTENTION` and static
  `INSUFFICIENT_WHEELCHAIR_CAPACITY`; `impossible` (7 trips/4 pairings) is 1 scheduled/6
  unscheduled, covering all nine current `UnscheduledReasonCode` values.
- `stress` is opt-in only, reusing the existing `benchmark` pytest marker -- no new marker was
  introduced.
- The originally-attempted 100-trip/20-pairing `stress` candidate did not reach `OPTIMAL` within
  the existing `MAX_SOLVE_SECONDS=30.0` guard (~31s, FEASIBLE only); 80/16 (~52s), 70/14 (~41s),
  and 65/13 (~39s) were also unsuitable. 60 trips/12 pairings was retained as the committed
  default (~18s, reliably `OPTIMAL`). `MAX_SOLVE_SECONDS` remains 30.0, unchanged, and no
  150-trip/30-pairing attempt was made.

### Discoveries (factual notes, not current blockers)

- `wheelchair_heavy`'s adversarial structure (5 trips at one simultaneous instant) shows steep,
  near-exponential solve-time growth past ~16 total trips (measured: 12 filler trips ~0.06s, up to
  18 filler trips ~4.5s); the committed dataset stays at 14 filler trips to remain in the
  fast/default-CI tier.
- HC12's drift tolerance (`HC12_TOLERANCE_SECONDS=60`) can interact with unrealistically short
  synthetic travel distances to let two same-instant trips appear to share one vehicle. Discovered
  while building `impossible`'s contention trips and fixed entirely within the dataset by using
  realistic multi-kilometre trip distances, not by changing HC1-HC13.
- Solver scaling beyond 60 trips/12 pairings is currently non-linear (60/12 ~18s vs. 100/20 ~31s+
  and non-`OPTIMAL`); this must be revisited before any claim about operator-scale performance.

## Independent validator

- `dispatch_api.independent_validator` never imports `dispatch_api.optimizer` or `ortools` -- a
  genuinely separate second line of defense, not a wrapper around the code it checks.
- HC1-HC13 formulas remain authoritative in `dispatch_api.constraints`; the validator calls
  `check_hc1`-`check_hc13`/`check_trip_max_ride_time_feasibility` directly rather than
  re-implementing the arithmetic. No HC formula was duplicated merely to create artificial code
  independence -- the accepted, documented tradeoff is that a latent bug inside a reused formula
  itself is not independently caught, only wiring/transcription/orchestration bugs are.
- The validator independently reconstructs route/assignment orchestration (grouping
  `SchedulingResult.assignments` by `vehicle_id`/`driver_id`, sorting, determining
  first/previous/next/last position) rather than reusing `evaluate_pairing_sequence` -- calling that
  function again the same way `optimizer.py`'s own `_assemble_result` already does would only have
  the same code agree with itself.
- Assignment identity/referential integrity, scheduled/unscheduled partition consistency,
  vehicle/driver double-booking, and single-assignment timing sanity are independently implemented
  -- no existing helper anywhere covered these before this stage.
- The validator proves schedule integrity, feasibility, and hard-constraint compliance only -- never
  SO1/SO2 optimality, and never re-invokes the optimizer to check whether a better schedule exists.
- Explanations are not a validation source of truth: the validator has no dependency on
  `dispatch_api.explanations` and works correctly whether explanations were generated or not.
- `validate_schedule()` is pure and non-raising; `validate_schedule_or_raise()` is a thin fail-loud
  wrapper raising `ScheduleValidationError`. `ValidationViolation.source_violation` and `message` are
  both optional -- never fabricated for an integrity/partition/overlap finding that isn't an HC
  violation at all.
- Violation ordering is deterministic: every internal iteration walks a list
  (`request.trips`/`request.pairings`/`request.drivers`/`result.assignments`/`result.exceptions`),
  never a dict/set, so identical inputs always produce an identical `ValidationResult`.
- `end_location=None` never creates a fake return-to-depot requirement -- the validator reuses
  `check_hc10_end_of_day_reachability` directly, which already no-ops in that case.
- `validate_schedule_or_raise()` is **not** wired into `optimizer.schedule()` or any operational
  workflow yet. That integration is intentionally deferred until an application-service/CLI/API
  orchestration layer exists to enforce `optimizer.schedule() ->
  independent_validator.validate_schedule_or_raise() -> explanations/persistence/presentation`; see
  `docs/BUILD_PLAN.md`'s "Shared product capabilities" checklist.

### Measured evidence

- 36 new validator tests (fast tier) plus one opt-in `benchmark`-marked stress-dataset test.
- Full backend suite: 224 passed, 8 deselected.
- `tiny`, `normal`, `wheelchair_heavy`, and `impossible` all validate cleanly against the real
  optimizer's real output; the opt-in `stress` dataset also validates cleanly.
- Validator runtime is negligible against solve time: ~0.0001s (`normal`) to ~0.0002s (`stress`),
  against solve times up to ~18.7s.
- No existing optimizer/constraint bugs were discovered during this stage.

## Travel provider

- Google Routes API `Compute Route Matrix` (`TRAFFIC_UNAWARE`, static routing) is the first
  production `TravelTimeProvider` implementation. Chosen for product/engineering fit, not cost --
  Mapbox was documented as materially cheaper at evaluation time; both vendors' figures are
  time-sensitive and must be re-verified before production use.
- `TravelTimeProvider`, `TravelEstimate`, and `TravelTimeUnavailableError` remain unchanged.
  `BatchTravelTimeProvider` is a new, additive Protocol. All vendor-specific detail stays isolated
  inside `apps/api/src/dispatch_api/production_travel/`.
- `optimizer.py` received only a narrow, additive prefetch hook
  (`_enumerate_travel_pairs` + one `isinstance`-gated `prefetch()` call in
  `_precompute_travel_arcs`) -- no HC1-HC13, SO1/SO2, or public-signature change. Existing
  non-batch providers are unaffected; `schedule()` output is proven byte-identical with and without
  a batch-capable provider.
- **Measured, not estimated**: `normal` (30 trips/6 pairings) needs 767 distinct pairs, batched
  into 66 matrix requests (~36x fewer round-trips than 2,392 unbatched calls). `stress` (60/12)
  needs 5,040 distinct pairs, batched into **132** matrix requests (~334x fewer than 44,110
  unbatched calls) -- this permanently corrects the travel-provider spec's original ~9-request
  estimate for `stress`, which assumed ideal origin-packing that the real, more fragmented pair
  space does not achieve. 132 is the number of record.
- Batching is bounded sequential/paced, never concurrent -- no async/concurrency subsystem was
  added. Google's rate-limit/element-cap figures are treated as time-sensitive vendor facts. Real
  operator-scale routing cost/latency remains unproven, and the underlying optimizer-side pair
  growth this stage reduces round-trips for (not the pair count itself) remains a known, separately
  tracked future scale concern.
- Cache: in-process, provider-instance-scoped only (no Redis/persistent cache). Positive TTL 24h,
  negative TTL 5min (unavailable routes ARE negatively cached). Key: origin/destination
  coordinates, routing mode, provider version -- departure time intentionally absent (V1 is static).
- Every failure mode (timeout, transient 5xx/429, permanent 4xx, no route, missing/failed matrix
  cell, malformed response, exhausted prefetch budget) becomes the existing, unmodified
  `TravelTimeUnavailableError` -- no travel time is ever fabricated. Zero downstream code changes
  were needed in `constraints.py`, `optimizer.py`'s HC path, `independent_validator.py`, or
  `explanations.py`.
- Bounds: 10s per-request timeout (3s connect), up to 3 attempts with capped backoff, and a 120s
  overall `prefetch()` operation deadline (`DISPATCH_TRAVEL_PROVIDER_MAX_OPERATION_SECONDS`) beyond
  which unresolved pairs are negatively cached rather than awaited further.
- `DISPATCH_GOOGLE_ROUTES_API_KEY` is required, fails loudly if unset, is never logged, and no real
  key is committed anywhere (`.env.example` carries only the empty variable name).

### Not yet live-verified (stated precisely, not glossed over)

`GoogleRoutesTravelTimeProvider` is implemented and tested against **mocked** HTTP behavior only.
It has **not** been live-verified against the real Google Routes API -- no
`DISPATCH_GOOGLE_ROUTES_API_KEY` was configured during this stage, so the opt-in
`live_provider`-marked smoke test **skipped**, it did not pass against a real request. It must not
be described as live-verified, production-proven, or pilot-ready. Live verification is a new,
explicitly unchecked requirement in `docs/BUILD_PLAN.md`'s MVP pilot gate.

### Discoveries (factual notes, not current blockers)

- `TravelEstimateCache` initially used the real system clock (`time.monotonic()`) internally
  instead of an injectable one, breaking testable TTL expiry -- caught immediately by the first
  cache-expiry test run and fixed by threading `now_fn` through the cache constructor.
- The original ~9-matrix-request estimate for `stress` was wrong; the real, measured count is 132,
  because the sparse pair set is fragmented across many origin groups rather than concentrated in a
  few large ones.
- Matrix batching dramatically reduces HTTP round-trips (36x-334x measured) but does **not** solve
  the underlying optimizer/routing pair-growth problem -- that remains a separate, unresolved scale
  concern.
- No pre-existing `optimizer.py`/`constraints.py`/`independent_validator.py`/`explanations.py` bugs
  were discovered during this stage.

### Measured evidence

- 29 production-travel tests passed; 5 optimizer batching-regression tests passed.
- Full backend suite: 258 passed, 9 deselected.
- Opt-in `benchmark` suite: 8/8 passed.
- Opt-in `live_provider` test: 1 skipped (no API key configured -- not a pass).
- `ruff format --check`/`ruff check`/`mypy`: all clean.

## Application services

- `dispatch_api.services` is the product-facing orchestration boundary for consequential
  scheduling workflows. Future HTTP/API, CLI, vendor-connector, and agent/tool-adapter callers must
  use it rather than reproducing input-validation -> optimizer -> independent-validator ->
  explanations sequencing independently.
- One shared `ScheduleCommand` serves both `generate_schedule` and `simulate_schedule` (identical
  input data); `GenerateScheduleResult` and `SimulationResult` remain distinct public types sharing
  only a private base -- never merged into one type with a boolean flag, so a future
  approval/execution workflow can never mistake a simulation for a real proposal by construction.
- `generate_schedule` and `simulate_schedule` currently execute the identical pipeline, since no
  persistence/execution layer exists yet for them to diverge on. No fake write layers, fake
  transaction objects, or no-op `dry_run` flags were added to manufacture a difference that doesn't
  exist yet.
- Fixed pipeline order: resolve correlation ID -> IV1-IV9 input validation (before the optimizer
  runs) -> `optimizer.schedule()` -> `independent_validator.validate_schedule_or_raise()`
  (unconditional; no successful result can exist after a validation failure) ->
  `explanations.explain_result()` (only reached after validation succeeds) -> metadata/fingerprint
  assembly.
- Explanations are strictly downstream: `dispatch_api.services` never generates, modifies, or
  supplements an explanation fact itself -- only calls the existing, unmodified `explain_result()`.
- `TravelTimeProvider` is injected via an explicit function argument; no concrete provider,
  including `GoogleRoutesTravelTimeProvider`, is ever constructed inside `dispatch_api.services`.
  Provider/config composition belongs to a future bootstrap/API/dependency-injection boundary.
- Direct `optimizer.schedule()` calls remain allowed in optimizer unit tests, benchmarks, and other
  internal deterministic-core testing -- never in a future product-facing caller, which must use
  `dispatch_api.services` instead. No source-grep/static enforcement test was added this stage,
  since no real product-facing caller exists yet to test against; that enforcement is added when
  the first one is built.
- No idempotency keys this stage -- neither function writes anything, so both are already
  idempotent by construction. Deferred to the future persistence/API stage.
- No general `contract_version` field on any command/result type. Only the fingerprint
  canonicalization format itself carries an explicit internal version
  (`FINGERPRINT_SCHEMA_VERSION`), independent of that decision.

### Correlation ID

- UUID4 by default, generated at the very start of the service call; caller-overridable; a
  blank/whitespace-only supplied value is rejected before any other pipeline step. Every
  application-level error and every successful result carries it. Never affects deterministic
  scheduling and never affects input/proposal fingerprints -- neither fingerprint function accepts
  it as an input.

### Input fingerprint

- `compute_input_fingerprint`: SHA-256 over an explicit canonical serialization of
  `SchedulingRequest` content only -- stable across processes and dict/set iteration order,
  independent of `correlation_id`/`generated_at`. **Not** a complete external "data version": no
  persisted routing snapshot, provider cache contents, vendor response provenance, or external
  database versioning is bound, because none of that infrastructure exists yet.

### Proposal fingerprint

- `compute_proposal_fingerprint`: binds the fingerprint schema version, `input_fingerprint`, the
  accepted objective-set identifier, and canonical `SchedulingResult` content. Excludes
  `correlation_id`, `generated_at`, and transient logging metadata. Content-identity only -- not a
  digital signature, tamper evidence, authentication, or authorization; not cryptographically
  signed this stage.

### Fingerprint schema and objective identifier

- `FINGERPRINT_SCHEMA_VERSION = "v1"`, included in both fingerprints' preimages so a future
  canonicalization change can never silently claim old semantics.
- `OBJECTIVE_SET_IDENTIFIER = "dispatch-scheduling-so1-so2-v1"` -- a stable, specific identifier
  (not the looser "SO1+SO2" originally proposed) since it participates in proposal-fingerprint
  identity; changing the accepted objective semantics later requires a new identifier.

### Measured evidence

- 26 application-service tests passed.
- Full backend suite: 284 passed, 9 deselected.
- `tiny`/`normal`/`wheelchair_heavy`/`impossible` all pass through `generate_schedule`.
- Validator-ordering/gate tests, explanation-ordering tests, and fingerprint/schema/objective
  identity tests all pass.
- `ruff format --check`/`ruff check`/`mypy`: all clean.
- No pre-existing production bugs were discovered during this stage. One transient, non-reproducible
  local environment glitch occurred during verification (a `ModuleNotFoundError` on one `pytest -q`
  invocation, resolved immediately on retry) -- consistent with this repository's already-documented
  macOS/uv `.pth` hidden-flag environment quirk, not a product defect, and not elevated to one here.

## Proposal comparison

- `dispatch_api.services.compare_proposals(baseline, candidate) -> ProposalComparison` is pure,
  deterministic, and side-effect-free -- it never calls `optimizer.schedule()`, never mutates either
  input, and never recomputes or regenerates a fingerprint. It accepts either
  `GenerateScheduleResult` or `SimulationResult` for either argument
  (`ProposalLike = GenerateScheduleResult | SimulationResult`) and is independent of
  `simulate_schedule`/`generate_schedule` -- no combined `simulate_and_compare` service was added;
  callers compose the two themselves.
- It never re-runs independent validation. It defensively raises
  `InvalidProposalForComparisonError` only when either input's retained `validation.valid` is
  `False` -- structurally unreachable through normal typed usage, since `GenerateScheduleResult`/
  `SimulationResult` are only constructible after passing that gate at the application-service
  boundary.
- Factual metric deltas and typed assignment/exception change facts are always computed and
  returned, even for proposals built from different underlying `SchedulingRequest` content. Only
  objective (SO1/SO2) preference is withheld when the two proposals are not comparable.

### Compatibility and objective preference

- `ProposalCompatibility.comparable_for_objective_preference` requires all four:
  `same_input_fingerprint`, `same_objective_set`, `same_operating_day`, and
  `same_fingerprint_schema_version`. Any mismatch yields `ProposalPreference.NOT_COMPARABLE` with
  typed `ComparisonCompatibilityCode` reasons -- a different-input comparison is never described as
  an SO1/SO2 win.
- When comparable, SO1 (`scheduled_count`, higher preferred) is decided first; SO2
  (`total_appointment_lateness_seconds`, lower preferred) is consulted only when SO1 is exactly
  tied; `OBJECTIVE_TIE` otherwise. No other metric (vehicle count, driver count, elapsed time,
  exception count) ever breaks the tie, and no SO3 is introduced -- this must exactly match the only
  currently accepted objective set (`phase-3d-slice-2-objective`,
  `app-services-objective-set-identifier`).

### Metric semantics

- Supported factual metrics: `scheduled_count`, `unscheduled_count`, `total_trip_count`,
  `coverage_percent`, `total_appointment_lateness_seconds`, `max_appointment_lateness_seconds`,
  `late_trip_count`, `vehicles_used_count`, `drivers_used_count`,
  `total_assignment_elapsed_seconds`.
- `total_assignment_elapsed_seconds` is `sum(scheduled_dropoff_time - scheduled_pickup_time)` across
  assignments and **may include dwell/service time**; it must never be described as travel time,
  driving time, loaded kilometres/time, or deadhead.
- No distance, deadhead, fleet-utilization, overtime, cost, or emissions metric was added -- none of
  that data is truthfully computable from data retained on `GenerateScheduleResult`/
  `SimulationResult`.

### Change models

- Assignment changes use typed, deterministic `AssignmentChangeCode` facts (`UNCHANGED`,
  `VEHICLE_CHANGED`, `DRIVER_CHANGED`, `PICKUP_TIME_CHANGED`, `DROPOFF_TIME_CHANGED`,
  `SCHEDULED_TO_UNSCHEDULED`, `UNSCHEDULED_TO_SCHEDULED`, `STILL_UNSCHEDULED`); multiple codes may
  co-occur on one trip, always returned in fixed declaration order.
- Exception changes (scoped only to trips unscheduled in both proposals) use
  `ExceptionReasonChangeCode` (`UNCHANGED_REASON`, `REASON_ADDED`, `REASON_REMOVED`,
  `REASON_SET_CHANGED`) derived from `UnscheduledReasonCode` sets, never from human-readable prose.
- Neither model infers or claims causality -- a code states what differs, never why. Both change
  lists are sorted by `trip_id` for deterministic ordering.

### Versioning and identity

- `COMPARISON_SCHEMA_VERSION = "v1"` is recorded on every `ProposalComparison`.
- Baseline/candidate `input_fingerprint` and `proposal_fingerprint` are copied verbatim, never
  recomputed. Baseline/candidate `objective_set` and `correlation_id` are also copied, not
  recomputed or newly minted -- `compare_proposals` mints no new correlation ID for the comparison
  call itself.
- No combined `simulate_and_compare` service exists; callers compose `simulate_schedule()` +
  `compare_proposals()` themselves.

### No LLM/natural-language summary yet

- `compare_proposals` returns only typed facts. Turning these facts into a sentence a human or agent
  reads is explicitly deferred to a future presentation/UI/agent layer.

### Measured evidence

- 27 comparison tests passed.
- Full backend suite: 313 passed, 9 deselected.
- `ruff format --check`/`ruff check`/`mypy`: all clean.
- No production comparison bug was discovered. One test-authoring mistake (an incorrect
  `vehicles_used_count_delta` assertion in a scenario where both proposals used exactly one
  distinct vehicle each) was caught and corrected during verification -- not a `compare_proposals`
  defect. One recurrence of the already-documented macOS/uv `.pth` hidden-flag environment quirk was
  resolved the documented way (`chflags nohidden`), not a product defect.

## Scheduling API

### HTTP boundary

- `/v1/...` path versioning is the HTTP contract version only -- independent of
  `FINGERPRINT_SCHEMA_VERSION`, `COMPARISON_SCHEMA_VERSION`, `OBJECTIVE_SET_IDENTIFIER`, and the
  Alembic migration revision. These may coincide by accident, never by coupling.
- Four approved endpoints this stage: `POST /v1/schedules/generate`, `/simulate`, `/compare`, `GET
  /healthz`. No GET-by-id read-back endpoint and no readiness/deep-dependency probe.
- `dispatch_api.api` controllers are transport-only: each route handler calls exactly one
  `dispatch_api.services` function (or, for `/healthz`, nothing) and never invokes
  `dispatch_api.optimizer` or `independent_validator.validate_schedule*`/
  `explanations.explain_result` directly -- enforced by a static AST-based tripwire test. Plain
  typed-data imports from those two modules remain allowed (matches `dispatch_api.services.types`'s
  own existing pattern) -- only invoking their orchestration functions from a controller is
  forbidden.
- HTTP DTOs, domain models, application-service types, and persistence ORM models are four separate
  layers, never fused into one.

### Generate/simulate

- A successful `generate`/`simulate` call creates one new, immutable, permanently-retained
  `proposals` row and returns `201`. No mutable "schedule" aggregate exists yet -- `proposal_version`
  is a constant `1` this stage, present on every row so a future revision system (the later
  `manual-overrides` stage) does not require a schema migration to introduce the concept.

### Comparison

- `/compare` accepts only server-issued `proposal_id`s. The server reconstructs both trusted
  comparison inputs from its own canonical storage; a client-submitted `SchedulingResult`/
  `SchedulingExplanation` payload is never accepted as proposal fact. Unknown proposal IDs return
  `404 PROPOSAL_NOT_FOUND`.
- Comparison results are computed on demand and are not persisted -- only an `audit_events` row
  records that the comparison happened. No `comparisons` table was added.

### Persistence

- Four tables only: `scheduling_requests`, `proposals`, `idempotency_records`, `audit_events`. No
  users/companies/fleet/trips CRUD tables.
- Persisted payloads use canonical JSON-compatible serialization -- never pickle.
- Identical input fingerprints may share one immutable `scheduling_requests` row (dedup keyed by
  `input_fingerprint`; a row is never overwritten in place).
- PostgreSQL is the production database. SQLAlchemy 2.x + Alembic is the persistence/migration
  stack. SQLModel is not used, keeping ORM models independent of HTTP DTOs.

### Canonical serialization

- Canonicalization now lives in a new internal module, `dispatch_api.services.canonical`
  (`canonicalize`/`canonical_json`/`sha256_hex`) -- not exported from
  `dispatch_api.services.__init__`. `fingerprint.py` and `dispatch_api.api.persistence` both use it,
  so there is exactly one canonical serialization definition.
- A regression test proves `compute_input_fingerprint`/`compute_proposal_fingerprint` produce
  byte-identical output, on fixed sample inputs, before and after the refactor.

### Idempotency

- `Idempotency-Key` HTTP header, optional, for `/generate`/`/simulate` only -- fully distinct from
  `Correlation-ID`.
- Same key + same canonical request (`compute_input_fingerprint`) replays the original successful
  response with no recomputation; same key + a different request returns `409
  IDEMPOTENCY_KEY_CONFLICT`.
- The `(idempotency_key, endpoint)` primary key plus a conditional `UPDATE ... WHERE settled = false`
  are the sole concurrency authority -- never an in-memory check -- so two concurrent requests with
  the same key can never both create independent proposals.
- 24-hour retention, lazy expiry, no cleanup daemon -- an explicit MVP operational choice, not a
  permanent retention policy.

### Correlation

- `Correlation-ID` is the one canonical HTTP header (same name in both the request and the
  response -- no separate `X-`-prefixed response-only variant).
- Passed into `ScheduleCommand.correlation_id` for `generate`/`simulate`; if absent, the HTTP layer
  never mints its own UUID4 for these two endpoints -- the service layer's own existing default
  applies.
- `compare_proposals` still has no `correlation_id` parameter; a request-level `Correlation-ID` is
  resolved for `/compare`'s own audit event and response header only, never passed into
  `compare_proposals()` itself.
- Never used as, or conflated with, an idempotency key.

### Audit

- One durable `audit_events` row per HTTP operation outcome is sufficient this stage. `caller_type`
  is always `"http_api"`; `actor_id` is always `NULL` -- no authenticated identity is fabricated; the
  column exists, nullable, for a future `access-control` stage to populate.
- Successful proposal persistence + audit row + idempotency settlement commit atomically in one
  transaction. If any required write fails, the whole transaction rolls back and the response is
  `500 PERSISTENCE_FAILED` -- never `201` when the canonical record did not durably commit.
- Failure-observation auditing (recording that a definitive client/service error already happened)
  is best-effort: if that audit write itself fails, the caller still receives the original,
  already-determined error unchanged -- never a misleading `500` substituted for a valid `422`.

### Errors and security

- One stable, typed error envelope (`{"error": {code, message, correlation_id, details}}`) with a
  fixed table of machine-readable codes.
- No stack trace, SQL statement, `httpx`/Google Routes internal, credential, or raw
  `str(exc)`/`repr(exc)` of an untyped exception is ever exposed.
- A 5MB request-body cap is enforced by ASGI-level middleware before any route handler, service
  call, or database work runs. Every request DTO rejects unknown fields.
- No authentication, user, or API-key scheme was invented this stage.

### Travel provider

- `GoogleRoutesTravelTimeProvider` is constructed exactly once, at a single application-startup
  composition root, and injected into every request handler -- never constructed inside a route
  handler's own business code.
- Every API test injects `FakeTravelTimeProvider`; the default suite makes no real network call.

### Implementation discoveries (factual notes, not blockers)

- `starlette.middleware.base.BaseHTTPMiddleware` re-raises exceptions from the wrapped app in a way
  that bypasses `ExceptionMiddleware`'s own registered handlers -- the 5MB payload guard was
  rewritten as plain ASGI middleware instead.
- SQLite's dialect drops tzinfo through `DateTime(timezone=True)` on read -- a small
  `_as_aware_utc` normalizer in the repository layer restores it consistently and is a no-op on
  PostgreSQL, which round-trips it correctly.
- Real PostgreSQL testing caught an invalid test assumption SQLite's default-off foreign-key
  enforcement had hidden (an idempotency-settlement test referenced a `proposal_id` with no matching
  `proposals` row) -- fixed in both the SQLite and PostgreSQL test versions to match the real code
  path.
- The controller-boundary tripwire was refined mid-implementation to prohibit calling the core's
  orchestration entry points while still allowing legitimate shared type imports.
- No bugs were found in any previously-closed stage.

### Explicitly not yet true (stated precisely, not glossed over)

- No authenticated caller identity exists -- `actor_id` must eventually stop being `NULL` before
  real multi-user operational use, which requires the `access-control` stage.
- The PostgreSQL production database used here is verified reachable and correct in a temporary
  local instance only -- an actual deployed/configured production PostgreSQL remains a separate
  deployment concern, not established by this stage's tests.
- Approval-binding to an exact proposal/input/external-data version remains exactly as specified in
  `docs/BUILD_PLAN.md` and unbuilt.
- Every future product-facing caller (CSV import, frontend, agent/MCP adapters) must continue to
  call `dispatch_api.services` rather than bypass it, per `app-services-direct-optimizer-call-policy`
  and `docs/ARCHITECTURE.md`'s non-negotiable boundaries -- unchanged by this stage.

### Measured evidence

- Default backend suite: 355 passed, 14 deselected (`benchmark`/`live_provider`/`live_db`).
- Existing opt-in `benchmark` suite: unaffected, 8/8 passed.
- Opt-in `live_db`-marked PostgreSQL integration suite: 5/5 passed against a real local PostgreSQL
  instance (spun up temporarily for verification, then torn down); skips cleanly, never blocks
  default CI, when no `DISPATCH_TEST_POSTGRES_URL` is configured.
- Alembic `upgrade -> downgrade -> upgrade` verified on both SQLite and PostgreSQL.
- OpenAPI `operationId` stability and the controller-boundary tripwire are both directly tested.
- `ruff format --check`/`ruff check`/`mypy`: all clean.

## Database stage persistence completion

- The `database` stage closes based on repository reality: the `api` stage already delivered this
  stage's independently actionable core persistence (PostgreSQL, SQLAlchemy 2.x, Alembic,
  `scheduling_requests`/`proposals`/`idempotency_records`/`audit_events`, immutable proposal
  persistence, atomic transaction/audit semantics, PostgreSQL integration coverage). This stage's
  own work was narrowly scoped to fixing and permanently proving what the `api` stage already
  committed to, found by a dedicated stage-gap analysis
  (`docs/specs/database-persistence-completion.md`) -- not a new capability. This closeout does
  **not** imply approval persistence, execution persistence, authenticated actor/caller identity,
  or persisted routing/external-data snapshots exist; none were added.

### Idempotency-expiry state machine

- `claim_idempotency_key` is non-recursive, three branches:
  - **No existing row**: attempt a fresh `INSERT`; if a concurrent `INSERT` wins, re-read once
    (non-recursively) and evaluate the branches below against that authoritative state.
  - **Existing, unexpired row**: settled + same fingerprint → replay; settled + different
    fingerprint → `IdempotencyConflict` (`409`); unsettled → proceed without a fresh write
    (unchanged, pre-existing approved behavior).
  - **Existing, expired row**: reclaim atomically in place via a conditional `UPDATE ...
    WHERE idempotency_key = ? AND endpoint = ? AND expires_at <= ?`; affected-row-count decides
    the winner; the loser re-reads authoritative DB state once and applies the unexpired-row
    logic to it — never a second write attempt, never recursion.
- On a successful reclaim: `request_input_fingerprint` → the new request's fingerprint,
  `settled` → `false`, `response_status` → `NULL`, `response_body_json` → `NULL`, `proposal_id` →
  `NULL`, `created_at` → now, `expires_at` → a fresh 24h window. `idempotency_key`/`endpoint` are
  never touched — the same physical row is reused, not delete-then-insert. No stale response or
  proposal state survives reuse.
- **Root cause of the bug this replaces**: the prior implementation fell through to an `INSERT`
  against a still-existing expired primary key, raising `IntegrityError` on every attempt and
  recursing into the identical state until `RecursionError`, surfacing as `500 INTERNAL_ERROR`
  instead of the already-approved contract ("after expiry, a reused key is treated as brand
  new").

### Concurrency semantics

- The database remains the sole concurrency authority for expired-key reclaim — no in-memory
  lock exists. Two concurrent reclaim attempts against the same expired row cannot both believe
  they independently own the fresh claim: the conditional `UPDATE ... WHERE expires_at <= now`
  plus affected-row-count winner detection is the same mechanism shape already established and
  verified for `settle_idempotency_key`'s own `WHERE settled = false` pattern.
- **Implementation detail discovered while delivering the fix, not a new product capability**:
  SQLAlchemy's default `synchronize_session="evaluate"` mode re-evaluates a bulk `UPDATE`'s
  `WHERE` clause in Python against session-tracked objects, which hit the same naive-vs-aware
  datetime mismatch this file's existing `_as_aware_utc` helper already works around for reads
  (SQLite's dialect does not round-trip `tzinfo`). Fixed with
  `execution_options={"synchronize_session": False}` on that one statement — the real SQL-level
  comparison, executed by the database engine against actual column values, was never affected;
  every caller already re-reads fresh state immediately afterward.

### Migration regression coverage

- `apps/api/tests/api/test_migrations.py` permanently verifies, against a throwaway SQLite
  database: `alembic upgrade head` (asserting the actual current head revision and that all four
  tables exist), `alembic downgrade -1` (asserting no head revision and none of the four tables
  exist), then `alembic upgrade head` again (asserting head/table state once more). This is the
  file the original `docs/specs/scheduling-api.md` file plan named but never created — it
  replaces reliance on manual-only migration verification.
- The existing opt-in PostgreSQL `live_db` migration coverage
  (`test_migration_applies_cleanly_to_a_clean_postgres_database`) is unchanged and was re-run
  successfully against a real local PostgreSQL 17 instance during this stage.

### Scheduling-request dedup coverage

- Two distinct generate operations with byte-identical `SchedulingRequest` content (no shared
  `Idempotency-Key`) are now directly regression-tested to produce exactly one
  `scheduling_requests` row and two distinct `proposals` rows, both referencing that same
  `input_fingerprint` — proven at the HTTP level and, separately, via a repository-level
  two-session interleaving test of `upsert_scheduling_request`.
- No new dedup mechanism was introduced: the existing `SAVEPOINT` + primary-key-uniqueness design
  was already correct and is reused unchanged.

### Scope boundaries preserved

- No new table, approval ID, execution ID, actor/auth identity, new retention policy, cleanup
  job, mutable-schedule concept, frontend/API behavior change, connector/source identity, routing
  snapshot, or index/FK added merely as hardening.
- Future unchecked work stays owned by the stage that actually owns it: approval IDs and
  approval-outcome audit facts → `approval-workflow`; execution IDs/outcomes → a future
  execution/connector workflow, not yet defined; actor/caller identity → `access-control`;
  persisted routing/external-data snapshot binding → future approval/pilot/provider work. None of
  these were moved into `database` merely to make this stage look more complete.

### Measured evidence

- Database completion spec commit `f43c4f8`; implementation commit `11bef94`.
- Full backend suite: 363 passed (up from 355 — the 8 new tests), 14 deselected, unchanged tier
  composition (`benchmark`/`live_provider`/`live_db`).
- Existing opt-in `benchmark` suite: unaffected, 8/8 passed.
- Opt-in `live_db`-marked PostgreSQL suite: 5/5 passed against a real local PostgreSQL 17 instance
  (spun up temporarily for verification, then torn down); the expired-key reclaim fix was
  additionally manually verified directly against that same instance.
- `ruff format --check`/`ruff check`/`mypy`: all clean across 83 source files.
- No bug was found in any other, previously-closed stage.

## CSV import connector

- The `csv-import` stage closes on the connector boundary it delivers, not on durable persistence.
  `dispatch_api.connectors.csv.import_csv_bundle` (`docs/specs/csv-import.md`) satisfies "preserve
  external source IDs and import provenance for later reconciliation" **through the connector's own
  result contract** — every call returns typed `ImportProvenance`/`RowProvenance`. This is **not**
  durable database storage; no persisted-provenance table or upload caller exists yet, and none is
  claimed to.

### Boundary

- CSV is an inbound adapter only. CSV-specific concepts (rows, headers, filenames, line numbers,
  parsing errors) never enter the optimizer, constraints, independent validator, explanations, or
  `dispatch_api.services` — enforced by a static tripwire test that
  `dispatch_api/connectors/csv/*.py` never imports `dispatch_api.optimizer`, `dispatch_api.services`,
  or an LLM SDK. The connector's only successful output is the existing, unmodified
  `SchedulingRequest`.

### Bundle

- V1 is multiple fixed-schema files, not a ZIP, multi-section CSV, or XLSX. Required: `metadata.csv`,
  `trips.csv`, `vehicles.csv`, `drivers.csv`, `pairings.csv`. Optional: `vehicle_type_compatibility.csv`.
  Column names are exact-match, case-sensitive — no fuzzy matching, no AI column inference, no
  user-configurable mapping UI.

### Parsing

- Python stdlib `csv` only — no pandas/openpyxl/polars/pyarrow. Two ordered passes: a structural
  pass (primitive parsing, coordinate range, enum/datetime validation, duplicate-ID and reference
  detection, field-length checks) accumulates every error across every file; only if that pass is
  completely clean does a canonical pass construct one `SchedulingRequest` and call the existing,
  unmodified `validate_scheduling_request()` — IV1-IV9 logic is never reimplemented. Each canonical
  `InputValidationError` maps back to its exact source row via an internal id-to-provenance table;
  a static test proves every current `InputValidationError` branch attaches a `trip_id`/
  `vehicle_id`/`driver_id`, so no fake row number is ever fabricated.

### Failure semantics

- All-or-nothing. The importer accumulates as many deterministic errors as it safely can in one
  pass, but `CsvImportResult.scheduling_request` is `None` whenever any structural or canonical
  error exists — no bad row is ever silently dropped in favor of scheduling the remainder.

### Datetime and coordinates

- Every datetime column requires full ISO-8601 with an explicit UTC offset; a naive result is
  explicitly rejected (`INVALID_DATETIME`) before ever reaching `Trip`/`Vehicle`/`Driver`
  construction. `metadata.csv`'s `operating_day` additionally requires a strict `YYYY-MM-DD` regex
  prefilter, since Python 3.11+'s `date.fromisoformat` is more lenient than the approved contract
  (see "Implementation discoveries" below).
- Every latitude/longitude cell must parse as a float **and** fall within a physically valid range
  (`-90.0..90.0` latitude, `-180.0..180.0` longitude) — either failure is `INVALID_COORDINATE`. No
  geocoding, address validation, road-network validation, or GPS-precision rule was added.

### IDs and provenance

- CSV source IDs are used directly as canonical `TripId`/`VehicleId`/`DriverId` — no hashing,
  UUID-wrapping, or namespacing. These IDs are identities within the imported bundle only, never
  claimed globally unique across operators, imports, or days, and never claimed durable
  cross-system identities.
- `ImportProvenance`/`RowProvenance` are typed connector outputs only, returned on every call
  (including failed imports, whenever files could be read and hashed). `import_id` (UUID4 by
  default, injectable) and `imported_at` (injectable) identify the import event, not the content —
  neither affects the canonical `SchedulingRequest` or any downstream `input_fingerprint`. Repeated
  identical bytes may produce the same `bundle_fingerprint` and `SchedulingRequest` content but a
  different `import_id` each time; this is expected.

### Fingerprints

- `file_hashes` holds one SHA-256 digest per file; `bundle_fingerprint` is a deterministic SHA-256
  over all file bytes concatenated in a fixed, documented order (filenames sorted alphabetically).
  These are content identity/integrity digests only — never described or used as authentication, a
  signature, proof of uploader identity, or tamper-proof evidence.

### Compatibility file

- `vehicle_type_compatibility.csv` is optional. Absent: identity-only, auto-derived from
  `vehicles.csv`'s used types. Present: the complete compatibility definition for the bundle, never
  unioned with the identity default. Keyed by a vehicle's actual `vehicle_type`, whose value set
  holds every `Trip.required_vehicle_type` it may serve (verified against
  `constraints.check_hc3_vehicle_type_compatibility`'s exact contract) — not assumed symmetric, no
  reverse row added automatically.

### Limits

- Plain connector-owned constants, not environment/config-file infrastructure: 5 MB per file, 5,000
  data rows per file, 2,000 characters per field. A violation fails the whole import with a typed
  error, never a partial success. UTF-8 required; a UTF-8 BOM is accepted and stripped.

### Implementation discoveries (factual notes, not blockers)

- The initial spec draft omitted `CsvImportResult`'s exact dataclass definition (referenced but
  never written out) — caught and corrected in a separate commit before implementation began.
- Python 3.12's `date.fromisoformat` accepts compact `YYYYMMDD` (more lenient than 3.10 and
  earlier), so the connector adds an explicit strict-date prefilter to preserve the approved
  `YYYY-MM-DD`-only contract. Neither finding is a product defect.

### Measured evidence

- CSV-import spec commits `1fdf158` (Q1-Q7 decisions approved) and `32d0a6c` (added the omitted
  `CsvImportResult` shape); implementation commit `2fed83c`.
- 36 new connector tests pass, covering all 32 approved test requirements.
- Full backend suite: 399 passed, 14 deselected (unchanged tier composition —
  `benchmark`/`live_provider`/`live_db`).
- Existing opt-in `benchmark` suite: unaffected, 8/8 passed.
- `ruff format --check`/`ruff check`/`mypy`: all clean across 91 source files.
- No bug was found in any other, previously-closed stage.

## Operator frontend

- The `frontend` stage closes on a working, tested operator workspace built entirely on the
  already-approved `dispatch_api.api` contracts, plus exactly one minimal backend addition. It does
  **not** claim proposal history/retrieval, in-app editing, authentication, or approval exist —
  none were added, and none are claimed to be.

### Stack

- Next.js (App Router), TypeScript, pnpm — client-rendered, no SSR/server-component complexity
  added merely because Next.js supports it. Pinned, installed versions: Next.js `16.3.3`,
  React/React DOM `19.2.8`, TypeScript `5.9.3`, pnpm `11.24.0`, Tailwind CSS `4.3.3`, TanStack Query
  `5.102.8`, `@radix-ui/react-tabs` `1.1.21`, `openapi-typescript` `7.13.0`, Vitest `4.1.11` with
  React Testing Library and `jest-axe`, ESLint `9.39.5`.
- **Next.js/App Router is the architectural choice — not a permanent commitment to major version
  16.** The specific release is an implementation-time detail, pinned in `package.json`/
  `pnpm-lock.yaml`.
- **ESLint 9.39.5, not 10.x, is intentional**: `eslint-plugin-react` (pulled in transitively by
  `eslint-config-next`) declares a hard peer cap of `eslint <9.8` and crashes under ESLint 10 in the
  verified environment (`contextOrFilename.getFilename is not a function`). This is a current
  upstream ecosystem gap, never framed as a Dispatch Systems product defect.

### Operator workflow

- One route, `/`. Progressive sections, not route-per-step navigation: import → review validity →
  generate → inspect schedule/unscheduled explanations → re-import modified CSV → simulate →
  compare. No `/schedules/[proposalId]` or other per-proposal route; no proposal history/retrieval
  UI.

### State semantics

- Workspace operational state is in-memory React state only. No `SchedulingRequest`/proposal/
  explanation payload is ever written to `localStorage`/`sessionStorage`. A browser refresh returns
  to the empty starting workspace — nothing is silently recovered, and refresh recovery is never
  implied. Server-persisted `proposals` rows are unaffected and remain durable; the frontend simply
  has no retrieval/history UI to reach them yet.

### CSV frontend/API integration

- `POST /v1/imports/csv` (`operation_id="importCsvV1"`) — a thin adapter over `import_csv_bundle()`
  reproducing no CSV validation logic itself. `multipart/form-data`, five required CSV parts plus
  one optional compatibility part. Connector-decided malformed-data outcomes return a typed `200`
  `CsvImportResponseDTO`; a malformed HTTP request returns `422`; an import aggregate size violation
  returns `413`; a genuine internal defect returns `500`.

### Request-limit architecture

- Existing `/v1/schedules/*` routes retain their pre-existing, byte-for-byte unchanged 5MB body
  cap. `/v1/imports/csv` has its own, separate ~32 MiB aggregate multipart cap (6 × the connector's
  approved 5 MiB-per-file ceiling + a multipart-overhead margin). The connector's own per-file
  validation remains fully authoritative for individual files. Limits are path-aware, never
  globally removed.
- **Measured scheduling-request sizes**: 30/6/6 trips-vehicles-drivers → 0.018MB; 150/20/20 →
  0.087MB; 500/50/50 → 0.281MB (~18x under the 5MB limit); the connector's own theoretical maximum
  (5,000 trips **and** 5,000 vehicles **and** 5,000 drivers simultaneously) → ~5.081MB, marginally
  over the unwidened 5MB limit; a single file alone at its 5,000-row cap with small companion files
  → 2.601MB (no mismatch). **Neither existing limit was widened to accommodate this.** The
  connector's theoretical maximum must never be represented as a supported or pilot-validated
  scheduling scale — see the new unchecked scale-contract-reconciliation item in
  `docs/BUILD_PLAN.md`.

### OpenAPI/type strategy

- `apps/api/scripts/export_openapi.py` deterministically exports the live FastAPI OpenAPI schema to
  a committed `apps/api/openapi.json` — no running server required. `pnpm gen:api-types` generates a
  committed `src/lib/api/types.ts` via the `openapi-typescript` CLI. No DTO interface is
  hand-duplicated anywhere in `apps/web`. One hand-written thin `fetch` client
  (`lib/api/client.ts`) is the normal browser HTTP boundary — no runtime client/hooks codegen.

### Frontend HTTP boundary

- `lib/api/client.ts`'s `apiRequest()` is the only `fetch()` call site in `apps/web` (a static test
  enforces this). Domain wrappers expose exactly `importCsvBundle`, `generateSchedule`,
  `simulateSchedule`, `compareSchedules`, `checkHealth`. Typed `ApiError`
  (`code`/`message`/`correlationId`/`details`) is preserved verbatim; browser calls hit same-origin
  `/api/...`, proxied by `next.config.ts`'s `rewrites()` to a server-only `BACKEND_URL` — no CORS
  middleware, no backend URL/Google Routes/database credentials ever reach the browser (a static
  test confirms no Google/provider reference exists anywhere in `apps/web/src`).

### Simulation semantics

- Simulation candidates come only from re-importing a modified CSV bundle through the same
  `ImportPanel`; no in-app field editing, trip CRUD, inline table editing, or drag/drop. A simulated
  proposal is visibly marked "Simulation — not executed," distinct from a "Generated" badge — never
  colored red/green. No "Approve"/"Live"/"Dispatched"/"Executed" language exists anywhere, since
  those workflows do not exist.

### Schedule and explanation semantics

- Schedule view: one operational table grouped by driver/vehicle pairing, ordered by pickup time,
  showing trip identity, pickup/dropoff time, and appointment lateness where the backend provides an
  `APPOINTMENT_LATENESS` fact. Unscheduled view: every backend reason code mapped through a small,
  static, frontend-owned label lookup that performs zero inference — no code-combining, no severity
  ranking, no fix suggestions, no LLM anywhere in the frontend.

### Comparison semantics

- Renders backend compatibility, metrics, preference, assignment changes, and exception changes
  verbatim. `NOT_COMPARABLE` is always clearly labelled, with factual deltas still shown; the
  frontend never invents "better" for incompatible proposals and never adds a tie-breaker beyond the
  backend's own SO1/SO2 result.

### Accessibility/UX

- Desktop-first; tablet remains usable via horizontally-scrolling table containers; no mobile-first
  redesign. Real `<table>`/`<th scope="col">` markup; every file input is a real, labeled, keyboard-
  reachable `<input type="file">`; Radix tabs provide correct keyboard/ARIA behavior; every status
  distinction pairs text with color, never color alone; visible focus rings preserved globally. 4
  `jest-axe` checks pass with zero critical violations.

### Minimal backend change

- The frontend stage added only what its own UI needed to expose the already-approved CSV
  connector: `POST /v1/imports/csv`, its DTO/mapping, OpenAPI support, and the path-aware
  request-size change. No `GET` proposal endpoint, mutable schedule, authentication, approval
  workflow, export, or vendor connector was added — each remains owned by its own future stage.

### Implementation findings (factual notes, not blockers)

- `python-multipart` was required by FastAPI for multipart file uploads — a new backend dependency,
  not previously needed since no prior endpoint accepted a file.
- ESLint 10 is incompatible with the verified `eslint-config-next`/`eslint-plugin-react` dependency
  chain (see "Stack" above) — a current upstream gap, not a product defect.
- A connector-valid `SchedulingRequest` can, at the connector's own theoretical maximum only,
  exceed the existing 5MB `/generate`/`/simulate` limit; every realistic tested operator scale does
  not (see "Request-limit architecture" above). Neither existing API limit was silently widened.
- No scheduling/core business-rule bug was discovered in any previously-closed stage.

### Live integration verification

- The Next.js dev-server rewrite proxy was verified live against a real running FastAPI backend:
  real `/healthz` and a real multipart CSV import were both correctly forwarded, and the returned
  `scheduling_request` matched the expected `SchedulingRequestDTO` representation exactly.
- A real browser `/generate` call against the live Google Routes provider was **not** performed —
  no authorized `DISPATCH_GOOGLE_ROUTES_API_KEY` was available, unchanged from the travel-provider
  stage. This is **not** represented as full live end-to-end provider verification. The
  `/generate`/`/simulate` round-trip is instead proven hermetically, with the existing fake
  travel-time provider (`test_valid_scheduling_request_is_accepted_by_generate`).

### Measured evidence

- Frontend spec commits `0636608` (original proposal) and `8dcf752` (Q1-Q10 decisions approved);
  backend-enabling implementation commit `ab91f4c`; frontend implementation commit `0f71aef`.
- Frontend: 35/35 tests passed across 10 files (Vitest/React Testing Library/`jest-axe`); `tsc
  --noEmit` clean; ESLint clean (0 errors/warnings); `next build` clean; generated OpenAPI types
  compile; 4 `jest-axe` checks pass with zero violations.
- Backend: full suite 410 passed, 14 deselected (up from 399); CSV/API frontend-enabling regression
  coverage (18 new tests) passes; existing opt-in `benchmark` suite unaffected (8/8 passed); `ruff
  format --check`/`ruff check`/`mypy`: all clean across 95 source files.
- No bug was found in any other, previously-closed stage.

## Manual overrides

- The `manual-overrides` stage closes on a typed, traceable operator-override capability that
  modifies a **derived** `SchedulingRequest`, never a `SchedulingResult` directly, and never mutates
  the baseline persisted proposal/input. It does **not** claim approval, execution, authenticated
  actor identity, or override history/retrieval exist -- none were added, and none are claimed.

### Flow

```text
baseline persisted proposal/input (immutable)
      |
typed ManualOverrideRequest (baseline_proposal_id + baseline_proposal_fingerprint + changes)
      |
apply_manual_overrides()  -- pure, deterministic, structural only, no I/O, no optimizer call
      |
derived SchedulingRequest
      |
simulate_schedule()  -- existing, unmodified: IV1-IV9 -> optimizer -> independent_validator ->
      |                  explanations
new SimulationResult
      |
persisted as a new "simulated" proposal, plus a manual_overrides trace row, on success only
      |
frontend calls the existing, separate POST /v1/schedules/compare
```

### Supported V1 overrides

- Trip pickup window, trip dropoff window, trip appointment time, trip required vehicle type, trip
  passenger count, trip wheelchair passenger count, trip exclusion, vehicle availability window,
  driver shift -- nine types total, each a deterministic replacement of an existing
  `SchedulingRequest` field.
- Explicitly unsupported (`422 OVERRIDE_UNSUPPORTED`): forced driver assignment, forced vehicle
  assignment, locked assignment, exact pickup-time lock, location editing, pairing-level overrides,
  new-trip creation, and any new hard constraint or optimizer objective. The first three need new
  solver-side logic (not a `SchedulingRequest` field change); pairing-level "availability" is not a
  real field anywhere in the domain model; new-trip creation is a data-entry capability the existing
  CSV re-import flow already covers.

### Pure application

- `dispatch_api.overrides.apply_manual_overrides(baseline, changes) -> OverrideApplicationResult`
  performs no I/O, no optimization, and never calls `dispatch_api.services`. Every changed entity is
  produced via `dataclasses.replace()`; the baseline and its nested dataclasses are never mutated in
  place -- directly regression-tested. A structural pass checks target existence and intra-command
  conflicts (two changes of the identical type on one entity, or an exclusion combined with any
  other change to that trip) but never duplicates IV1-IV9 -- those remain exactly where they already
  live, in `validate_scheduling_request()`, reached downstream via the existing, unmodified
  `simulate_schedule()`. Any structural error means the whole command is atomic: no partial
  application, `derived_request is None`.

### Trip exclusion

- Removes the targeted trip only from the **derived** candidate request. No `active`/`excluded`
  field was added to the canonical `Trip` model -- the domain model has no such concept and none was
  invented. A dangling relationship left behind by an exclusion (e.g. another retained trip's
  `return_trip_id` referencing the excluded trip) is left for the existing, unmodified
  `validate_scheduling_request()` (IV5) to reject, never silently repaired.

### Baseline reconstruction

- The baseline `SchedulingRequest` is reconstructed only from the server's own persisted
  `SchedulingRequestRow.canonical_request_json` (a new `scheduling_request_from_json()`
  reconstructor, mirroring `dto/schedule_result.py`'s existing `schedule_result_from_json`/
  `explanation_from_json` pattern) -- never from client-submitted input. Proven lossless by a
  round-trip regression test exercising every optional field, set, and nested `Location`/
  `TimeWindow` type: `scheduling_request_from_json(canonicalize(x)) == x`.

### Stale-baseline protection

- `POST /v1/schedules/{proposal_id}/overrides/simulate` requires the request body's
  `baseline_proposal_fingerprint` to match the stored proposal's own `proposal_fingerprint`. A
  missing baseline returns `404 BASELINE_PROPOSAL_NOT_FOUND`; a mismatch returns
  `409 BASELINE_PROPOSAL_MISMATCH`. No HTTP ETag/`If-Match` mechanism exists yet -- a body-field
  comparison matches this project's existing body-centric DTO style.

### Persistence

- One new `manual_overrides` table: `override_id`, `baseline_proposal_id`,
  `baseline_proposal_fingerprint`, `resulting_simulation_proposal_id` (`NOT NULL`, FK to
  `proposals`), `submitted_at`, `correlation_id`, `actor_id` (always `NULL`), `reason` (optional),
  `override_command_json` (canonical override changes), `outcome`, `error_code`. Its minimal
  purpose: durable traceability of an operator-submitted override -- baseline proposal identity,
  resulting simulation proposal identity, the canonical command, and an optional reason. A row is
  written **only for a successful** override (structural pass clean, `simulate_schedule()`
  succeeds, persistence commits) -- narrower than the originally drafted spec, which proposed
  tracing every attempt with a nullable `resulting_simulation_proposal_id`. A rejected attempt gets
  no `manual_overrides` row, only a best-effort `manual_override_failed` `audit_events` row. Does
  not imply approval exists, execution exists, or authenticated actor identity exists.

### Audit

- `audit_events`' existing schema is unchanged -- no new column. Two new `event_type` values only:
  `manual_override_simulated` (success) and `manual_override_failed` (any failure), using the
  existing `insert_audit_event()` function and columns exactly as `/generate`/`/simulate`/`/compare`
  already populate them. `actor_id` remains `NULL` until the `access-control` stage exists.

### Idempotency

- `Idempotency-Key` is **required** on this endpoint -- modified from the originally drafted spec's
  recommendation that it stay optional like `/generate`/`/simulate`. A missing header returns
  `422 REQUEST_SCHEMA_INVALID`. The idempotency fingerprint covers the baseline proposal id,
  baseline proposal fingerprint, canonical override changes, and reason. Same key + identical
  command replays the stored response with no duplicate `manual_overrides` row or simulation
  proposal; same key + a materially different command returns `409 IDEMPOTENCY_KEY_CONFLICT`. Uses
  the existing database-authoritative `claim_idempotency_key`/`settle_idempotency_key` mechanism
  unchanged -- no second idempotency system. Correlation ID remains separate from idempotency key.

### Simulation

- Manual overrides always invoke `simulate_schedule()`, never `generate_schedule()` -- an override
  is always exploratory. The result remains labelled "Simulation -- not executed," identical in
  kind to any other simulation.

### Comparison

- The override endpoint returns only the override result; the frontend then calls the existing,
  separate `POST /v1/schedules/compare` itself -- no inline comparison, no new comparison logic.
  Because the derived request's content differs from the baseline's, `compare_proposals` correctly
  returns `NOT_COMPARABLE` for objective (SO1/SO2) preference while still returning factual
  metric/assignment/exception deltas -- proven by a live HTTP test, not just asserted. The existing
  comparison safety rule was not weakened to accommodate this.

### Frontend

- A small "Simulate change" form next to the inspected proposal: pick one of the 9 supported types,
  pick the target entity from the frontend's own known `SchedulingRequestDTO` (never free-typed
  against an unknown id), enter the new value, an optional reason, submit. The V1 form submits one
  change at a time even though the backend union supports multiple changes per command. A
  client-generated idempotency key is stable across retries of an unchanged command, replaced only
  when the operator edits a field. On success: the new simulation proposal is added to the workspace
  with the existing "Simulation -- not executed" badge, and the existing, separate
  `compareSchedules()` call is triggered automatically, rendered by the existing, unmodified
  `ComparisonView`. No spreadsheet-style inline editing across the whole schedule table, no
  drag/drop.

### PostgreSQL verification

- Run specifically before closing this stage, against a real, temporary local PostgreSQL 17
  instance (spun up for verification, then torn down) -- not just SQLite. Proved: the `0001` ->
  `0002` -> downgrade -> `0002` migration cycle; `manual_overrides`' two foreign keys to `proposals`
  are actually enforced (a dangling reference raises `IntegrityError`, which SQLite's default-off FK
  enforcement cannot prove); a successful override atomically persists the simulation proposal,
  `manual_overrides` row, audit event, and settled idempotency record together; same-key/same-command
  replay creates no duplicate row; same-key/different-command returns `409
  IDEMPOTENCY_KEY_CONFLICT`; a forced mid-persistence failure rolls back with no orphan proposal or
  `manual_overrides` row, and the idempotency claim itself correctly remains unsettled, allowing a
  clean retry. 11/11 opt-in `live_db` tests pass (5 pre-existing + 6 new, narrowly scoped, sharing
  the existing schema-reset/migrate harness via a new `tests/api/live_db/conftest.py` rather than a
  second integration harness).

### Benchmark status (recorded truthfully, not glossed over)

- The existing opt-in large-tier (60-trip) optimizer benchmark was flaky during this stage's
  verification: two separate runs each failed a different test at the existing solve-time/`OPTIMAL`
  ceiling (one a timing miss at 33.12s vs. a 25.0s ceiling, one a non-`OPTIMAL` CP-SAT status on the
  identical 60-trip case). This stage changed zero lines of `optimizer.py`, `constraints.py`,
  `travel.py`, or any `sample_data`/`sample-data` file (confirmed by `git diff` against the pre-stage
  commit). This is the project's already-documented steep/non-linear solver-scaling and
  machine-load sensitivity at this tier (see "Sample datasets"/"Travel provider" sections above),
  not a manual-overrides regression. Small/medium benchmark tiers and both deterministic-generation
  checks were run and pass. **This is not described as "8/8 benchmark tests passed" -- it was not
  run to a clean pass this stage.**

### Live browser / live provider status

- No real browser click-through was performed -- the Chrome browser-extension connection was not
  available in this environment. The live Next.js rewrite proxy was smoke-tested against a real
  running FastAPI backend (`/healthz` and a real CSV import, both correctly forwarded). A real
  browser `/generate` call against the live Google Routes provider was **not** performed, for the
  same pre-existing reason recorded at the travel-provider/frontend stages (no authorized
  `DISPATCH_GOOGLE_ROUTES_API_KEY`) -- this is not described as full live end-to-end verification.
  The pre-existing live-provider MVP-pilot-gate requirement remains unchecked, unchanged by this
  stage.

### Measured evidence

- Original spec commit `4f784f5`; approved-decisions spec revision commit `b37060e`; backend
  implementation commit `72c1d13`; frontend implementation commit `19f490c`; PostgreSQL verification
  test commit `d1a99fe`.
- Backend: 24 pure `apply_manual_overrides` tests pass; 21 HTTP integration tests pass; full default
  suite 455 passed, 20 deselected (`benchmark`/`live_provider`/`live_db`, up from 14 deselected --
  6 new opt-in `live_db` tests added); `ruff format --check`/`ruff check`/`mypy`: all clean across
  102 source files.
- PostgreSQL (`live_db`, opt-in): 11/11 passed (5 pre-existing + 6 new) against a real temporary
  local PostgreSQL 17 instance.
- Frontend: 40/40 tests passed across 11 files (Vitest/React Testing Library); ESLint clean; `tsc
  --noEmit` clean; `next build` clean.
- Benchmark: large-tier (60-trip) flaky across two runs (see "Benchmark status" above, not a clean
  pass); small/medium tiers and both deterministic-generation checks pass.
- No bug was found in any other, previously-closed stage.

## Approval workflow

- The `approval-workflow` stage closes on a typed, auditable capability that lets a human explicitly
  approve one exact, already-persisted proposal. It does **not** claim execution, write-back, export,
  authenticated actor identity, revocation, multi-approver/quorum semantics, or routing/external-data
  freshness verification exist -- none were added, and none are claimed.

### The central distinction

- **Exact proposal approval** means: a human explicitly approved this exact persisted proposal and
  exact persisted `SchedulingRequest` identity, bound by `proposal_id`, `proposal_version`,
  `proposal_fingerprint`, `input_fingerprint`, and an immutable approval record. This is what this
  stage built.
- **Operational / execution readiness** does **not** exist yet. Approval does not prove: routing
  conditions remain current, the original `TravelEstimate` inputs are still applicable, live
  operational data has not changed, the proposal has been dispatched/executed, or the proposal is
  safe to write back to another system. Future consequential-action stages must add whatever
  external-data/routing freshness or snapshot checks are required before an approved proposal may
  drive execution. This distinction is never blurred in code, docstrings, or docs for this stage.

### Approval record schema

- One new `approvals` table: `approval_id` (PK), `proposal_id` (`UNIQUE`, FK to `proposals`),
  `proposal_version`, `proposal_fingerprint`, `input_fingerprint`, `approved_at`, `correlation_id`,
  `actor_id` (nullable, always `NULL` until `access-control`), `note` (nullable). The `UNIQUE`
  constraint on `proposal_id` is the authoritative one-approval-per-proposal enforcement, not
  application-level logic alone.

### Binding semantics

- `approve_proposal()` never recomputes, re-runs, or re-derives a proposal's fingerprints from
  stored data to decide whether to approve -- it compares the caller-supplied
  `expected_proposal_fingerprint` and `expected_input_fingerprint` against the two values already
  stored on the persisted `ProposalRow` at approval time, and requires **both** to match (reversing
  the spec draft's original single-fingerprint recommendation). A mismatch on either raises
  `ApprovalPreconditionError` accumulating **all** mismatch reasons found, never just the first.

### Service-layer capability names

- Three functions, each deliberately named to avoid implying execution authorization:
  `approve_proposal()` (creates the approval, pure, raises `ApprovalPreconditionError` on mismatch),
  `check_proposal_approval()` (pure, non-raising, mirrors `validate_schedule`'s pattern, returns a
  `ProposalApprovalCheck`), `require_exact_proposal_approval()` (fail-loud wrapper, mirrors
  `validate_schedule_or_raise`). Rejected names: `require_valid_approval()` and
  `check_approval_validity()` -- both were judged to misleadingly imply that approval alone proves
  something is "valid" for execution. Approval-creation logic lives entirely in this explicit
  application-service layer (`dispatch_api.services.approval`), never inline in the HTTP router --
  the router is a thin adapter that loads the proposal, checks idempotency, calls
  `approve_proposal()`, and persists the result.

### Approvable proposal types

- Both generated and simulated proposals are approvable through the identical endpoint and service
  call -- approval does not change or reinterpret a proposal's kind. A simulated proposal keeps its
  existing "Simulation -- not executed" badge after approval; the frontend renders the Approved badge
  additively alongside the existing kind badge, never replacing it.

### Invalidation / inheritance

- No explicit revoke/invalidate/unapprove mechanism was built. Invalidation is satisfied
  structurally: proposals are immutable and every regeneration (re-import, re-generate,
  re-simulate, or a manual override's resulting simulation) produces a brand-new `proposal_id` with
  its own row and no approval, so there is nothing stale to invalidate -- an approval for proposal A
  never applies to a different proposal B, by construction of the `UNIQUE(proposal_id)` constraint
  and the fact that `approve_proposal()` is always called with one specific `proposal_id`.

### HTTP contract

- Exactly one new endpoint: `POST /v1/schedules/{proposal_id}/approve` (`operation_id
  approveScheduleV1`). No `GET` (retrieve approval status/history), no revoke/`DELETE`, no
  bulk-approve, and no list/history UI -- matching the frontend stage's own minimal-backend-change
  precedent. Error codes, adopted verbatim from the approved spec: `PROPOSAL_NOT_FOUND` (404),
  `PROPOSAL_FINGERPRINT_MISMATCH` (409), `INPUT_FINGERPRINT_MISMATCH` (409),
  `PROPOSAL_ALREADY_APPROVED` (409), `IDEMPOTENCY_KEY_CONFLICT` (409), `IDEMPOTENCY_KEY_REQUIRED`
  (422), `APPROVAL_PERSISTENCE_FAILED` (500), `INTERNAL_ERROR` (500).

### Idempotency

- `Idempotency-Key` is **required** (`422 IDEMPOTENCY_KEY_REQUIRED` if missing), matching
  manual-overrides' precedent rather than `/generate`/`/simulate`'s optional header. The idempotency
  fingerprint covers `{proposal_id, expected_proposal_fingerprint, expected_input_fingerprint,
  note}`. Same key + identical command replays the stored response; same key + a materially
  different command returns `409 IDEMPOTENCY_KEY_CONFLICT`. Uses the existing
  `claim_idempotency_key`/`settle_idempotency_key` mechanism unchanged.

### Duplicate approval

- A second approval attempt against an already-approved proposal returns `409
  PROPOSAL_ALREADY_APPROVED` with the existing approval's identity in the error's `details`, and
  writes a best-effort failure audit event -- unlike the 404/`IDEMPOTENCY_KEY_REQUIRED` paths, which
  are not audited. The database `UNIQUE(proposal_id)` constraint is the authoritative enforcement;
  the router's own pre-check exists only to return a clean typed error rather than a raw
  `IntegrityError`.

### Transaction and audit semantics

- A successful approval atomically commits three things together: the `approvals` row, a
  `proposal_approved` `audit_events` row (via the existing `insert_audit_event()`, no new columns),
  and the settled idempotency record. Any failure during this atomic step rolls back and returns
  `500 APPROVAL_PERSISTENCE_FAILED`, leaving the idempotency claim unsettled so a retry is clean.
  `actor_id` remains `NULL` everywhere on `approvals` -- no authenticated caller identity was
  fabricated to fill it.

### Frontend

- A deliberate two-step confirmation ("Approve this proposal" -> a confirmation panel showing the
  truncated `proposal_id`, kind, and both fingerprints, plus an optional note -> "Confirm
  approval"/"Cancel"), never a single-click action. No "Executed"/"Dispatched"/"Live"/"Sent"
  language anywhere -- the confirmation panel and the post-approval status box both state plainly
  that the approval applies only to this exact proposal. The Approved badge renders additively next
  to the existing kind (Generated/Simulation) badge, never replacing it. A client-generated
  idempotency key is regenerated only when the proposal or note actually changes (`useEffect` +
  `useRef`, since `crypto.randomUUID()` is impure and cannot run during render).

### Routing / external-data gap (restated, not solved)

- Confirmed by direct code inspection: `TravelEstimate` values and provider identity
  (`PROVIDER_VERSION`, `ROUTING_MODE` for the Google Routes provider) are never persisted anywhere
  in this codebase. This stage persists `proposal_fingerprint` and `input_fingerprint` (covering the
  `SchedulingRequest`/`SchedulingResult` content) but **not** a routing/external-data snapshot.
  Option A (approval binds to the exact immutable proposal; routing-snapshot binding deferred) was
  chosen over routing-snapshot-binding or full operational-readiness alternatives considered during
  spec drafting. This gap is not solved by this stage -- see the still-unchecked
  `docs/BUILD_PLAN.md` master-checklist item on binding approved proposals to persisted
  input/external-data/routing-snapshot versions.

### PostgreSQL verification

- Run against a real, temporary local PostgreSQL 17 instance (spun up for verification, then torn
  down). Proved: the `0002` -> `0003` -> downgrade -> `0003` migration cycle; the FK to `proposals`
  and the `UNIQUE(proposal_id)` constraint are both actually enforced (a dangling reference and a
  duplicate-proposal insert each raise `IntegrityError`, proven by direct tests); atomic persistence
  of approval + audit + settled idempotency; same-key/same-command replay creates no duplicate row;
  same-key/different-command returns `409 IDEMPOTENCY_KEY_CONFLICT`; duplicate-approval returns `409
  PROPOSAL_ALREADY_APPROVED`; a forced mid-persistence failure rolls back with no orphan row and an
  unsettled, retryable idempotency claim; `check_proposal_approval()` correctly evaluated against
  real persisted PostgreSQL data. 20/20 `live_db` tests pass total (11 pre-existing + 9 new).

### Migration-test maintenance (not a regression)

- `test_migration_0001_to_0002_downgrade_then_upgrade_again` in `test_manual_overrides_postgres.py`
  previously targeted `command.upgrade(config, "head")`/`command.downgrade(config, "-1")`, silently
  assuming head was `0002`. Adding migration `0003` broke that assumption (downgrading `-1` from a
  `0003` head lands on `0002`, which still has `manual_overrides`, failing the test's own
  assertion). Fixed by targeting explicit revision ids (`"0002"` then `"0001"` then `"0002"`)
  instead of relative/head targets, insulating the test from however many later migrations exist.
  This is ordinary test maintenance caused by normal migration-chain growth -- **not** a
  manual-overrides product regression; no manual-overrides production behavior changed.

### Benchmark status (recorded truthfully, not glossed over)

- The optimizer/constraint benchmark suite was **not run** this stage. Approval-workflow introduced
  no changes to `optimizer.py`, `constraints.py`, `travel.py`, or any `sample_data`/`sample-data`
  file, so no benchmark claim is made either way -- this is explicitly not described as a passing or
  failing benchmark result.

### Measured evidence

- Original spec commit `7f7545f`; approved-decisions spec revision commit `60f5ae2`; backend
  implementation commit `74b0515`; frontend implementation commit `f5b946c` (PostgreSQL/`live_db`
  verification tests were included in the backend implementation commit this stage, not split out
  separately).
- Backend: 13 pure `approve_proposal`/`check_proposal_approval`/`require_exact_proposal_approval`
  tests pass; 19 HTTP integration tests pass; full default suite 487 passed, 29 deselected
  (`benchmark`/`live_provider`/`live_db`, up from 20 deselected -- 9 new opt-in `live_db` tests
  added); `ruff format --check`/`ruff check`/`mypy`: all clean.
- PostgreSQL (`live_db`, opt-in): 20/20 passed total (11 pre-existing + 9 new) against a real
  temporary local PostgreSQL 17 instance.
- Frontend: 47/47 tests passed (Vitest/React Testing Library); ESLint clean; `tsc --noEmit` clean;
  `next build` clean.
- Benchmark: not run this stage (see "Benchmark status" above) -- no changes to benchmarked code
  paths, no claim made.
- No bug was found in any other, previously-closed stage.

## Exports

- The `exports` stage closes on a typed, deterministic capability that lets a human export the
  exact schedule/exception data of an exact, already-approved proposal as one downloadable
  artifact. It does **not** claim execution, dispatch, write-back, synchronization, or that
  external routing conditions remain current -- none were added, and none are claimed.

### The export boundary

- **Exact persisted proposal + exact persisted approval + exact proposal/input fingerprints ->
  deterministic export artifact.** An export proves only that this exact, human-approved proposal
  was exported. It must never be read as "routing verified current," "ready for dispatch,"
  "executed," or "synchronized." A human-downloaded, human-reviewed file is not autonomous
  consequential execution/write-back in CLAUDE.md's sense, so the still-open routing-snapshot/
  external-data-freshness requirement does not block this capability -- but it is also not closed
  by it. Every export's manifest carries `routing_snapshot_bound: false` and
  `operational_readiness: false` plus a factual caveat precisely so this distinction cannot be
  lost once the file leaves the app's context.

### Format

- One deterministic ZIP bundle: `schedule.csv`, `exceptions.csv`, `manifest.json`, always in that
  exact member order. No independent per-file operational downloads, no XLSX, no PDF, no general
  JSON-schedule export -- `manifest.json` is bundle metadata (~15 scalar fields), not a
  serialization of the domain objects.

### schedule.csv schema

- One row per scheduled `Assignment`: `trip_id`, `driver_id`, `vehicle_id`,
  `scheduled_pickup_time`, `scheduled_dropoff_time`, `appointment_time`,
  `appointment_lateness_seconds`, `pickup_location_label`, `pickup_latitude`, `pickup_longitude`,
  `dropoff_location_label`, `dropoff_latitude`, `dropoff_longitude`. Location/appointment-time
  data is joined from the reconstructed `SchedulingRequest` (`scheduling_request_from_json`
  against the proposal's own `input_fingerprint`) since `Assignment` itself carries only
  `trip_id`/`driver_id`/`vehicle_id`/`scheduled_pickup_time`/`scheduled_dropoff_time`.
  Proposal-level facts (`proposal_id`, `proposal_kind`, `approval_id`) are not repeated per row --
  they live once in `manifest.json`.

### exceptions.csv schema

- One row per `UnscheduledTripReason` (per reason, not per trip -- a trip with multiple violated
  constraints emits multiple rows): `trip_id`, `reason_code`, `fact_code`, `fact_details_json`,
  `explanation_text`. `fact_code` is `source_violation.constraint_type.value` when present;
  `fact_details_json` is a deterministic, compact JSON object capturing
  `candidate_driver_id`/`candidate_vehicle_id` when at least one is present, else empty;
  `explanation_text` is `source_violation.message`, the same deterministic backend-generated
  string `constraints.py` already produces during scheduling -- never a copy of `apps/web`'s
  frontend-only `UNSCHEDULED_REASON_LABELS` table. No new explanation text or inference is
  generated during export.

### Manifest

- `manifest.json` fields: `export_schema_version`, `export_id`, `proposal_id`,
  `proposal_version`, `proposal_kind`, `proposal_fingerprint`, `input_fingerprint`,
  `approval_id`, `approved_at`, `exported_at`, `schedule_row_count`, `exception_row_count`,
  `routing_snapshot_bound` (always `false`), `operational_readiness` (always `false`),
  `routing_caveat`. No API secrets, no unrelated database IDs, no raw provider/Google response
  data, no fabricated actor identity. `exported_at` is the one `generated_at` value threaded
  through the entire build -- reused verbatim on a regenerated idempotent replay, never
  recomputed.

### Approval gate

- `POST /v1/schedules/{proposal_id}/exports` requires the request body to state
  `expected_proposal_fingerprint` and `expected_input_fingerprint`, verified against the
  canonical persisted proposal before anything is built (`409
  PROPOSAL_FINGERPRINT_MISMATCH`/`INPUT_FINGERPRINT_MISMATCH` on mismatch, reusing `/approve`'s
  exact error codes verbatim). Only after that passes does the router load the exact persisted
  approval (`409 PROPOSAL_NOT_APPROVED` if none exists) and call
  `require_exact_proposal_approval()` as a final defensive integrity self-check (`500
  EXPORT_INVALID_APPROVAL_STATE` if it somehow fails, structurally unreachable since
  proposals/approvals are immutable). An unapproved proposal cannot export. Frontend
  approval-state gating is UX convenience only -- the backend gate is authoritative regardless of
  frontend staleness.

### Simulation export semantics

- An approved simulation may be exported exactly like an approved generated proposal -- the gate
  is identical (`require_exact_proposal_approval()`, regardless of `kind`). `manifest.json` always
  carries `proposal_kind` verbatim; export never changes or reinterprets `kind`. The frontend's
  existing "Simulation -- not executed" badge stays visible unmodified when a simulated proposal
  is exported; the Export panel deliberately does not re-render the proposal's kind a second time.

### Persistence

- One new `exports` table: `export_id` (PK), `proposal_id` (FK -> `proposals`), `approval_id`
  (FK -> `approvals`), `export_type`, `export_schema_version`, `generated_at`, `correlation_id`,
  `content_sha256`, `outcome`. No `UNIQUE(proposal_id)` -- an operator may export the same
  approved proposal more than once. No file bytes are persisted anywhere, no object storage; the
  artifact is regenerated deterministically on demand from the persisted proposal/approval plus
  this row's own `generated_at`.

### Idempotency

- `Idempotency-Key` is **required** (`422 IDEMPOTENCY_KEY_REQUIRED` if missing) -- export now
  creates a durable `exports` row and a success audit event, the same class of operation as
  `/approve`/manual-overrides. Same key + identical command **regenerates** byte-identical bytes
  from the persisted `exports` row's own `export_id`/`generated_at` (the stored idempotency
  `response_body_json` is a minimal `{"export_id": ...}` pointer, never the raw ZIP bytes) rather
  than replaying stored binary content -- no duplicate `exports` row, no duplicate success audit
  event. Same key + a different command returns `409 IDEMPOTENCY_KEY_CONFLICT`. Uses the existing
  `claim_idempotency_key`/`settle_idempotency_key` mechanism unchanged.

### Deterministic ZIP bytes

- For the same proposal + approval + export schema version + `generated_at`,
  `schedule.csv`/`exceptions.csv`/`manifest.json`/the final ZIP are byte-identical. Every ZIP
  entry uses an explicit `ZipInfo` with `date_time` derived from the one `generated_at` value
  (never the wall-clock/filesystem-metadata default `zipfile` would otherwise use), a fixed
  `external_attr`, and `ZIP_STORED` (no compression, removing any cross-platform/cross-zlib-
  version compressed-byte risk for these small files). `generated_at` is always supplied by the
  caller into the pure builders -- fresh (`datetime.now(UTC)`) on first generation, the persisted
  `exports` row's own value on a regenerated replay -- never computed inside the builders
  themselves.

### Timezone-normalization bug (found and fixed this stage)

- A real determinism bug was found during this stage: a regenerated (idempotent-replay) export
  was not byte-identical across SQLite and PostgreSQL. SQLite drops `tzinfo` entirely on
  `DateTime(timezone=True)` read (this codebase's own already-documented limitation); PostgreSQL
  preserves an aware timestamp but may report it in the connection's session timezone rather than
  UTC -- the same absolute instant, different year/month/day/hour/minute/second components. A
  normalization that only tagged a naive value as UTC (correct for the SQLite case alone, via
  `.replace(tzinfo=UTC)`) left the Postgres case silently wrong, since that call only tags a
  value, it does not convert one. Fixed by converting the already-aware case to canonical UTC via
  `.astimezone(UTC)` instead, applied to every timestamp read back from persistence before it is
  threaded into a manifest or ZIP entry. **This was a genuine bug in this stage's own new
  determinism-dependent code, not a scheduling-core regression and not present in any
  previously-closed stage.**

### Content hash

- `content_sha256` is SHA-256 of the exact final ZIP bytes returned to the caller, persisted on
  the `exports` row. It proves content identity only ("was this the file we actually
  sent/regenerated") -- never a signature, authentication, or tamper-proof provenance claim.

### Formula-injection mitigation

- Implemented at the export/rendering boundary, deferred here from the `csv-import` stage's own
  Q6 decision: a CSV cell whose source field's canonical type is string/text and whose first
  character is one of `= + - @` is prefixed with a single leading apostrophe in the rendered bytes
  only -- canonical persisted data is never mutated. The check is applied by source field type,
  never by inspecting a rendered numeric string, so a negative latitude/longitude/lateness value
  is never mistaken for an injection prefix and stays numeric. Both CSV files are written UTF-8
  with a BOM (`utf-8-sig`) for Excel compatibility on the realistic Windows operator environment.

### Outbound write-back port (contract only, not connected)

- `ApprovedScheduleWritebackCommand`/`WritebackResult`/`ApprovedScheduleWritebackPort`
  (`dispatch_api/connectors/outbound.py`) satisfy BUILD_PLAN's "define, but do not yet connect, a
  guarded outbound connector port" requirement as a contract-only `Protocol`: zero
  implementations, zero production callers, calls nothing itself (no optimizer, no approval
  service, no Google Routes). The command type structurally requires an already-gated approved
  artifact (`proposal_id`, `approval_id`, `export_id`, `content_sha256`, the already-built typed
  export rows) -- it cannot be constructed from a raw `SchedulingResult` alone. Proven
  disconnected by a static AST tripwire (`test_outbound_port_no_connection.py`), not just
  asserted in prose. No external system mutation exists or is implied by this stage.

### Frontend

- "Export" is shown only when the current workspace session knows the inspected proposal is
  approved (mirrors the existing `ApprovedBadge` gating expression exactly) -- an unapproved
  proposal shows no Export action at all, not a disabled one. Backend remains authoritative
  regardless of frontend staleness. On click: sends the exact
  `expected_proposal_fingerprint`/`expected_input_fingerprint`, generates a stable-per-submission
  `Idempotency-Key` (reused on a retry of the same submission), downloads the returned ZIP through
  the existing typed API-error boundary, and shows a routing-readiness caveat next to the action.
  Never uses "Execute"/"Dispatch"/"Send"/"Publish Live" language. No ZIP contents are ever written
  to `localStorage`/`sessionStorage`. `lib/api/client.ts` gained a shared `apiFetch()` primitive so
  this binary-response request and the existing JSON `apiRequest()` both funnel through the one
  `fetch()` call site the static "single HTTP boundary" tripwire enforces.

### Migration-test maintenance (not a regression)

- Adding migration `0004` exposed the same class of pre-existing `head`/`-1`-relative-targeting
  assumption in `test_approval_postgres.py`'s own migration test that migration `0003` previously
  exposed in `test_manual_overrides_postgres.py`'s. Fixed the same established way: targeting
  explicit revision ids (`0003`/`0002`/`0003`) instead of `head`/`-1`, insulating the test from
  however many later migrations exist. This is ordinary test maintenance caused by normal
  migration-chain growth -- **not** an exports-stage or approval-stage product regression.

### Benchmark status (recorded truthfully, not glossed over)

- The optimizer/constraint benchmark suite was **not run** this stage. Exports introduced no
  changes to `optimizer.py`, `constraints.py`, `travel.py`, `independent_validator.py`, or
  `explanations.py` (confirmed by `git status` against the pre-stage commit), so no benchmark
  claim is made either way.

### PostgreSQL verification

- Run against a real, temporary local PostgreSQL 17 instance (spun up for verification, then torn
  down). Proved: the `0003` -> `0004` -> `0003` -> `0004` migration cycle; both `exports` foreign
  keys (`proposal_id`, `approval_id`) are actually enforced (a dangling reference raises
  `IntegrityError`, proven by direct tests); atomic persistence of the `exports` row + audit event
  + settled idempotency; an exact `content_sha256` match against the actually-downloaded bytes;
  same-key/same-command replay creates no duplicate row; same-key/different-command returns `409
  IDEMPOTENCY_KEY_CONFLICT`; a forced mid-persistence failure rolls back with no orphan row and an
  unsettled, retryable idempotency claim; the approved-only gate (`409 PROPOSAL_NOT_APPROVED`) is
  proven against real persisted PostgreSQL data. 28/28 opt-in `live_db` tests pass total (20
  pre-existing + 8 new).

### Measured evidence

- Original spec commit `d2d14ce`; approved-decisions spec revision commit `a6b3c6b`; backend
  implementation commit `5783cc7`; frontend implementation commit `e246b53` (PostgreSQL/`live_db`
  verification tests were included in the backend implementation commit this stage, not split out
  separately).
- Backend: 40 new export-related tests pass (22 pure builder/serialization, 16 HTTP integration,
  2 outbound-port-no-connection); full default suite 527 passed, 37 deselected
  (`benchmark`/`live_provider`/`live_db`, up from 29 deselected -- 8 new opt-in `live_db` tests
  added); `ruff format --check`/`ruff check`/`mypy`: all clean across 120 source files.
- PostgreSQL (`live_db`, opt-in): 28/28 passed total (20 pre-existing + 8 new) against a real
  temporary local PostgreSQL 17 instance.
- Frontend: 52/52 tests passed (up from 47/47); ESLint clean; `tsc --noEmit` clean; `next build`
  clean.
- Benchmark: not run this stage (see "Benchmark status" above) -- no changes to benchmarked code
  paths, no claim made.
- No bug was found in any other, previously-closed stage. One real determinism bug was found and
  fixed in this stage's own new code (timezone normalization, see above).

## Proposal history

- The `proposal-history` stage closes on historical reproducibility, not on new product scope:
  every persisted proposal now owns the exact routing facts it was built from, can be replayed
  and independently re-validated from them without any vendor call, and can be reopened through
  a read-only retrieval surface. Access control, the frontend reopen UI, approval-binding changes
  and solver work were deliberately excluded.

### Why the stage exists

- On 2026-09-07 the `pilot` dataset's live proposal fingerprint (`507eaf90…`) differed from the
  2026-09-04 baseline (`65051327…`) with byte-identical product code, dataset, provider
  implementation and scheduling semantics; a control run of the old tree reproduced the new
  fingerprint, attributing the change to Google's estimates (`docs/PILOT_READINESS.md`). Nothing
  persisted held a single `duration_seconds` value, so the 2026-09-04 proposal could neither be
  reconstructed nor re-validated against its own routing inputs.

### Routing snapshot

- One immutable `routing_snapshots` row per proposal (migration `0005`, `UNIQUE(proposal_id)`):
  canonical leg coordinates, availability, duration, distance, unavailable reason, provider
  identity, `resolved_at`, schema version, `routing_snapshot_fingerprint`. Recorded by
  `RecordingTravelTimeProvider` around the injected provider at the HTTP boundary -- exactly what
  the optimizer, independent validator and explanation re-solves consumed; prefetch warming is
  not a consumption. Written atomically with the proposal on every creation path; fail-closed on
  an undescribed provider or conflicting observations. Never keys, headers, raw payloads, labels.
- Provider identity via the additive `DescribedTravelTimeProvider.describe()` capability; the
  core `TravelTimeProvider`/`TravelEstimate` contract is unchanged.

### Historical replay

- `replay_proposal(ReplayRecord) -> ReplayOutcome` (service) + `scripts/replay_proposal.py`
  (CLI, exit 0/1/2). Stored request + stored snapshot -> `SnapshotTravelTimeProvider` -> the
  unmodified pipeline -> independent re-validation of the stored schedule -> fingerprint and
  metrics comparison. `REPRODUCED` only when the fingerprint matches, the stored schedule
  validates and no leg was missing. Legacy rows: `ROUTING_SNAPSHOT_UNAVAILABLE`; malformed or
  mis-hashed rows: `ROUTING_SNAPSHOT_CORRUPT`. Persists nothing; no HTTP endpoint.

### Fingerprints

- `input_fingerprint` and `proposal_fingerprint`: unchanged. `routing_snapshot_fingerprint`:
  new, separately versioned, persisted on the snapshot row, exposed only on the new GET DTOs.
  Same input + different snapshot = provider drift; same input + same snapshot + different
  proposal = implementation change. Approval binding unchanged (D9).

### Retrieval

- `GET /v1/schedules/{proposal_id}` and `GET /v1/schedules?operating_day=&limit=` -- persisted
  facts only, no optimization, no provider dependency, no writes, pinned by a static tripwire.

### Measured evidence

- Spec commits: proposed `66f5aa4`, approved `5eacec0`. Implementation commits: `086a585`
  (provider identity), `35370ee` (snapshot module), `ee80428` (replay service), `00d687d`
  (persistence + migration `0005`), `f7d5527` (router wiring + transaction tests), `2ef64d7`
  (GET endpoints), `d772e3f` (replay loader, CLI, drift regression).
- Backend default suite before the stage: 1121 passed, 1 skipped, 124 deselected. After:
  1209 passed, 1 skipped, 124 deselected (`benchmark`/`live_provider`/`live_db`/`public_benchmark`; unchanged) in 95s; the corpus/stress smoke subset (`tests/corpus`, `tests/test_sample_data_stress.py`) 535 passed, 1 skipped. `ruff format --check`, `ruff check`, `mypy --strict`: clean. Alembic
  `upgrade head -> downgrade -1 -> upgrade head` cycle: clean (`0004 <-> 0005`).
- New tests: 26 pure routing-snapshot, 9 replay-service, 16 snapshot-persistence/transaction,
  16 GET-by-id, 7 list, 4 drift-regression/replay-loader/CLI, 6 provider-identity, plus the
  extended migration/OpenAPI/tripwire tests.
- Frontend regression only (no frontend change): 52/52 Vitest tests pass.
- Live Google Routes: not run and not required by this stage; every test uses deterministic
  providers. The 2026-09-04 and 2026-09-07 baseline records are unchanged.

### Frontend reopen (follow-up stage, 2026-09-07)

- Built as recorded in `docs/specs/proposal-history.md` section 12 (decision
  `proposal-history-frontend-reopen`). Files: `apps/web/src/lib/api/proposals.ts`,
  `src/lib/state/useProposalUrl.ts`, `src/components/workspace/ProposalHistory.tsx`,
  `src/components/workspace/StoredProposalFacts.tsx`; edits to `src/types/workspace.ts`,
  `src/lib/state/WorkspaceContext.tsx`, `src/lib/state/useWorkspace.ts`,
  `src/components/workspace/Workspace.tsx`, `src/components/ui/Table.tsx` (row attributes
  forwarded), regenerated `src/lib/api/types.ts`.
- Measured evidence: frontend 76/76 Vitest tests pass (up from 52/52; 24 new across
  `WorkspaceHistory`, `ProposalHistory`, `lib/proposals`, and a static no-browser-storage
  check); `tsc --noEmit` and ESLint clean. Backend unchanged: `ruff format --check`,
  `ruff check`, `mypy --strict` clean; `tests/api` 162 passed; routing-snapshot, replay,
  travel and canonical-fingerprint suites green. Manual browser verification against real HTTP
  servers with the synthetic provider is recorded in the spec's section 12; no Google call.

## Access control

- The `access-control` stage closes on organization-scoped isolation, authenticated caller
  identity, actor attribution, and organization-scoped idempotency -- nothing more. SSO, OAuth,
  SCIM, RBAC, roles, permission matrices, admin dashboards, passwords, invitations, billing,
  user-management UI, MFA, rate limits and credential-rotation UI were explicitly excluded.

### Model

- `organizations(organization_id, name UNIQUE, created_at)`; `api_credentials(credential_id,
  organization_id, token_hash UNIQUE, actor_id, created_at, disabled_at)`. Ownership per
  `access-control-organization-ownership`; credentials per `access-control-bearer-credentials`;
  enforcement per `access-control-repository-enforcement`; attribution per
  `access-control-actor-attribution`; UI per `access-control-frontend-proxy`.

### Legacy history

- Migration `0006` moved every pre-existing row under `legacy-development` and created no
  credential; the history becomes readable only after an operator deliberately runs
  `scripts/bootstrap_api_credential.py --organization-name legacy-development`. Verified on the
  manual database that held the two proposals from the proposal-history stage's manual run.

### Remaining security gaps (specific)

- One credential per UI deployment: the operator UI is one actor; individual operators are not
  distinguished. Per-user identity requires a real login decision.
- Credentials are created and revoked only by a database-adjacent CLI (`bootstrap` creates;
  revocation is setting `disabled_at` by hand); no rotation, expiry, or management surface.
- No rate limiting or brute-force throttling on the bearer lookup (tokens are 256-bit random,
  so online guessing is infeasible, but abuse is not throttled).
- Reads are not audited; audit rows record writes and definitive application failures only.
- No transport-layer requirement is enforced by the application (TLS is a deployment concern);
  the bearer token must only ever travel over TLS.
- `caller_type` is still always `"http_api"`; the UI proxy and a direct API client are not
  distinguished in audit rows beyond their credential's `actor_id`.
- The unauthenticated `/healthz` and `/openapi.json` remain reachable; the schema reveals route
  shapes (not data).
- Organization deletion, data export per organization, and retention policy do not exist.

### Measured evidence

- Spec commit `cf14bc3`; implementation commits `969b3f2` (core), `f078097` (tests),
  `55c25ca` (OpenAPI), `da64807` (web proxy).
- Backend default suite: 1256 passed, 1 skipped, 124 deselected (up from 1209); `ruff`, `mypy
  --strict` clean across 191 source files. Live PostgreSQL 17 (`live_db`, opt-in, temporary
  local instance): 29/29, including `0005 -> 0006` and a `head -> 0003 -> head` cycle.
- Frontend: 83/83 Vitest (up from 76), `tsc --noEmit`, ESLint clean.
- Manual two-credential flow over real HTTP servers with the synthetic provider: recorded in
  `docs/specs/access-control.md`'s implementation record (no secret material recorded).
