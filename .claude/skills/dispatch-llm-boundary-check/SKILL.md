---
name: dispatch-llm-boundary-check
description: Confirms scheduling and optimization logic has no LLM dependency, and that LLM usage stays confined to interpretation/explanation/summarization, per CLAUDE.md's principle that optimization must stay separate from LLM functionality. Use before merging any diff touching scheduling, optimization, or constraint-evaluation modules.
---

# Dispatch LLM Boundary Check

## Purpose
Keep scheduling/optimization deterministic by confirming no LLM call sits in the
constraint-satisfaction or optimization decision path.

## When to invoke
- Reviewing any diff touching scheduling, optimization, or constraint-evaluation modules.
- Reviewing any new LLM integration, to confirm it stays in the interpretation/
  explanation layer rather than the decision layer.

## Source of truth
Read CLAUDE.md's "5. Keep optimization separate from LLM functionality" before
reviewing. This skill does not restate that text — refer back to the file directly.

## Review procedure
1. Identify every file in the diff that belongs to scheduling, optimization, or
   constraint-evaluation responsibility.
2. Search those files for LLM/AI-provider client imports, prompt construction, or calls
   to a model API.
3. Confirm scheduling/optimization functions produce deterministic output — same input,
   same output, no model call required to compute the result.
4. For any new LLM usage in the diff, confirm it is scoped to interpretation,
   explanation, summarization, or user assistance, not deciding whether a constraint is
   satisfied or which assignment is optimal.

## Checklist
- [ ] No LLM/AI-provider imports inside scheduling, optimization, or
      constraint-evaluation modules
- [ ] No prompt construction or model call exists in the path that determines whether a
      hard constraint is satisfied or which schedule/assignment is chosen
- [ ] Scheduling/optimization functions are deterministic and testable without any
      network or model dependency
- [ ] Any new LLM usage in this diff is scoped to interpretation/explanation/
      summarization, not constraint or optimization decisions

## Verdict
- **PASS** — scheduling/optimization code in this diff has no LLM dependency.
- **FAIL** — an LLM call sits in the constraint-evaluation or optimization decision path.
- **NEEDS HUMAN DECISION** — it's unclear whether a given module counts as
  "scheduling/optimization" versus an assistive/explanatory layer. Do not guess — flag
  the specific module in question.

## Output format
Report only, in order: PASS/FAIL/NEEDS HUMAN DECISION for each checklist item, one line
of reasoning per item, then an overall verdict. Do not modify code unless the user
explicitly asks for fixes in this same request.
