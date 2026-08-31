# Dispatch Systems — Standard Development Workflow

This document defines the **process** every feature goes through. It does not restate
the engineering rules — those live in [`CLAUDE.md`](../CLAUDE.md) and are the source of
truth this workflow exists to enforce. Read CLAUDE.md first; this file tells you the
order of operations, not the rules themselves.

[`BUILD_PLAN.md`](BUILD_PLAN.md) is the canonical directional roadmap. It records completed work,
the active stage, later stages, and explicit not-yet scope. It guides sequencing but cannot override
CLAUDE.md, PRODUCT.md, ARCHITECTURE.md, an approved per-run spec, or this workflow.

Applies to every feature, regardless of size, unless noted otherwise.

---

## The 12-step workflow

| # | Step | Mandatory? |
|---|---|---|
| 1 | Feature idea / request | Mandatory |
| 2 | Spec creation | Mandatory |
| 3 | MVP scope review | Mandatory |
| 4 | Engineering review | Mandatory for anything touching architecture/scheduling; optional for trivial changes |
| 5 | Identify relevant Dispatch checks | Mandatory |
| 6 | **Human approval gate** | Mandatory, for every feature, including small changes (see note below) |
| 7 | Implementation | Mandatory |
| 8 | Tests | Mandatory for scheduling/constraint logic; otherwise standard |
| 9 | Code review | Mandatory |
| 10 | Fix/review loop | Conditional — runs only if step 8/9 or any Dispatch check returns FAIL or NEEDS HUMAN DECISION |
| 11 | Final verification | Mandatory |
| 12 | Small commit | Mandatory |

**Step 6 note:** the human approval gate stays mandatory for every feature — including
small ones — for now. This is a deliberate, temporary blanket policy while the project's
architecture is still settling; it may be relaxed later once that stabilizes.

---

## gstack command per stage

| # | Step | gstack command |
|---|---|---|
| 1 | Idea/request | None. `/office-hours` only if the idea itself is genuinely unvalidated — rare, since CLAUDE.md already defines the product. |
| 2 | Spec creation | `/spec` |
| 3 | MVP scope review | None (do **not** use `/plan-ceo-review` — it pushes scope expansion, which conflicts with MVP-only) |
| 4 | Engineering review | `/plan-eng-review` |
| 5 | Identify relevant checks | None — see selection table below |
| 6 | Human approval gate | None |
| 7 | Implementation | None (plain coding) |
| 8 | Tests | `cd apps/api && uv run pytest`; the optional local supervisor runs this automatically |
| 9 | Code review | `/review` |
| 10 | Fix/review loop | `/review` again after fixes; `/investigate` if a test reveals an actual bug, not just a missing test |
| 11 | Final verification | `/review` if not already clean; `/qa-only` only if the feature has a UI surface; `/health` optionally for a broader quality snapshot |
| 12 | Small commit | Plain `git commit`, focused diff. `/ship`'s CHANGELOG/VERSION conventions are a separate, later decision — not part of this per-feature workflow yet |

---

## Step 5 — Dispatch-specific check selection

Do not run all seven Dispatch skills on every feature. Select only what the feature
actually touches:

| If the feature touches... | Apply |
|---|---|
| Anything at all (every feature) | `dispatch-mvp-scope-check` |
| A new or changed hard constraint (capacity, qualification, pickup window, availability, overlap, ride time) | `dispatch-constraint-audit` + `dispatch-scheduling-test-gate` |
| Scheduling/optimization/constraint-evaluation code, or any new LLM integration | `dispatch-llm-boundary-check` |
| A write to trip/vehicle/driver/assignment/schedule state, an external side effect (notification, dispatch call), a new cron/webhook/background job, or an AI-generated recommendation shown to a user | `dispatch-autonomy-guard` |
| New domain logic, a new API endpoint, or data crossing a module boundary | `dispatch-typed-model-check` |
| An application service, simulation/dry-run, approval transition, audit event, connector, external API client, or future MCP-compatible tool | `dispatch-autonomy-guard` + `dispatch-typed-model-check` + `dispatch-llm-boundary-check` |
| Mock/sample/seed data, or a stub/partial implementation | `dispatch-no-fake-functionality-check` |

