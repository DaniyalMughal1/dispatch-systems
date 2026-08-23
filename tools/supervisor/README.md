# Dispatch Development Supervisor

The supervisor automates the repository's existing development workflow without becoming part of
the Dispatch application. It uses OpenAI as the workflow and architecture brain, Claude as a
bounded planning/review tool, and Qwen or Claude for implementation according to semantic risk.

It does **not** dispatch vehicles, change schedules, run production jobs, push branches, merge, or
deploy. A free local inspection stage reads the bounded repository context first and extracts a
compact fact bundle: signatures, types, imports, callers, relevant tests, source hashes, and
approved decisions. Planning receives a smaller task packet containing only the active build
stage, relevant `BUILD_PLAN.md` and `PROJECT_DECISIONS.md` sections, the feature spec, relevant
file contracts, and a compact inspection summary. Claude planning and review have no repository
tools, so they cannot reread the tree or repeatedly derive the same facts. Implementation models
also receive no tools and return a unified patch; local code validates its paths and semantics
before applying it.

Inspection facts are capped at 4,000 approximate tokens, planner output at 2,000 tokens, and plan
approval output at 1,000 tokens. An oversized model response gets one explicit compression retry;
a second oversized response stops the run on budget rather than continuing to spend.

## Control flow

```text
Local factual inspection and cache
    │
    ▼
OpenAI intake
    │
    ▼
Claude Opus plan
    │
    ▼
OpenAI plan approval and risk classification
    │
    ▼
Approval policy (`run`: human; `start`: automatic only for low/medium without hard stops)
    │
    ▼
Qwen / Sonnet / Opus implementation patch
    │
    ▼
Allowed-path and semantic pre-apply checks
    │
    ▼
Apply patch → deterministic gates
    │
    ▼
Confidence policy → conditional Claude review
    │
    ▼
OpenAI final verification → focused local commit
```

Critical work always follows this sequence:

```text
Opus analysis → human approval → implementation → mandatory Opus review
```

Critical classification is behavioral, not directory-based. Changes to solver variables,
objective ordering, feasibility behavior, hard constraints, scheduler strategy, public APIs,
architecture, specifications, dependencies, or safety boundaries are critical or a hard stop.
`docs/ARCHITECTURE.md` remains protected when explicitly changed, but ordinary implementation
work does not load or propose it. Architecture records are a separate approved documentation task
after the feature unless its spec explicitly requires an architecture change.

## Requirements

- Python 3.12+, `uv`, Git, and Claude Code.
- `OPENAI_API_KEY` for supervisor reasoning.
- `OPENROUTER_API_KEY` for the default Qwen implementation route.
- A clean Git working tree at run start.
- A repository-local feature spec and at least one explicit `--allow` path.

No API key is stored in configuration or run state. Fact bundles, selected source text for the
builder, plans, diffs, and gate failures are sent to OpenAI, OpenRouter, or Claude according to the
chosen route. `.env` files, private-key files, binary files, and common live-key patterns are
excluded or redacted.

## Setup

```bash
uv sync --project tools/supervisor --group dev
uv run --project tools/supervisor python tools/supervisor/run.py doctor
```

## Start a run

Every run needs a feature spec and explicit allowed-path scope. Globs are supported, but narrow
paths are safer and produce better context.

```bash
uv run --project tools/supervisor python tools/supervisor/run.py run \
  --task "Implement the approved trip-import validation slice" \
  --spec docs/specs/trip-import.md \
  --allow 'apps/api/src/dispatch_api/imports.py' \
  --allow 'apps/api/tests/test_imports.py'
```

The command performs OpenAI intake, bounded Opus planning, and OpenAI plan review, then exits at the
repository's mandatory human-approval gate. It prints a `run_id` and the complete state.

Approve and continue:

```bash
uv run --project tools/supervisor python tools/supervisor/run.py approve <run-id> \
  --note "Approved exactly as planned, including the displayed allowed paths"
```

Inspect a stopped or completed run:

```bash
uv run --project tools/supervisor python tools/supervisor/run.py status <run-id>
```

If a patch stops because it proposed an unapproved path, inspect the preserved patch and explicitly
expand the scope before resuming:

```bash
uv run --project tools/supervisor python tools/supervisor/run.py approve <run-id> \
  --allow 'the/newly-approved/path.py' \
  --note "Approved this exact scope expansion after inspecting the stopped patch"
```

