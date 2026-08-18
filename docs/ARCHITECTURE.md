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

## Rule

This document records architecture decisions that have actually been made. It must not
contain speculative, planned, or hypothetical future architecture. An entry is added to
the decision log only when a decision has actually been made — not when one is proposed
or under discussion.