Example: a UI copy tweak triggers only `dispatch-mvp-scope-check`. A new hard constraint
triggers five of the seven.

---

## Stop conditions — where Claude must pause and ask

1. **Step 6, always, no exceptions.** Before any implementation begins, present the
   spec, the MVP scope verdict, the engineering review summary, and the selected
   Dispatch checks — then wait for explicit approval. This applies to every feature,
   including small ones, for now.
2. **Any `NEEDS HUMAN DECISION` verdict, at any stage.** Never guessed — stop with the
   specific question.
3. **Any finding that a path would execute a consequential operational action
   automatically**, or that an AI recommendation would auto-apply
   (`dispatch-autonomy-guard`). This requires a human decision on where the approval
   gate goes; it can't be resolved by continuing.
4. **Scope changes mid-flight.** If engineering review or implementation reveals the
   feature actually affects architecture, scheduling logic, operational side effects, or
   product scope beyond what was approved at step 6, stop and re-confirm rather than
   silently expanding the approved work.
5. **A simulation writes state, an approval is reusable after its proposal/data changes, a
   connector leaks vendor rules into the core, or a UI/API/tool handler bypasses the typed
   application service boundary.** These violate the approved agent-ready architecture and require
   correction or an explicit architecture decision before proceeding.
6. **Before step 12, if any applicable check is still FAIL** (not just an
   already-answered NEEDS HUMAN DECISION). Do not commit a failing check — loop back to
   step 10 instead.

---

## Definition of "done"

A feature is done when:

- The spec's scope matches what was implemented — no silent scope drift.
- `dispatch-mvp-scope-check` and every Dispatch check selected in step 5 report PASS, or
  any NEEDS HUMAN DECISION items have an explicit recorded answer from you.
- Every hard constraint touched has a valid-case and invalid-case test
  (`dispatch-scheduling-test-gate`), and any bug fix has a regression test.
- `/review` is clean.
- No path introduced autonomous execution of a consequential operational action
  (`dispatch-autonomy-guard` PASS).
- Any new boundary uses strict typed commands/results/errors; simulations are proven side-effect
  free; approval is tied to an exact proposal version; and audit events identify the caller and
  outcome.
- Connectors contain only translation/integration behavior. UI, HTTP, and future tool adapters call
  shared application services and do not duplicate or bypass decision logic.
- Automated tests, strict type checking, linting, and formatting checks all pass. From
  `apps/api`, run `uv run pytest`, `uv run mypy`, `uv run ruff check .`, and
  `uv run ruff format --check .`.
- The change is committed as one or a small number of clearly bisected, logical commits.

---

## Passive safety layer

The `destructive-command-guard` hook (`.claude/hooks/destructive-command-guard.py`,
wired via `.claude/settings.json`) runs automatically on every Bash command throughout
this entire workflow. It is **not a workflow step** — it's a passive backstop that
blocks or asks on destructive commands (broad `rm -rf`, force-push to main/master,
`git reset --hard`, `--no-verify`, destructive SQL) regardless of which step you're on.
Nothing in this document needs to invoke it; it's already always running.

---

## Deterministic gates

The backend tooling is configured in `apps/api/pyproject.toml`. Run these commands from
`apps/api` for steps 8 and 11:

```bash
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run pytest
```

The optional repository-local supervisor in `tools/supervisor` runs these commands after
each candidate implementation. A one-off `run` still stops at step 6. The Stage 1 `start`
command may satisfy step 6 automatically only for an explicit roadmap task classified as
low or medium risk with no hard-stop flag or unresolved human decision. High and critical
work always pauses. The supervisor also stops when a patch touches an unapproved path or
introduces an architecture, specification, public-API, dependency, safety, solver/optimizer,
scheduler-strategy, or other protected decision. See the supervisor README for the strict
roadmap schema, caps, persisted epic state, and resume workflow.

