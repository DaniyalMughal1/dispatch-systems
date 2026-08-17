---
name: dispatch-constraint-audit
description: Verifies every hard scheduling constraint produces a structured, human-readable reason on failure, per CLAUDE.md's principle that every hard constraint must be explainable. Use before merging any new or modified hard constraint.
---

# Dispatch Constraint Audit

## Purpose
Confirm hard constraints never fail silently or opaquely — every violation must produce
a structured, actionable reason.

## When to invoke
- Reviewing any new or modified hard constraint (capacity, driver qualification, pickup
  window, vehicle availability, overlapping assignment, ride time, etc.).
- Reviewing any change to how constraint results are surfaced to operators.

## Source of truth
Read CLAUDE.md's "6. Every hard constraint must be explainable" before reviewing. This
skill does not restate that text — refer back to the file directly.

## Review procedure
1. List every hard constraint added or changed in the diff.
2. For each, confirm a failure returns a structured, typed result (e.g., a
   ConstraintViolation-style object), not a bare boolean or generic error string.
3. Confirm the failure reason is specific enough to act on — it names the rule and the
   offending value/entity, not just "invalid assignment."
4. Confirm the reason is generated deterministically in code, not by an LLM call (if
   uncertain, cross-check with `dispatch-llm-boundary-check`).
5. Confirm the constraint has a stable, referenceable name or id usable in tests, logs,
   and UI.

## Checklist
- [ ] Constraint failure returns a structured object, not a bare boolean or generic
      string
- [ ] Failure reason names the specific rule and offending value/entity
- [ ] Reason text is generated deterministically in code, not by an LLM
- [ ] Constraint has a stable, referenceable name/id

## Verdict
- **PASS** — every constraint touched by the diff meets the checklist.
- **FAIL** — a constraint fails silently, returns an unstructured/generic result, or its
  reasoning depends on an LLM call.
- **NEEDS HUMAN DECISION** — it's unclear whether a given rule is a "hard constraint"
  requiring this treatment versus a soft preference or business heuristic. Do not
  guess — flag the specific rule in question.

## Output format
Report only, in order: PASS/FAIL/NEEDS HUMAN DECISION for each checklist item, one line
of reasoning per item, then an overall verdict. Do not modify code unless the user
explicitly asks for fixes in this same request.
