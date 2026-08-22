# Dispatch Systems — Canonical Build Plan

## Authority and precedence

This document is directional roadmap context. It guides sequencing and prevents premature work,
but it cannot override `CLAUDE.md`, `docs/PRODUCT.md`, `docs/ARCHITECTURE.md`, an approved per-run
spec, or `docs/DEVELOPMENT_WORKFLOW.md`. If those sources conflict, stop for a human decision.

The supervisor reads the machine record below. Keep stage IDs stable. A human must approve and
record any change to the active stage or any deliberate work on a later stage.

```json supervisor-build-plan
{
  "version": 1,
  "current_stage": "phase-3d",
  "stages": [
    {"id": "phase-0", "title": "Repository foundation", "status": "complete", "summary": "Repository, backend tooling, project rules, product context, architecture record, and development workflow."},
    {"id": "phase-1", "title": "Supervisor workflow", "status": "complete", "summary": "Bounded orchestration, risk routing, human approval, validation, review, commit, state, and context/decision caches."},
    {"id": "phase-2", "title": "Continuous epic execution", "status": "complete", "summary": "Strict roadmaps, dependency order, crash-safe resume, automatic low/medium approval, limits, and clean-commit advancement."},
    {"id": "phase-3a", "title": "Typed scheduling domain", "status": "complete", "summary": "Typed trips, drivers, vehicles, pairings, assignments, requests, results, violations, and related domain contracts."},
    {"id": "phase-3b", "title": "Input validation", "status": "complete", "summary": "IV1-IV9 deterministic request validation with structured errors and tests."},
    {"id": "phase-3c", "title": "Hard-constraint foundation", "status": "complete", "summary": "Travel abstraction, HC1-HC13 real logic, sequence evaluation, explainable violations, and valid/invalid tests."},
    {"id": "phase-3d", "title": "Phase 3D deterministic scheduler", "status": "active", "summary": "Build the deterministic CP-SAT scheduler in approved slices, beginning with maximum scheduled trips and zero hard-constraint violations."},
    {"id": "optimization-quality", "title": "Optimization quality", "status": "planned", "summary": "Add approved objective priorities one at a time after the deterministic solver is correct."},
    {"id": "explanations", "title": "Assignment and exception explanations", "status": "planned", "summary": "Explain every assignment, unscheduled trip, and constraint exception from deterministic facts."},
    {"id": "sample-datasets", "title": "Representative sample datasets", "status": "planned", "summary": "Create clearly labelled, operator-representative datasets and expected outcomes."},
    {"id": "independent-validator", "title": "Independent schedule validator", "status": "planned", "summary": "Validate solver output independently against all hard constraints and typed invariants."},
    {"id": "travel-provider", "title": "Production travel provider", "status": "planned", "summary": "Implement the approved real travel-time provider behind the existing abstraction."},
    {"id": "api", "title": "Scheduling API", "status": "planned", "summary": "Expose the validated scheduling workflow through typed API contracts."},
    {"id": "database", "title": "Persistence", "status": "planned", "summary": "Persist approved scheduling inputs, outputs, and audit records."},
    {"id": "csv-import", "title": "CSV import", "status": "planned", "summary": "Import trips, drivers, and vehicles with explicit validation feedback."},
    {"id": "frontend", "title": "Operator frontend", "status": "planned", "summary": "Let an operator upload data, generate a schedule, and inspect results."},
    {"id": "manual-overrides", "title": "Manual overrides", "status": "planned", "summary": "Allow typed, traceable operator edits without silently bypassing constraints."},
    {"id": "approval-workflow", "title": "Operational approval", "status": "planned", "summary": "Require explicit human approval before consequential operational actions."},
    {"id": "exports", "title": "Schedule exports", "status": "planned", "summary": "Export approved schedules and exception reports in an operator-usable format."},
    {"id": "pilot", "title": "Pilot readiness", "status": "planned", "summary": "Verify the complete MVP with a real pilot workflow and documented acceptance criteria."}
  ]
}
```

## Current status

The repository foundation is complete. Existing systems include the development supervisor and
continuous epic runner, bounded context and decision caches, typed domain models, IV1-IV9 input
validation, HC1-HC13 deterministic constraints, `TravelTimeProvider`,
`evaluate_pairing_sequence`, automated checks, and human approval gates. Do not recreate them.

No optimizer, scheduling API, database, CSV import, frontend, or production travel integration
exists yet.

## MVP goal

Trips + drivers + vehicles → generate a valid optimized schedule → explain every assignment and
exception. Optimization stays deterministic. LLMs may explain results but never decide hard
constraint satisfaction or make operational changes.

## Guiding principles

- Extend existing systems; do not duplicate models, validation, constraints, or workflow logic.
- Build in stage order and only from an approved spec with explicit allowed paths.
- Keep optimization deterministic, typed, explainable, and independent from LLM functionality.
- Prefer the smallest complete slice; test it; review it; commit it separately.
- Stop for architecture, product, public-contract, dependency, safety, or stage-order decisions.

## Current build order

The active stage is **Phase 3D deterministic scheduler**. Start with the approved Phase 3D Slice 1
spec: maximize scheduled trips, preserve all hard constraints, return deterministic results, and
leave infeasible trips unscheduled. Later Phase 3D objectives are separate approved slices.

After Phase 3D, proceed in the machine-record order: optimization quality, explanations, sample
datasets, independent validator, production travel provider, API, database, CSV import, frontend,
manual overrides, operational approval, exports, then pilot readiness.

## Not yet

- Any planned stage after Phase 3D, unless a human explicitly approves a plan change.
- Authentication, billing, multi-tenant administration, or speculative platform infrastructure.
- Dynamic same-day re-optimization, ride pooling, or driver-vehicle pairing optimization.
- Autonomous dispatch, cancellation, reassignment, notification, or other operational execution.
- Unapproved changes to HC1-HC13, objective priority, public domain models, or architecture.

## Development loop

For each slice: write/approve the spec → confirm it belongs to the active stage → run engineering
and MVP-scope review → obtain the required approval → implement only approved paths → run focused
and full checks → review/fix → verify → make one focused commit. Continuous epics may auto-approve
only low/medium tasks with no hard stop; protected decisions still pause.

## MVP success metric

Given representative trips, drivers, and vehicles, the system produces a deterministic schedule
that maximizes the approved objective, has zero independently validated hard-constraint
violations, and gives an operator a specific explanation for every assignment and unscheduled
trip. The MVP is successful when an operator can complete that workflow on pilot data without
hidden manual repair or autonomous operational action.
