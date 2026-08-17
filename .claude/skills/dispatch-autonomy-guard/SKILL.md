---
name: dispatch-autonomy-guard
description: Verifies no code path autonomously executes a consequential operational action without an explicit human approval step, per CLAUDE.md's no-autonomous-actions and human-approval-required principles. Use before merging any diff that mutates trip/vehicle/driver/schedule state or triggers an external side effect.
---

# Dispatch Autonomy Guard

## Purpose
Confirm that operational actions (assign, dispatch, cancel, reassign, notify) only ever
execute after an explicit human approval, never automatically.

## When to invoke
- Reviewing any diff that writes to trip, vehicle, driver, assignment, or schedule state.
- Reviewing any diff that triggers an external side effect (notification, dispatch-system
  call, message send).
- Reviewing any new cron job, webhook handler, or background worker.
- Reviewing any code that surfaces AI-generated recommendations.

## Source of truth
Read CLAUDE.md's "3. No autonomous actions" and "4. Human approval required" before
reviewing. This skill does not restate that text — refer back to the file directly.

## Review procedure
1. List every code path in the diff that mutates operational state or triggers an
   external effect.
2. For each, trace what causes it to run: an explicit human action (button click, API
   call made on behalf of a user action), or something automatic (timer, model output,
   data arrival, pipeline step).
3. For any AI/recommendation-producing code, confirm its output is only ever stored or
   displayed, never executed directly.
4. For any new scheduled job, webhook, or background worker, confirm it does not perform
   an operational write without a human-approval step in front of it.

## Checklist
- [ ] Every state-mutating action in this diff is triggered by an explicit human action,
      not a timer, model output, or automatic pipeline step
- [ ] AI/recommendation output is stored or displayed as a proposal, never auto-executed
- [ ] No new cron job, webhook handler, or background worker performs an operational
      write without a human-approval step
- [ ] Where approval exists, it is enforced in code (a real gate), not just implied by a
      function or variable name

## Verdict
- **PASS** — every state-mutating path in the diff requires explicit human approval.
- **FAIL** — a path autonomously executes a consequential operational action.
- **NEEDS HUMAN DECISION** — it's unclear whether a given action is "consequential"
  enough to require approval (e.g., writing an internal log vs. dispatching a vehicle).
  Do not guess — flag it with the specific action in question.

## Output format
Report only, in order: PASS/FAIL/NEEDS HUMAN DECISION for each checklist item, one line
of reasoning per item, then an overall verdict. Do not modify code unless the user
explicitly asks for fixes in this same request.