The preserved patch is never applied during approval. Resuming requests a fresh implementation
patch and validates it against the expanded scope before applying it.

Exit code `0` means complete or waiting for the normal approval gate. Exit code `2` means a human
decision or budget change is required. Exit code `1` means failure.

## Continuously execute an epic

Stage 1 continuous execution reads a versioned JSON roadmap and runs only the tasks listed in that
file. It never creates, splits, or appends tasks. Array order is the deterministic tie-breaker when
multiple pending tasks have all dependencies complete. Roadmap schema v2 also pins every task to a
stage in `docs/BUILD_PLAN.md`.

```bash
uv run --project tools/supervisor python tools/supervisor/run.py start \
  --roadmap docs/roadmaps/example.json \
  --max-tasks 10 \
  --max-minutes 240 \
  --max-spend-usd 25
```

The roadmap schema is deliberately strict. Unknown or missing fields fail before any model call.
Every spec must exist inside the repository, every allowed path must be explicit, task IDs must be
unique and stable, and dependencies must reference another listed task without cycles.

```json
{
  "version": 2,
  "epic_id": "phase-3d-slice1",
  "title": "Phase 3D deterministic solver skeleton",
  "plan_change_approval": null,
  "tasks": [
    {
      "id": "phase-3d-solver-skeleton",
      "title": "Build the approved deterministic solver skeleton",
      "stage": "phase-3d",
      "status": "pending",
      "spec_path": "docs/specs/phase3d-slice1.md",
      "allowed_paths": [
        "apps/api/src/dispatch_api/optimizer/**",
        "apps/api/tests/test_optimizer.py"
      ],
      "dependencies": [],
      "completion_criteria": [
        "The solver maximizes the number of scheduled trips without a hard-constraint violation",
        "The focused and existing API tests pass"
      ]
    }
  ]
}
```

`status` is either `pending` or `complete`. A pending task in a completed build-plan stage is
rejected, so finished phases cannot be regenerated. A task in a later planned stage hard-stops
before any model call. A deliberate exception requires `plan_change_approval` with `approved_by`,
timezone-aware `approved_at`, `reason`, and the exact approved `stages`; this is an auditable human
plan change, not an automatic supervisor decision. Runtime states such as running, paused, and failed live
only under `.supervisor/epics/<epic-id>/state.json`; the supervisor never edits the source roadmap
while executing it. A SHA-256 snapshot pins the roadmap for the entire epic, so changing it pauses
resume rather than silently changing scope.

Low- and medium-risk tasks auto-approve only when planning produced no hard-stop flag and no model
requested a human decision. High- and critical-risk tasks always pause. Architecture,
public-API, specification, dependency, safety, solver/optimizer, scheduler-strategy, unapproved
path, and all existing protected-decision gates also pause regardless of the displayed risk.
There is no risk downgrade path.

When a task pauses, inspect its `run_id` in the epic status. For an approved high-risk decision,
continue the existing single-task run and then resume the epic:

```bash
uv run --project tools/supervisor python tools/supervisor/run.py approve <run-id> \
  --note "Approved after reviewing the displayed decision and exact scope"
uv run --project tools/supervisor python tools/supervisor/run.py resume <epic-id>
```

Inspect epic state without making provider calls:

```bash
uv run --project tools/supervisor python tools/supervisor/run.py status --epic <epic-id>
```

Progress lines identify the epic and current task, durable stage, risk, provider/model route,
recorded spend, and final stop reason. They never include credentials. A task is marked complete
only after its focused commit is repository `HEAD` and the worktree is clean. The controller then
selects the next dependency-ready task automatically.

The epic stops at the configured task, wall-clock, or spend cap; on a dirty worktree; on missing or
changed roadmap inputs; on a task/provider failure; or on any human gate. A failed task can be
retried explicitly with `resume`; the per-task failure cap defaults to three. Interrupted
pre-implementation work is retried from the pinned roadmap task. Applied or committing work is
never guessed through: a dirty or ambiguous repository pauses for inspection.

## Allowed paths

Allowed paths are enforced before a patch is applied and again against the working-tree diff. A
patch containing an unapproved path is preserved under `.supervisor/runs/<run-id>/` and the run
stops. The supervisor never widens scope automatically.

## Routing and confidence

Routing combines task class, affected files, semantic diff signals, public API signatures, and
validation results. The highest-risk signal wins. `tests/**` and `docs/**` are not inherently safe:
a scheduler regression test or protected architecture document still receives the higher risk.

