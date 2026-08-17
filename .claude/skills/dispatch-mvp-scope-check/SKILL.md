---
name: dispatch-mvp-scope-check
description: Checks a plan or diff for speculative features, premature infrastructure, or functionality built for hypothetical future needs, per CLAUDE.md's MVP-only principle. Use before implementing a new feature or before merging a PR.
---

# Dispatch MVP Scope Check

## Purpose
Catch scope creep before it lands: speculative features, unused extensibility points, or
infrastructure built ahead of a real, current need.

## When to invoke
- Reviewing a feature plan or spec before implementation starts.
- Reviewing a diff/PR before merge.
- Whenever asked "is this in scope for MVP?" or "are we over-building this?"

## Source of truth
Read CLAUDE.md's Product section and "1. MVP only" / "2. No unnecessary abstractions"
before reviewing. This skill does not restate that text — refer back to the file directly.

## Review procedure
1. List every new capability introduced by the plan/diff.
2. For each capability, check it against CLAUDE.md's stated Product scope (Canadian NEMT /
   accessible / contract transportation operators; integrate with existing operations).
3. Identify any config flag, plugin point, interface, or generalized framework with zero
   current caller.
4. Check whether removing anything "for later" would still leave today's feature working.

## Checklist
- [ ] Every new capability maps to a need stated or clearly implied by CLAUDE.md's Product
      section, not an assumed future need
- [ ] No config/flag/extension point exists with zero current caller in this diff
- [ ] No new abstraction layer, service, or generalized framework is added ahead of an
      actual current requirement
- [ ] Removing any "future-proofing" code would not break today's feature

## Verdict
- **PASS** — every item above is satisfied.
- **FAIL** — a capability is clearly speculative, or infrastructure is clearly premature,
  with no plausible current-MVP justification.
- **NEEDS HUMAN DECISION** — scope is genuinely ambiguous (e.g., unclear if a capability
  is core to the MVP or a nice-to-have) and cannot be resolved from CLAUDE.md alone. Do
  not guess — flag it with the specific question that needs an answer.

## Output format
Report only, in order: PASS/FAIL/NEEDS HUMAN DECISION for each checklist item, one line
of reasoning per item, then an overall verdict. Do not modify code or the plan unless the
user explicitly asks for fixes in this same request.
