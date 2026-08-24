# CodeRouter for Dispatch Systems

## Verified upstream

Dispatch Systems uses the official `Code-Router/CodeRouter` project and the published
`coderouter-cli` npm package. The integration is pinned to CLI `0.1.8`, which requires Node 24 or
newer. Use `npx` so the repository does not acquire a Node dependency or store credentials.

```bash
npx --yes coderouter-cli@0.1.8 --version
```

Do not run `coderouter init` in this repository. It writes user-level MCP configuration and seeds
generic project files that would weaken the Dispatch-specific profile. The CLI already works
directly from the repository root.

## Secrets and authentication

CodeRouter reads `OPENROUTER_API_KEY` and `OPENAI_API_KEY` from the process environment. Export
them in the terminal that starts CodeRouter. Do not paste keys into CodeRouter's setup wizard,
`.coderouter/config.json`, a repository `.env`, command arguments, logs, or commits.

Claude planning and review use the installed, authenticated Claude Code CLI. The OpenAI route is
reserved for explicit supervisory/approval runs. CodeRouter must not persist either API key in
`~/.coderouter/credentials.json` for this project.

## Governing context

`AGENTS.md` is a compact, high-priority index that points CodeRouter to the existing sources of
truth. `.coderouter/rules/dispatch-governance.md` is injected on each supported plan, agent, or
orchestrate run. `.coderouter/memory.md` contains routing hints only. It does not duplicate or
override project rules.

The profile directs low-risk docs, tests, and mechanical orchestrate subtasks to
`openrouter_agent,qwen/qwen3-coder-next`. High-risk work is not assigned to a Qwen subagent.
Planning and review are configured for Claude Code. Use OpenAI only with an explicit forced route
after the task reaches a genuine supervisory or approval decision.

## Safety posture

CodeRouter works in isolated Git worktrees unless `--apply` is passed. For Dispatch Systems:

- Never pass `--apply` until the diff, required checks, and human approval are complete.
- Never use `--fast`; it skips context and validators.
- Never use the aggressive or migration loop presets.
- Do not run a loop whose allowed paths are empty or broader than the approved task.
- Do not use CodeRouter to begin Phase 3D without separate feature approval.
- Stop on every boundary in `AGENTS.md` and `docs/DEVELOPMENT_WORKFLOW.md`.

The existing custom supervisor remains intact under `tools/supervisor/` as a manual fallback. It
is no longer the default entry point for new bounded CodeRouter work, but nothing has been deleted
or migrated. Do not run both controllers on the same task.

## Upstream limitations in 0.1.8

The current CLI parses project-level `routes`, `routeOverrides`, `validators`, `workflows`, and
`costCeilings`, but its normal execution path does not consistently apply those fields. Its
README overstates the current wiring. The Dispatch config records the intended policy for future
compatible releases, while the commands below force routes and require validators explicitly.

The built-in loop enforces its generated iteration, cost, file-count, blocked-file, and approval
limits. It does not provide a repo-local deterministic pre-edit gate for architecture, public API,
safety, or spec changes. Until upstream adds that gate, autonomous loops are approved only for
tasks whose narrow allowed paths make protected changes impossible. All other work stops after
planning for human review.

## No-op and smoke checks

Read-only route check, with no model call:

```bash
npx --yes coderouter-cli@0.1.8 route \
  "Update integration documentation without changing application behavior" \
  --cwd "$PWD" --explain
```

Harmless isolated dry run. It may edit only its temporary worktree and must not be applied:

```bash
npx --yes coderouter-cli@0.1.8 run \
  --mode agent \
  --effort low \
  --route openrouter_agent,qwen/qwen3-coder-next \
  --cwd "$PWD" \
  "Read AGENTS.md and docs/CODEROUTER.md. Check them for broken local path references. Do not change application code, governing documents, specs, or behavior. If no correction is required, make no files changes and report that result."
```

## Start and resume

Start an interactive Dispatch session:

```bash
cd /Users/daniyalmughal/Documents/dispatch-systems
npx --yes coderouter-cli@0.1.8 repl --cwd "$PWD"
```

CodeRouter `0.1.8` starts its interactive REPL with `apply on`, unlike one-shot commands. Before
entering any task, type `/apply` once and confirm that the footer reads `apply off`. The command
toggles the setting; do not type it again during the session unless you intentionally want to
re-enable automatic application after review and approval.

Start a bounded low-risk implementation with an explicit Qwen route. Omit `--apply`:

```bash
npx --yes coderouter-cli@0.1.8 run \
  --mode agent --effort low \
  --route openrouter_agent,qwen/qwen3-coder-next \
  --cwd "$PWD" \
  "<approved task, exact allowed paths, verifier commands, and stop conditions>"
```

Plan protected or higher-risk work with Claude and stop before implementation:

```bash
npx --yes coderouter-cli@0.1.8 run \
  --mode plan --effort high \
  --route claude_code,opus \
  --cwd "$PWD" \
  "<planning request; no implementation>"
```

CodeRouter `0.1.8` resumes multi-turn work only in its interactive REPL or Studio session; it has
no headless `resume <run-id>` command. Reopen the same REPL session when it remains available. For
a one-shot run, use the saved artifact under `.coderouter/runs/<run-id>/` as review input and start
a new command. Generated plans live under `.coderouter/plans/`; both locations are ignored and
must not be committed.

For a narrowly scoped autonomous verification/fix loop, first preview the generated spec and
confirm its allowed paths, verifier, limits, and approval setting. Do not use `--run` on the first
command:

```bash
npx --yes coderouter-cli@0.1.8 loop \
  "<approved low-risk goal with exact allowed paths and verifier>" \
  --preset safe --max-iterations 4 --cwd "$PWD" --json
```

Only after human review of that preview, repeat with `--run`. Never add `--apply`; CodeRouter will
pause with the worktree awaiting approval when changes exist.
