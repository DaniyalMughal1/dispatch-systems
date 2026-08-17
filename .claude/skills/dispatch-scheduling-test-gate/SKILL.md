---
name: dispatch-scheduling-test-gate
description: Verifies every touched hard constraint has a valid-case and invalid-case test, and every scheduling bug fix has a regression test, per CLAUDE.md's requirement to test scheduling logic. Use before merging any change to scheduling or constraint logic.
---

# Dispatch Scheduling Test Gate

## Purpose
Turn CLAUDE.md's testing requirement into a checkable gate: no constraint change or bug
fix lands without the tests that prove it works and prevent recurrence.

## When to invoke
- Before merging any change to scheduling or constraint logic.
- Immediately after fixing any scheduling bug.

## Source of truth
Read CLAUDE.md's "8. Test scheduling logic" before reviewing. This skill does not
restate that text — refer back to the file directly.

## Review procedure
1. List every hard constraint added, changed, or fixed in the diff.
2. For each, locate a test exercising the valid case (constraint satisfied) and a test
   exercising the invalid case (constraint violated).
3. If the diff fixes a bug, locate a regression test that reproduces the original
   failing scenario and confirm it passes against the fixed code.
4. Confirm tests exercise the constraint/scheduling function directly (unit-level), not
   only through a broad end-to-end path that could mask a false pass.

## Checklist
- [ ] Every touched constraint has at least one passing valid-case test
- [ ] Every touched constraint has at least one passing invalid-case test
- [ ] If this diff fixes a bug, a regression test reproducing the original bug exists
      and passes against the fix
- [ ] Tests target the constraint/scheduling function directly, not only via a broad
      integration path

## Verdict
- **PASS** — all touched constraints and bug fixes have the required tests.
- **FAIL** — a touched constraint is missing a valid-case or invalid-case test, or a bug
  fix has no regression test.
- **NEEDS HUMAN DECISION** — it's unclear whether something touched by the diff counts
  as a "hard constraint" requiring this treatment. Defer to `dispatch-constraint-audit`'s
  judgment or flag it explicitly rather than guessing.

## Output format
Report only, in order: PASS/FAIL/NEEDS HUMAN DECISION for each checklist item, one line
of reasoning per item, then an overall verdict. Do not write or modify tests unless the
user explicitly asks for fixes in this same request.
