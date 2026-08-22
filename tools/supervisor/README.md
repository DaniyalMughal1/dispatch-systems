# Dispatch Development Supervisor

The supervisor automates the repository's existing development workflow without becoming part of
the Dispatch application. It uses OpenAI as the workflow and architecture brain, Claude as a
bounded planning/review tool, and Qwen or Claude for implementation according to semantic risk.

It does **not** dispatch vehicles, change schedules, run production jobs, push branches, merge, or
deploy. A free local inspection stage reads the bounded repository context first and extracts a
compact fact bundle: signatures, types, imports, callers, relevant tests, source hashes, and
approved decisions. Claude planning and review receive that bundle without repository tools, so
they cannot reread the tree or repeatedly derive the same facts. Implementation models also
receive no tools and return a unified patch; local code validates its paths and semantics before
applying it.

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
Mandatory human approval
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
`docs/DEVELOPMENT_WORKFLOW.md`, and the supplied feature spec. It then selects allowed target files,
matching tests, direct imports, and current validation feedback within the configured line budget.
Each run stores an exact inclusion/exclusion manifest.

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

The first version does not automatically resume a process interrupted during a provider call. It
preserves the last durable state so the failure is inspectable and does not silently repeat a paid
request.
