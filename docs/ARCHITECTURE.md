# Dispatch Systems — Architecture

## Status

In design. No implementation exists in this repository yet.

## Current Architecture

`apps/api` is a Python backend, scaffolded but not yet implemented (no domain models,
endpoints, or scheduling logic exist). It uses `uv` for dependency/environment
management, `ruff` for formatting and linting, `mypy` (strict) for type checking,
`pytest` for testing, and Google OR-Tools as the deterministic optimization library.
No database, deployment provider, frontend stack, authentication approach, or
integration architecture have been chosen yet. Nothing below should be read as
implying a choice beyond what's listed here has been made.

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
| 2026-08-19 | `validate_scheduling_request(request) -> list[InputValidationError]` is pure and non-raising; dataclasses stay permissive at construction (only the datetime-awareness structural rule is enforced in `__post_init__`, never IV1-IV9's business rules) | Lets invalid-case test fixtures be constructed and passed into validation, matching CLAUDE.md §6's structured-reason requirement — a raised exception can't be inspected as data the way a returned violation list can. |
| 2026-08-19 | `VehicleType`/`DriverQualification` ship with minimal placeholder membership (`AMBULATORY`, `WHEELCHAIR`, `WHEELCHAIR_SERVICE`), documented in-code as temporary | The approved spec deferred real enum membership pending Phase 4's operator-approved fixtures ("do not invent values at implementation time") — placeholders unblock typing the rest of the domain model now without inventing a production taxonomy. |
| 2026-08-19 | Frozen dataclasses with `set`/`list`/`dict` fields (`Trip`, `Driver`, `SchedulingRequest`, `SchedulingException`, `SchedulingResult`) get an explicit `__hash__` via a shared `_fields_hash` helper (frozenset/tuple conversion at hash time), rather than changing the fields' declared types | Preserves the existing public API and validation behavior untouched while making these types safely usable as dict keys / set members — required once the future optimizer needs to key solver bookkeeping by `Trip`/`Driver` objects. |

## Rule

This document records architecture decisions that have actually been made. It must not
contain speculative, planned, or hypothetical future architecture. An entry is added to
the decision log only when a decision has actually been made — not when one is proposed
or under discussion.
