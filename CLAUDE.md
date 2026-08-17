```
## Repository Context

Read these documents in order before making architectural or implementation decisions:

1. `CLAUDE.md` — Engineering principles and non-negotiable project rules.
2. `docs/PRODUCT.md` — Product vision, MVP scope, and customer definition.
3. `docs/ARCHITECTURE.md` — Current technical architecture and architectural decisions.
4. `docs/DEVELOPMENT_WORKFLOW.md` — Standard engineering workflow for implementing features.

If there is a conflict between documents, precedence is:

CLAUDE.md
→ PRODUCT.md
→ ARCHITECTURE.md
→ DEVELOPMENT_WORKFLOW.md
# Dispatch Systems — Claude Code Instructions

This file is the source of truth for how this repository should be built.

Claude Code must read and follow this file before making architectural decisions, implementing features, or modifying significant parts of the codebase.

## Product

Dispatch Systems is an AI operating layer for transportation operators.

The initial MVP is focused on Canadian non-emergency medical, accessible, and contract transportation operators.

The product should integrate with existing transportation operations rather than attempting to replace an operator's entire dispatch platform.

## Development Principles

### 1. MVP only

Build only what is necessary to validate the MVP.

Do not add speculative features, premature infrastructure, or functionality intended only for hypothetical future requirements.

### 2. No unnecessary abstractions

Prefer simple, explicit implementations.

Do not introduce abstraction layers, design patterns, services, interfaces, factories, or frameworks unless they solve a real current problem.

Do not optimize for theoretical future scale at the expense of current clarity.

### 3. No autonomous actions

The system must not autonomously perform operational actions that could affect real transportation operations.

AI may analyze, recommend, flag, rank, explain, and propose actions.

It must not execute consequential actions without explicit approval.

### 4. Human approval required

Operational recommendations must be presented to a human before execution.

The MVP is a decision-support system, not an autonomous dispatcher.

### 5. Keep optimization separate from LLM functionality

Scheduling and optimization logic must not depend on an LLM.

Deterministic optimization belongs in dedicated scheduling/optimization modules.

LLMs may:

- interpret unstructured information
- explain results
- summarize issues
- assist operators
- produce human-readable reasoning

LLMs must not be responsible for determining whether hard scheduling constraints are satisfied.

### 6. Every hard constraint must be explainable

The scheduling system must be able to identify why a trip, vehicle, driver, or assignment is valid or invalid.

Never hide hard operational rules inside opaque prompts.

Constraint failures should produce structured, human-readable reasons.

Examples include:

- wheelchair capacity exceeded
- driver qualification missing
- pickup window violated
- vehicle unavailable
- overlapping driver assignment
- excessive passenger ride time

### 7. No fake functionality

Never present mocked, hardcoded, placeholder, or simulated functionality as if it is production functionality.

Mock data is allowed for development and testing, but it must be clearly identified as mock/sample data.

If functionality has not been implemented, state that explicitly.

### 8. Test scheduling logic

Scheduling and constraint logic must have automated tests.

Every hard constraint should have:

- at least one valid test case
- at least one invalid test case

Regression tests should be added whenever a scheduling bug is discovered.

### 9. Use typed models everywhere

Use explicit typed models for domain entities and API contracts.

Avoid passing around unstructured dictionaries or arbitrary JSON when a domain model can be defined.

Important domain concepts should have dedicated types.

Examples:

- Trip
- Vehicle
- Driver
- Passenger
- Facility
- TimeWindow
- Assignment
- ConstraintViolation
- Schedule
- Recommendation

### 10. Keep commits small

Make focused commits.

A commit should represent one logical change.

Avoid combining:

- refactors
- new features
- formatting changes
- dependency changes
- unrelated bug fixes

into one commit.

## General Rule

When choosing between:

1. a clever implementation, and
2. a simple implementation that is easy to inspect, test, and explain

choose the simple implementation.

Dispatch Systems handles operational decisions. Correctness, traceability, and explainability are more important than cleverness.
```

  


  


  


