---
name: dispatch-no-fake-functionality-check
description: Ensures mock, hardcoded, placeholder, or simulated functionality is clearly labeled and never presented as production functionality, per CLAUDE.md's no-fake-functionality principle. Use before shipping any feature, and whenever a diff includes mock data, seed data, or stub functions.
---

# Dispatch No-Fake-Functionality Check

## Purpose
Prevent mocked, hardcoded, or unimplemented functionality from being presented as if it
were real and working.

## When to invoke
- Before shipping any feature.
- Reviewing any diff that includes mock/sample/seed data.
- Reviewing any diff that includes a stub or partially-implemented function.

## Source of truth
Read CLAUDE.md's "7. No fake functionality" before reviewing. This skill does not
restate that text — refer back to the file directly.

## Review procedure
1. Identify any mock, hardcoded, placeholder, or simulated data or behavior introduced
   in the diff.
2. Confirm it's clearly labeled as such in code (naming, comments) and in any UI or API
   surface it reaches.
3. Identify any stub or not-yet-implemented function; confirm it fails loudly or returns
   an explicit "not implemented" signal rather than a silent, plausible-looking default.
4. Confirm no UI element or API response implies a capability that isn't actually wired
   up end-to-end.

## Checklist
- [ ] Mock/sample/seed data is clearly labeled in code and in any UI/API surface it
      reaches
- [ ] Stub or unimplemented functions raise or return an explicit "not implemented"
      signal, not a silent fake default
- [ ] No UI element or API response implies a working capability that isn't actually
      implemented
- [ ] Demo/dev-only data paths are distinguishable from production data paths

## Verdict
- **PASS** — all mock or incomplete functionality is clearly and honestly labeled.
- **FAIL** — fake or mock functionality is presented as if real, or a stub silently
  succeeds without indicating it's incomplete.
- **NEEDS HUMAN DECISION** — it's unclear whether something is production-facing or
  internal/dev-only, or whether a given labeling approach is sufficient. Do not guess —
  flag the specific case.

## Output format
Report only, in order: PASS/FAIL/NEEDS HUMAN DECISION for each checklist item, one line
of reasoning per item, then an overall verdict. Do not modify code unless the user
explicitly asks for fixes in this same request.
