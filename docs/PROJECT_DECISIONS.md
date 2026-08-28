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
