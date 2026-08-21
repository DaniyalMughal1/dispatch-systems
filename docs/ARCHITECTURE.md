# Dispatch Systems — Architecture

## Status

Backend foundation, typed domain models, input validation, and the hard-constraint
layer (HC1-HC13, real logic) exist. No optimizer, API, database, or frontend exist
yet.

## Current Architecture

`apps/api` is a Python backend using `uv` for dependency/environment management,
`ruff` for formatting and linting, `mypy` (strict) for type checking, `pytest` for
testing, and Google OR-Tools as the deterministic optimization library.

The domain model (`dispatch_api/models.py`) and input validation (`dispatch_api/validation.py`,
IV1-IV9) are implemented. The hard-constraint layer is fully implemented
(`dispatch_api/travel.py`'s `TravelTimeProvider`, `dispatch_api/constraints.py`'s
13 `check_hc<N>_...`/`check_trip_max_ride_time_feasibility` functions with real logic,
each backed by passing valid- and invalid-case tests), plus a single-pairing sequence
evaluator (`evaluate_pairing_sequence`) that composes HC1-HC12 for one driver-vehicle
pairing's already-decided candidate sequence. No CP-SAT model, solver variables,
objective functions, or `dispatch_api.optimizer` package exist yet — nothing decides
which Trips get assigned to which pairing, and nothing assembles a `SchedulingResult`
across multiple pairings.

No database, API architecture, deployment provider, frontend stack,
authentication approach, or integration architecture have been chosen yet.
Nothing below should be read as implying a choice beyond what's listed here
has been made.

## Non-Negotiable Architectural Boundaries

These are established in `CLAUDE.md` and constrain any future architecture decision:

- Scheduling and optimization logic must not depend on an LLM. Deterministic
  optimization lives in dedicated scheduling/optimization modules, separate from LLM
  functionality.
- LLMs must never be responsible for determining whether hard scheduling constraints are
  satisfied.
- Every hard constraint must produce a structured, human-readable reason for validity or
  invalidity. Hard operational rules must never be hidden inside opaque prompts.
- The system must not autonomously execute consequential operational actions.
  Operational recommendations require explicit human approval before execution.
- Domain entities and API contracts must use explicit typed models — not unstructured
  dictionaries or arbitrary JSON.
- No abstraction layers, design patterns, services, interfaces, or frameworks unless
  they solve a real current problem.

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

## Rule

This document records architecture decisions that have actually been made. It must not
contain speculative, planned, or hypothetical future architecture. An entry is added to
the decision log only when a decision has actually been made — not when one is proposed
or under discussion.
