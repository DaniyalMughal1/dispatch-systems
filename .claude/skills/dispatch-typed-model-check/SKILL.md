---
name: dispatch-typed-model-check
description: Confirms domain entities cross module and API boundaries as explicit typed models rather than untyped dicts or JSON, per CLAUDE.md's principle to use typed models everywhere. Use before merging any diff introducing new domain logic, API endpoints, or cross-module data passing.
---

# Dispatch Typed Model Check

## Purpose
Keep domain entities (Trip, Vehicle, Driver, Passenger, Facility, TimeWindow, Assignment,
ConstraintViolation, Schedule, Recommendation, and similar) explicit and typed instead of
passed around as unstructured data.

## When to invoke
- Reviewing any diff introducing new domain logic.
- Reviewing any new or changed API endpoint.
- Reviewing any diff that passes data between modules.

## Source of truth
Read CLAUDE.md's "9. Use typed models everywhere" before reviewing. This skill does not
restate that text — refer back to the file directly.

## Review procedure
1. Identify every place domain data crosses a function, module, or API boundary in the
   diff.
2. For each, check whether it's represented as an explicit typed model (class,
   dataclass, interface, or schema) or as an untyped dict, JSON blob, or `Any`.
3. If a new domain concept is introduced, confirm it gets its own explicit type rather
   than being bolted onto an unrelated existing type as loosely-typed optional fields.
4. Confirm the same concept uses consistent field names and types everywhere it appears
   in the diff.

## Checklist
- [ ] No function or API boundary in this diff passes a bare dict, `Any`, or untyped
      JSON where a domain type should exist
- [ ] Any new domain concept has its own explicit type, not bolted onto an unrelated
      existing type
- [ ] Field names and types for a given concept are consistent everywhere used in this
      diff
- [ ] API request/response shapes match their corresponding typed models

## Verdict
- **PASS** — all domain data in the diff is explicitly typed.
- **FAIL** — domain data crosses a boundary untyped, or a new concept is introduced
  without a dedicated type.
- **NEEDS HUMAN DECISION** — it's unclear whether something is a genuine "domain
  concept" warranting its own type versus incidental/transient data. Do not guess — flag
  the specific case.

## Output format
Report only, in order: PASS/FAIL/NEEDS HUMAN DECISION for each checklist item, one line
of reasoning per item, then an overall verdict. Do not modify code unless the user
explicitly asks for fixes in this same request.
