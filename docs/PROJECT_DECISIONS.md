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