Roadmap schema v2 requires a `stage` on every task. The supervisor validates it against
`docs/BUILD_PLAN.md` before any model call: completed stages cannot be re-proposed, and planned
later stages hard-stop unless the roadmap records a named, dated, reasoned human
`plan_change_approval` for the exact stage. `phase-3d`, `optimization-quality`, `explanations`,
`sample-datasets`, `independent-validator`, `travel-provider`, `application-services`, `simulation`,
`api`, and `database` are complete and closed (SO1/SO2 accepted as the objective set for the current
MVP, no SO3; `dispatch_api.explanations.explain_result` produces typed facts strictly downstream of
`schedule()`, no rendering/persistence/agent layer; five explicitly SYNTHETIC representative
datasets exist with internally reviewed, measured expected outcomes -- not operator-reviewed;
`dispatch_api.independent_validator` independently verifies HC1-HC13 and result-integrity
invariants, never importing `optimizer.py` or OR-Tools;
`dispatch_api.production_travel.GoogleRoutesTravelTimeProvider` implements the existing
`TravelTimeProvider` against Google Routes API with additive batching, mocked-transport/
optimizer-regression tested only, **not yet live-verified**; `dispatch_api.services.generate_schedule`/
`simulate_schedule` are now the required product-facing orchestration boundary, with independent
validation wired in unconditionally at that boundary; `dispatch_api.services.compare_proposals` adds
pure, deterministic, side-effect-free proposal comparison, withholding SO1/SO2 objective preference
unless the two proposals are fully comparable; `dispatch_api.api` exposes four thin, transport-only
endpoints over that same services layer, backed by minimum PostgreSQL/SQLAlchemy/Alembic
persistence with database-constraint-authoritative idempotency -- no authenticated caller identity
exists yet; a stage-gap analysis then fixed a recursive-retry bug in expired-idempotency-key reclaim
and added permanent Alembic migration/scheduling-request-dedup regression coverage; the csv-import
stage is also complete: `dispatch_api.connectors.csv.import_csv_bundle` is the first inbound
connector, a pure adapter mapping a fixed-schema CSV bundle into the existing `SchedulingRequest`
via a two-pass structural-then-canonical design, returning typed `ImportProvenance`/`RowProvenance`
that is not yet durably persisted; the frontend stage is also complete: `apps/web` is a single-page
operator workspace over the existing `dispatch_api.api`, with one new thin adapter endpoint
(`POST /v1/imports/csv`, its own path-aware request-size limit, existing scheduling routes
unchanged at 5MB) and fully ephemeral workspace state -- no proposal history/retrieval UI); the
manual-overrides stage is also complete: `dispatch_api.overrides.apply_manual_overrides` is a pure,
no-I/O function applying one of nine approved typed override changes to a baseline's reconstructed
`SchedulingRequest` (never mutating the baseline or any `SchedulingResult`), reached via `POST
/v1/schedules/{proposal_id}/overrides/simulate`, which re-simulates via the existing, unmodified
`simulate_schedule()` and atomically persists the new simulation proposal, a `manual_overrides`
trace row, and an audit event on success only -- `Idempotency-Key` is required on this endpoint;
comparison against the baseline stays the existing, separate `/compare` call. The approval-workflow
stage is also complete: a new `approvals` table (`proposal_id UNIQUE`, `proposal_fingerprint`,
`input_fingerprint`, `approved_at`, `correlation_id`, `actor_id` always `NULL`, `note`) backs `POST
/v1/schedules/{proposal_id}/approve`; the service functions `approve_proposal()`/
`check_proposal_approval()`/`require_exact_proposal_approval()` require both `proposal_fingerprint`
and `input_fingerprint` to match before approving, proving only that a human explicitly approved
this exact persisted proposal and never that it is safe to execute -- a routing/external-data
snapshot still does not exist anywhere. Both generated and simulated proposals are approvable; one
approval per proposal (`UNIQUE(proposal_id)`); `Idempotency-Key` is required; no revoke/history
endpoint exists. The exports stage is also complete: a new `exports` table (`proposal_id`/
`approval_id` FKs, `export_type`, `export_schema_version`, `generated_at`, `correlation_id`,
`content_sha256`, `outcome`) backs `POST /v1/schedules/{proposal_id}/exports`, which requires both
`expected_proposal_fingerprint`/`expected_input_fingerprint` to match the canonical persisted
proposal and calls `require_exact_proposal_approval()` before building anything -- an unapproved
proposal cannot export. One deterministic ZIP (`schedule.csv`/`exceptions.csv`/`manifest.json`)
results; the manifest carries `routing_snapshot_bound: false`/`operational_readiness: false` plus
a factual caveat -- this proves only that an exact, human-approved proposal was exported, never
execution/dispatch/write-back/routing readiness. `Idempotency-Key` is required; a replay
regenerates byte-identical bytes from the persisted row's own `generated_at`. A contract-only
`ApprovedScheduleWritebackPort` Protocol satisfies the "define, but do not yet connect" outbound
port requirement, with zero implementations and zero callers. The
active marker is now `pilot`, but that stage — or any agent-ready service, connector, or
later stage — is not authorized without its own approved spec.

