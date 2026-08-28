# Phase 3D Slice 1 — Deterministic Solver Skeleton

## Status

**Completed on 2026-08-25.** The approved slice is implemented in
`apps/api/src/dispatch_api/optimizer.py` with tests in
`apps/api/tests/test_optimizer.py`. The solver uses continuous integer time, fixed pairings,
single-worker/fixed-seed deterministic CP-SAT, SO1 maximum scheduled trips, and post-solve
`evaluate_pairing_sequence` verification.

Phase 3D Slice 2 subsequently added SO2 appointment-lateness minimization after fixing the SO1
optimum. That later objective does not change this historical Slice 1 scope. This completed spec
does not authorize more optimizer objectives, application services, connectors, API/MCP tools, or
other later build-plan work.

## Goal

Build the first deterministic CP-SAT scheduling solver for Dispatch Systems using the existing domain models and hard-constraint layer.

This slice should establish the solver structure and prove that a small valid scheduling problem can be solved correctly.

## Existing foundation

Already implemented and must be reused:

- typed scheduling domain models

- request validation

- TravelTimeProvider abstraction

- HC1-HC13 deterministic constraint functions

- evaluate_pairing_sequence()

- OR-Tools installed and verified

- existing test suite

Do not duplicate or redefine existing constraint logic.

## Scope

Implement the first solver layer that:

- accepts a validated SchedulingRequest

- treats DriverVehiclePairing as fixed input

- considers Trips for assignment to existing pairings

- produces deterministic assignments for a small single-day problem

- never assigns a Trip more than once

- never creates an assignment that violates the approved hard-constraint semantics

- leaves infeasible Trips unscheduled rather than fabricating assignments

- uses OR-Tools CP-SAT

- remains completely independent from any LLM

## Objective for this slice

Implement only the first optimization priority:

1. Maximize the number of Trips scheduled.

Do not implement appointment-lateness or deadhead optimization yet unless engineering review proves they are required for the solver skeleton to function correctly.

Those belong in later Phase 3D slices.

## Output

Use the existing typed result/domain structures wherever they are already suitable.

Do not redesign public domain models without human approval.

If additional internal solver-only structures are required, keep them minimal and private.

## Required tests

At minimum:

- one Trip, one feasible pairing → scheduled

- one Trip, no feasible pairing → unscheduled

- multiple Trips where all are feasible → all scheduled

- more Trips than jointly feasible → maximum feasible count selected

- no Trip assigned twice

- no driver double-booking

- no vehicle double-booking

- wheelchair/capacity/qualification incompatibility prevents assignment

- time-window infeasibility prevents assignment

- deterministic result for identical input

Run the full existing test suite as well.

## Out of scope

- SO2 appointment-lateness optimization

- SO3 deadhead optimization

- dynamic/same-day re-optimization

- ride pooling

- driver-vehicle pairing optimization

- API endpoints

- persistence/database

- frontend

- auth/billing

- explanation UI

- LLM logic

- external routing-provider integration changes

## Human-stop conditions

Stop before implementation if the plan requires:

- changing HC1-HC13 semantics

- changing evaluate_pairing_sequence semantics

- changing the approved objective hierarchy

- changing public scheduling domain models

- adding a new dependency

- changing driver-vehicle pairing assumptions

- changing product or architecture scope