Model confidence contributes only 10% of the composite score. Deterministic gates, complete
context, plan matching, and historical accuracy carry the rest. Auto-continuation requires:

1. Every configured deterministic gate passed.
2. No hard stop or critical decision appeared.
3. Calibrated confidence is above `0.90`.
4. Review is not mandatory for the risk class.

Confidence below `0.75` stops for a human. Confidence from `0.75` through `0.90` routes to Claude
review. High-risk work always gets Claude review. Critical work always gets Opus review.

## Context and knowledge

The context builder always loads `CLAUDE.md`, `docs/PRODUCT.md`, `docs/ARCHITECTURE.md`,
`docs/DEVELOPMENT_WORKFLOW.md`, `docs/BUILD_PLAN.md`, and the supplied feature spec. The build plan
is lower-precedence directional context: it cannot override the rules, product, architecture,
approved spec, or workflow. Only a compact governing excerpt is injected on each call; the full
file hash still participates in fact and decision-cache invalidation. `--allow` defines mutation
scope only. Deterministic inspection separately discovers referenced modules and symbols, follows
their imports and callers, and selects matching tests anywhere in the same application component.
Read-only Python files are reduced to compact signatures, types, imports, and contracts instead of
being dumped wholesale. Each run's `context-manifest.json` records `writable_paths` separately from
`read_only_files`, alongside the exact inclusion/exclusion manifest.

Human-approved plan decisions are appended to `.supervisor/knowledge/decisions.jsonl`. They are a
search cache, not a new source of architectural truth. Each record includes hashes of its source
documents. Current decisions are injected as settled constraints and are filtered out if a planner
repeats them. A decision can be reopened only when its source hash changed or the current task
creates a concrete conflict.

Fact bundles are stored by source hash under `.supervisor/knowledge/facts/`. Repeated runs over the
same relevant files reuse the bundle. OpenAI intake, Claude planning, OpenAI plan approval, Claude
review, and OpenAI verification receive compact inputs rather than asking Claude to inspect the
repository again. Each run's `stage_metrics` and `events.jsonl` show the stage, provider, model,
input/output tokens, cost when the provider reports it, fact-cache hits, and why a paid reasoning
stage ran.

## Provider routing diagnostic

The normal implementation route is explicitly pinned to `qwen/qwen3-coder-next` in
`supervisor.toml`. Low and medium builder settings must remain OpenRouter Qwen model identifiers;
invalid non-Qwen values fail at startup. High and critical work still upgrades according to the
risk policy.

Print the resolved routing without making any API call:

```bash
uv run --project tools/supervisor python tools/supervisor/run.py routes
```

The output includes planning and review models plus every implementation risk tier, provider,
endpoint host, API-key environment variable, and mandatory-review status. `doctor` includes the
same routing table alongside its existing connectivity checks. No key value is printed.

| Stage or risk | Provider | Default model | Endpoint/auth |
|---|---|---|---|
| Inspection | Local | `deterministic-ast-facts` | No paid call |
| Workflow supervisor | OpenAI | `gpt-5.6` | `api.openai.com`, `OPENAI_API_KEY` |
| Planning | Claude | `opus` | Local Claude CLI auth |
| Low implementation | OpenRouter | `qwen/qwen3-coder-next` | `openrouter.ai`, `OPENROUTER_API_KEY` |
| Medium implementation | OpenRouter | `qwen/qwen3-coder-next` | `openrouter.ai`, `OPENROUTER_API_KEY` |
| High implementation | Claude | `sonnet` | Local Claude CLI auth |
| Critical implementation | Claude | `sonnet` | Local Claude CLI auth |
| Architecture implementation | Claude | `opus` | Local Claude CLI auth |
| Review | Claude | `sonnet`, or `opus` for critical | Local Claude CLI auth |

## Local state and recovery

Run data lives in the ignored `.supervisor/` directory. State is written atomically and every major
transition is appended to `events.jsonl`. Model patches, bounded context, plans, gate outcomes, and
reviews remain available after a crash. `status` is safe at any point.

Epic state additionally lives under `.supervisor/epics/<epic-id>/`. A preallocated task run ID and
atomic state writes let `resume` reconcile a completed commit, continue an approval wait, or safely
retry a clean pre-implementation interruption. It never invents a replacement task or silently
continues through an ambiguous applied diff.