Planning reads `docs/PROJECT_DECISIONS.md` alongside the active `docs/BUILD_PLAN.md` stage and
resolves those settled choices before asking a planning model. New choices are classified as
Architecture, Public API, Scope, or Implementation. Only the first three create a decision stop;
ordinary implementation choices are delegated within the approved plan and allowed paths.

Normal feature work does not include `docs/ARCHITECTURE.md` in its planning packet or write scope.
It remains protected and is loaded only when the spec or allowed paths explicitly identify
architecture work. Record an architecture decision afterward in a separate approved documentation
task when one is genuinely required.

---

## Example: "add a vehicle capacity constraint"

1. **Idea:** "Prevent assigning more passengers/wheelchair users to a vehicle than it
   can hold."
2. **Spec (`/spec`):** defines the constraint's inputs (vehicle capacity by type,
   current assignment load), its failure shape, and confirms it belongs in the
   scheduling module — not the UI layer, not an LLM prompt.
3. **MVP scope review (`dispatch-mvp-scope-check`):** PASS — a capacity constraint is
   core to Product scope, not speculative.
4. **Engineering review (`/plan-eng-review`):** confirms where the constraint lives, how
   `VehicleCapacity`/`Assignment` relate, edge cases (mixed wheelchair + ambulatory
   passengers), and sketches the test plan.
5. **Relevant Dispatch checks:** `dispatch-constraint-audit`,
   `dispatch-scheduling-test-gate`, `dispatch-llm-boundary-check` (confirm no LLM in the
   decision path), `dispatch-typed-model-check` (confirm `Vehicle`/`Assignment`/
   `ConstraintViolation` stay typed). `dispatch-autonomy-guard` is flagged too: if this
   constraint would automatically cancel an *already-scheduled* trip when capacity rules
   change, that's an operational action needing an approval gate — a specific question
   for step 6.
6. **Stop.** Present the spec, scope verdict, eng review notes, and selected checks —
   including the open question about auto-flag-for-review vs. auto-cancel on an existing
   assignment — and wait for approval.
7. **Implementation:** the constraint function is written in the scheduling module,
   using typed models, returning a structured `ConstraintViolation` naming the specific
   vehicle/assignment that failed. No LLM call anywhere in the path.
8. **Tests:** valid case (assignment within capacity passes), invalid case (assignment
   exceeding capacity fails with the correct reason), plus a regression test if this
   stems from a reported overbooking incident.
9. **Code review (`/review`):** runs on the diff.
10. **Fix loop:** if `dispatch-constraint-audit` flags a too-generic failure reason, or
    `/review` flags dead code, fix and re-run.
11. **Final verification:** re-run `dispatch-constraint-audit`,
    `dispatch-scheduling-test-gate`, `dispatch-llm-boundary-check`,
    `dispatch-typed-model-check` — all PASS.
12. **Small commit:** one commit for the constraint + its tests, separate from any
    unrelated cleanup.

**Done** when: the constraint is implemented and explainable, valid/invalid tests exist,
all four selected Dispatch checks PASS, `/review` is clean, and the commit is scoped to
just this constraint.
