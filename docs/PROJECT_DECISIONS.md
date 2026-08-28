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
