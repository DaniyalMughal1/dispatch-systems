# Dispatch Systems agent context

This file is a compact index for coding agents. It does not replace or restate the governing
documents. Read the source documents below before planning or changing files, and follow the
highest-precedence source when they conflict.

## Authority and required reading

1. `CLAUDE.md` — highest authority; engineering principles and non-negotiable rules.
2. `docs/PRODUCT.md` — MVP and customer scope.
3. `docs/ARCHITECTURE.md` — implemented architecture and recorded decisions.
4. The approved task spec under `docs/specs/` — exact task scope.
5. `docs/DEVELOPMENT_WORKFLOW.md` — required reviews, checks, approval gate, and stop conditions.
6. `docs/BUILD_PLAN.md` — stage ordering and explicit not-yet scope.
7. `docs/PROJECT_DECISIONS.md` — settled decisions that remain binding until a human changes them.

Do not infer authority from this index. When a cited document is relevant, read the document
itself. If sources conflict, stop and ask a human.

## Mandatory human stops

Do not implement or continue through a change to architecture, product scope, an approved spec,
a public API or domain contract, a dependency, safety/autonomy behavior, build-stage order,
HC1-HC13 semantics, solver objectives, feasibility semantics, or scheduler strategy. Present the
specific decision and wait for explicit approval. Every feature also retains the approval gate in
`docs/DEVELOPMENT_WORKFLOW.md`.

Never perform consequential transportation operations. Scheduling and hard constraints remain
deterministic, typed, explainable, and independent from LLM functionality.

## Current scope

Phase 3D is the active build-plan stage, but this CodeRouter integration does not authorize or
begin Phase 3D implementation. Do not implement `docs/specs/phase3d-slice1.md` unless a human
separately approves that feature through the documented workflow.

Relevant scheduling code is under `apps/api/src/dispatch_api/` (`models.py`, `validation.py`,
`travel.py`, and `constraints.py`) with tests under `apps/api/tests/`. Extend those foundations;
do not duplicate them.

## Required verification

Run from the repository root:

```bash
cd apps/api && uv run ruff format --check .
cd apps/api && uv run ruff check .
cd apps/api && uv run mypy
cd apps/api && uv run pytest
```

Keep commits focused. Do not commit secrets or generated CodeRouter state.
