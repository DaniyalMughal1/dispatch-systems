# Dispatch Systems — Architecture

## Status

In design. No implementation exists in this repository yet.

## Current Architecture

Not yet defined. No frameworks, databases, optimization libraries, deployment providers,
API architecture, frontend stack, authentication approach, or integration architecture
have been chosen. Nothing below should be read as implying a choice has been made.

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

_(empty — no architecture decisions have been made yet)_

| Date | Decision | Rationale |
|------|----------|-----------|

## Rule

This document records architecture decisions that have actually been made. It must not
contain speculative, planned, or hypothetical future architecture. An entry is added to
the decision log only when a decision has actually been made — not when one is proposed
or under discussion.
