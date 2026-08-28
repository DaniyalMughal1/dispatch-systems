# Dispatch Systems — Claude Code Instructions

This file is the highest-authority source for how this repository is built. Read it before
making architectural decisions, implementing features, or changing significant code.

## Required reading and precedence

Read these documents in order:

1. `CLAUDE.md` — engineering principles and non-negotiable project rules.
2. `docs/PRODUCT.md` — product vision, MVP scope, and customer definition.
3. `docs/ARCHITECTURE.md` — implemented and approved target architecture.
4. The approved task spec under `docs/specs/` — exact feature scope.
5. `docs/DEVELOPMENT_WORKFLOW.md` — required workflow and approval gates.
6. `docs/BUILD_PLAN.md` — phase order and master checklist.
7. `docs/PROJECT_DECISIONS.md` — settled decisions that remain binding.

If sources conflict, stop and ask a human. Higher items in the list win.

## Product

Dispatch Systems is an agent-ready decision-support layer for transportation operators. The
initial MVP serves Canadian non-emergency medical, accessible, and contract transportation
operators. It integrates with existing dispatch operations rather than replacing the operator's
system of record.

Agent-ready means business capabilities are typed, inspectable, and callable through stable
backend boundaries. It does not mean an AI agent is built now, that an LLM controls scheduling,
or that consequential actions may run without human approval.

## Non-negotiable architecture

### 1. The deterministic core owns scheduling decisions

The optimizer, hard-constraint checks, independent validator, and deterministic explanation
facts form the decision core. They must not depend on an LLM, an agent framework, a UI, an MCP
server, or a vendor-specific connector.

LLMs may interpret unstructured information, summarize, explain deterministic facts, and help a
human operate the product. They must never decide whether a hard constraint is satisfied, alter
solver objectives, fabricate feasibility, or bypass validation.

### 2. Business capabilities become typed application services

When API and UI stages begin, expose real use cases through small typed services such as validate
input, generate schedule, validate schedule, simulate a proposed change, compare results, explain
an exception, and request approval. The human UI, internal API, and any later agent/tool adapter
must call the same services. Do not duplicate business logic in controllers, prompts, tool
handlers, or connectors.

Do not add speculative service abstractions during the current optimizer-first work. Introduce a
service only when a build-plan stage has a real caller and an approved spec.

### 3. Strict structured input and output

Use explicit typed models for domain entities, service commands, results, errors, approval
requests, and audit events. Reject malformed or ambiguous input at the boundary. Do not pass
unstructured dictionaries or arbitrary JSON between product layers when a domain type can be
defined.

Important concepts include `Trip`, `Vehicle`, `Driver`, `Passenger`, `Facility`, `TimeWindow`,
`Assignment`, `ConstraintViolation`, `Schedule`, `Recommendation`, `SimulationResult`,
`ApprovalRequest`, and `AuditEvent`.

### 4. Simulation is separate from execution

Operational changes must support a side-effect-free simulation or dry-run path before any write
to an operator's system. Simulation returns typed proposed changes, affected records, validation
results, warnings, and the assumptions used. A simulation must never silently mutate product or
external-system state.

### 5. Human approval gates consequential actions

The system may analyze, recommend, flag, rank, explain, simulate, and propose actions. It must not
autonomously dispatch, cancel, reassign, notify, export into a live system, or otherwise change
real transportation operations. A consequential action requires an explicit, recorded human
approval tied to the exact proposed change. Materially changed or stale proposals require new
approval.

### 6. Every meaningful operation is auditable

Preserve who or what requested an operation, request/source identifiers, input and data versions,
the capability invoked, validation and simulation results, deterministic output, approvals,
execution outcome, and timestamps. Audit records must distinguish a human, UI, connector, API
client, and future agent caller. Do not store hidden chain-of-thought; store structured facts and
operator-visible reasons.

### 7. Existing-system connectors stay outside the core

CSV, Excel, vendor APIs, and later write-back integrations are adapters. They translate external
schemas into canonical typed models and translate approved outputs back out. Never put
vendor-specific conditionals in the optimizer or validator. Keep connector ingestion,
normalization, idempotency, source mapping, and error handling separate from scheduling logic.

### 8. External agent access is a later adapter

Do not build an agent layer during the optimizer-first MVP. After typed services, simulation,
auditability, approval, authentication, and authorization exist, the approved capabilities may be
exposed through a versioned API and an MCP-compatible tool adapter. Tool schemas must remain thin
adapters over the same services used by the human product. No direct database, optimizer-internal,
or connector access is allowed.

### 9. Every hard constraint must be explainable

The scheduling system must identify why a trip, vehicle, driver, or assignment is valid or
invalid. Hard rules must return structured, human-readable reasons and must never be hidden in an
opaque prompt. Examples include wheelchair capacity exceeded, qualification missing, pickup
window violated, vehicle unavailable, overlapping assignment, and excessive ride time.

## Development principles

### 10. Preserve the optimizer-first MVP sequence

Finish and verify the deterministic scheduler, objective slices, explanations, representative
datasets, and independent validation before agent-specific delivery work. Agent-readiness is
folded into later API, service, simulation, audit, and approval phases, not run as a parallel
project.

### 11. MVP only

Build only what the active checklist stage and approved spec require. Do not add speculative
features, premature infrastructure, or hypothetical scale machinery.

### 12. No unnecessary abstractions

Prefer simple, explicit implementations. Do not introduce services, interfaces, factories,
frameworks, or general-purpose tool registries before they solve a current approved use case.

### 13. No fake functionality

Never present mocked, hardcoded, placeholder, or simulated functionality as production
functionality. Development/test data must be clearly labelled. State explicitly when a capability
is not implemented.

### 14. Test decision logic and boundaries

Every hard constraint needs valid and invalid cases. Scheduling bugs require regression tests.
Later application services, simulations, approval transitions, audit writes, connector mappings,
and tool adapters require contract, authorization, idempotency, and error-path tests appropriate
to their phase.

### 15. Keep commits small

Make focused, bisectable commits. Do not combine refactors, features, formatting, dependency
changes, and unrelated fixes.

## General rule

Choose the implementation that is easiest to inspect, test, explain, and audit. Correctness and
traceability matter more than cleverness because Dispatch Systems informs real operations.
