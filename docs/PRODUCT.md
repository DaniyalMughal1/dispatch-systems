# Dispatch Systems — Product

> This document is derived entirely from `CLAUDE.md` as it exists today. It contains no
> product decisions beyond what `CLAUDE.md` already establishes. It will be expanded only
> as actual product decisions are made — not in anticipation of them.

## What Dispatch Systems Is

Dispatch Systems is an AI operating layer for transportation operators. It is designed
to integrate with an operator's existing dispatch operations rather than replace their
entire dispatch platform.

## Initial Target Customer

The initial MVP targets Canadian non-emergency medical, accessible, and contract
transportation operators.

## The Problem Being Solved

Transportation operators need a way to bring AI-assisted analysis and recommendation
into their operations without disrupting or replacing the dispatch platform they already
run. Dispatch Systems is positioned as an added operating layer on top of existing
operations: it analyzes operational data and produces recommendations, explanations, and
flagged issues for a human to review — it does not take over dispatch.

## V1 Product Philosophy

- Build only what is necessary to validate the MVP — no speculative features, no
  premature infrastructure, no functionality built for hypothetical future requirements.
- Prefer simple, explicit implementations over abstraction layers, design patterns, or
  frameworks that don't solve a real current problem.
- Do not optimize for theoretical future scale at the expense of current clarity.
- Correctness, traceability, and explainability matter more than cleverness — this
  system handles operational decisions.
- When choosing between a clever implementation and a simple one that's easy to inspect,
  test, and explain, choose the simple one.

## What Dispatch Systems Is Not

- Not a replacement for an operator's existing dispatch platform — it integrates with
  existing operations instead.
- Not an autonomous dispatcher — it does not perform autonomous actions that could
  affect real transportation operations.
- Not an LLM-driven scheduler — hard scheduling constraints are never determined by an
  LLM.

## The Human-Approval Principle

The system may analyze, recommend, flag, rank, explain, and propose actions. It must not
execute consequential operational actions without explicit approval. Operational
recommendations must be presented to a human before execution — the MVP is a
decision-support system, not an autonomous dispatcher.

## The Deterministic-Optimization / LLM Boundary

Scheduling and optimization logic must not depend on an LLM. Deterministic optimization
belongs in dedicated scheduling/optimization modules.

LLMs may:

- interpret unstructured information
- explain results
- summarize issues
- assist operators
- produce human-readable reasoning

LLMs must not be responsible for determining whether hard scheduling constraints are
satisfied.

## Explicit High-Level MVP Exclusions

- Speculative features, premature infrastructure, or functionality intended only for
  hypothetical future requirements.
- Autonomous execution of consequential operational actions.
- LLM-based determination of hard scheduling constraints.
- Customer segments outside Canadian non-emergency medical, accessible, and contract
  transportation operators, for V1.
- Replacing an operator's entire existing dispatch platform.
