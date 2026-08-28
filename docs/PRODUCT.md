# Dispatch Systems — Product

## Product definition

Dispatch Systems is an agent-ready decision-support layer for transportation operators. The
initial MVP targets Canadian non-emergency medical, accessible, and contract transportation
operators. It works with an operator's existing dispatch system instead of attempting to replace
the system of record.

The product turns typed trips, drivers, vehicles, pairings, travel estimates, and operating rules
into a validated optimized schedule. It explains assignments and exceptions, lets a dispatcher
review proposed changes, and requires human approval before any consequential action.

## The problem

Operators need better planning and exception handling without a risky platform replacement.
Their source data may arrive through CSV/Excel first and vendor APIs later. Dispatch Systems must
normalize that data, run deterministic scheduling logic, and return inspectable recommendations
that fit the operator's existing workflow.

## Product surfaces

Dispatch Systems is one product with several callers around the same backend capabilities:

- **Human operator UI:** upload or sync data, generate or simulate a schedule, inspect reasons,
  compare proposed changes, and approve an action.
- **Existing-system connectors:** translate CSV/Excel or vendor data into canonical typed models,
  and later send only approved outputs back through a connector.
- **Typed application capabilities:** validate inputs, generate schedules, independently validate
  results, simulate changes, compare outcomes, explain exceptions, and manage approvals.
- **Future agent/tool interface:** expose approved capabilities through the versioned API and an
  MCP-compatible adapter after safety, audit, authentication, and authorization foundations exist.

The human UI and future tool interface are callers, not separate decision systems.

## What agent-ready means

Agent-ready means the product can later be operated safely by a human-facing UI or an authorized
software agent because capabilities have strict schemas, deterministic behavior, dry-run support,
clear errors, audit records, and approval gates.

It does **not** mean:

- putting an LLM inside the optimizer or validator;
- building an agent framework during the current optimizer phase;
- allowing a tool caller to write directly to the database or a vendor system;
- letting an agent approve its own consequential proposal; or
- maintaining different business logic for the UI, API, and MCP tools.

## Decision boundary

The deterministic core owns feasibility and optimization. It includes input validation, HC1-HC13,
the CP-SAT optimizer, the independent schedule validator, and structured explanation facts. An LLM
may translate unstructured input or explain those facts, but it cannot determine feasibility,
change objectives, or manufacture an operational recommendation outside the typed services.

## Human approval principle

The system may analyze, recommend, flag, rank, explain, simulate, and propose. Dispatching,
cancelling, reassigning, notifying, or writing back to a live existing system requires explicit
human approval for the exact proposal. Approval and execution outcomes are auditable. A changed or
stale proposal must be reviewed again.

## MVP workflow

```text
CSV / Excel / existing dispatch system
                 |
          connector adapter
                 |
        canonical typed inputs
                 v
      validate -> optimize -> independently validate -> explain
                 |
          proposed schedule
                 v
        dispatcher reviews in UI
                 |
      approve export or revise inputs
                 v
     file export (MVP) / later approved connector write-back
```

The first integration can be CSV import/export. Vendor APIs remain adapters added only when a
pilot customer and approved spec justify them.

## MVP success

With representative operator data, Dispatch Systems produces a deterministic schedule that
maximizes the approved objectives, has zero independently validated hard-constraint violations,
and gives a specific explanation for every assignment and unscheduled trip. A dispatcher can
review, adjust, approve, and export the result without hidden manual repair or autonomous action.

## Explicit MVP exclusions

- External agent or MCP access. The MVP establishes reusable capability boundaries; exposure comes
  after pilot validation and access-control work.
- Autonomous operational execution.
- LLM-based hard-constraint, feasibility, or optimization decisions.
- Replacing an operator's existing dispatch platform.
- Dynamic same-day re-optimization, ride pooling, or driver-vehicle pairing optimization unless a
  later approved plan changes scope.
- Authentication, billing, and multi-tenant administration before their checklist stages.
- Customer segments outside the initial Canadian transportation focus.
