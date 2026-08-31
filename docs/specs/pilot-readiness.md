# Pilot Readiness Stage — Verification, Not New Capability

## Status

**APPROVED**, with the corrections below. Implementation is authorized, limited exactly to what
section 26/"Implementation permission" describes: the representative dataset, pilot verification
tests, `docs/PILOT_READINESS.md`, and only the smallest fix for a genuine blocking defect if one is
found. This stage remains a **readiness/verification** stage — it is not broadened into feature
development.

## Approved decisions (governs everything below)

- **Readiness-classification correction (supersedes section 24 as originally drafted)**: even if
  every locally-runnable check passes, the correct classification is **CONDITIONALLY READY FOR
  SUPERVISED PILOT — EXTERNAL VALIDATION REMAINING**, never a bare "READY FOR SUPERVISED PILOT,"
  while real operator/dispatcher review, human comprehension review, and live Google Routes
  verification remain open. Three-tier hierarchy, never collapsed: **TECHNICAL PILOT READINESS**
  (provable locally) -> **SUPERVISED PILOT READINESS** (may be classified conditionally while
  explicit external dependencies remain) -> **FULL MVP PILOT GATE COMPLETE** (requires every
  literal BUILD_PLAN pilot-gate item satisfied). The `pilot` BUILD_PLAN stage is **not** closed by
  this local verification pass while items 1, 7, and the human half of item 4 stay open.
- **Q1 — Dataset composition approved**, expanded: ~25 trips, ~6 fixed pairings (20-30
  trips/5-7 pairings target), inside the reliable medium-scale envelope, deliberately including
  ambulatory trips, wheelchair trips, mixed vehicle types, capacity pressure, wheelchair-capacity
  pressure, driver-qualification constraints, vehicle-availability constraints, driver-shift
  constraints, pickup/dropoff windows, appointment-time pressure, >=1 `return_trip_id`
  relationship, >=1 legitimate unscheduled trip arising from real contention/feasibility (never an
  artificially invalid input), and >=1 late-but-scheduled trip **only if the optimizer naturally
  produces one** under the designed data — never forced. If ~25/6 pushes solve behavior toward
  instability, the dataset shrinks, not the optimizer's limits.
- **Q2 — Manual-override scenario changed to a time-window override** (supersedes the original
  draft's `TripExclusionOverride` choice): a realistic `TripPickupWindowOverride` on one
  baseline-scheduled trip, tightened/shifted enough to meaningfully change the candidate schedule
  (different assignment, changed timing, changed lateness, or another trip's scheduled/unscheduled
  status flipping) — a `TripDropoffWindowOverride` is acceptable instead only if the final dataset
  makes that materially more realistic/provable. The outcome is observed, never forced by changing
  optimizer logic. `NOT_COMPARABLE` objective preference is still expected and required (input
  fingerprint changes) — comparison semantics are not weakened.
- **Q3 — Browser verification approved with a practical fallback**: use available browser/computer
  tooling if connected; if unavailable, classify browser smoke as **NOT RUN — browser tooling
  unavailable** (never invent a pass), citing the real Next.js/FastAPI/HTTP workflow and frontend
  integration tests only as supporting evidence, never as a substitute PASS. No product code is
  added merely because browser tooling is unavailable.
- **Q4 — Readiness classification categories fixed**: `PASS`/`PASS WITH LIMITATION`/`BLOCKED`/
  `NOT RUN` per item, and exactly one overall classification from (1) READY FOR SUPERVISED PILOT,
  (2) CONDITIONALLY READY FOR SUPERVISED PILOT — EXTERNAL VALIDATION REMAINING, (3) NOT READY —
  PRODUCT DEFECT. External dependencies (real operator data, dispatcher review, live Google
  Routes) are never classified as product defects.
- **Q5 — BUILD_PLAN's 7 literal pilot-gate items remain authoritative**, reconfirmed by a fresh
  read before implementation (section 1). Existing future limitations elsewhere in BUILD_PLAN
  (authenticated actor identity, routing-snapshot/freshness, proposal history/retrieval,
  execution/write-back) are documented in the pilot report as known limitations, never treated as
  new `pilot` checklist items.
- **Real operator data item**: never marked complete using the synthetic dataset. The synthetic
  dataset provides *representative technical rehearsal evidence only*. A precise external
  follow-up is recorded (section 5): obtain anonymized/minimized representative operator data,
  import it through the same connector, compare canonical fields/constraints/workflow assumptions,
  review schedule/exceptions with an actual dispatcher/operator, record discrepancies and required
  model changes. No real operator PII is ever stored in this repository.
- **Dispatcher understandability split**: automated evidence may prove reason codes/structured
  facts/deterministic explanation text exist, are exposed in the UI/export, contain no fabricated
  causal claims, and that exported exceptions match the persisted proposal. Automation cannot prove
  actual human comprehension — that pilot-gate item stays open until a real dispatcher/operator
  reviews it.
- **Live Google Routes**: no fake/mocked live-provider verification is run. This item is reported
  as **BLOCKED — external credential unavailable**, with the concrete future smoke procedure
  preserved (section 11) for when a key becomes available. No key is ever committed or stored.

---

## Core pilot question (restated)

Can a real operator safely complete the supported workflow —

```text
CSV import -> canonical validation -> generate -> inspect scheduled/unscheduled ->
understand deterministic exceptions -> simulate a manual override -> compare candidate vs
baseline -> explicitly approve the exact proposal -> export approved schedule + exception report
```

— while every one of these stays true: deterministic hard-constraint enforcement, independent
validation, truthful explanations, exact proposal approval, no consequential external action,
explicit routing-readiness limitations, and complete traceability of every step?

---

## 1. Exact BUILD_PLAN pilot-gate inventory

`docs/BUILD_PLAN.md`'s `### MVP pilot gate` section, read verbatim, has exactly **7** unchecked
items. Classified per the requested A/B/C/D scheme (nothing marked complete by this document):

| # | Item (verbatim/near-verbatim) | Class | Why |
|---|---|---|---|
| 1 | "Compare representative/synthetic sample datasets and their scheduling assumptions against anonymized real operator data, actual operator workflows, or direct dispatcher/operator review. Internally reviewed synthetic datasets ... are not a substitute for this validation." | **D** | Requires real anonymized operator data or an actual dispatcher — neither exists in this environment. Cannot be honestly completed from synthetic local testing alone, and the item's own text already says so. |
| 2 | "Run the complete human workflow on representative and pilot data." | **B** | Achievable now with a representative *synthetic* dataset and a real execution of every workflow step. "Pilot data" in the literal sense (real operator data) is not available — this item can be satisfied for its *representative-data* half only; see section 5. |
| 3 | "Confirm zero independently validated hard-constraint violations." | **B** | The mechanism (`independent_validator`) is already built and unit-tested per-HC; what's missing is a fresh, structured HC1-HC13 evidence report run against *this stage's own* end-to-end pilot proposal, not a new capability. |
| 4 | "Confirm every assignment and exception is understandable to a dispatcher." | **Split: B (structural) / D (human comprehension)** | Structural completeness (reason codes present, facts present, no fabricated causal claims, exported data matches the UI) is automatically verifiable. Actual comprehension "to a dispatcher" requires an actual dispatcher, which is not available. |
| 5 | "Confirm no consequential action occurs without human approval and a complete audit trail." | **A, with a B-level consolidated report** | Already objectively true and already covered by existing tests across the approval-workflow/exports stages (approval gate tests, the `ApprovedScheduleWritebackPort` no-caller static tripwire, audit-event tests). What's missing is only a consolidated pilot-level demonstration, not new capability or new proof technique. |
| 6 | "Confirm the operator can import, review, adjust, approve, and export without hidden repair." | **B** | Maps directly to the end-to-end workflow (section 5) plus, per the brief's own recommendation, one supervised real-browser click-through (section 12). |
| 7 | "Run the opt-in live Google Routes provider smoke test with an authorized API key..." | **D** | `DISPATCH_GOOGLE_ROUTES_API_KEY` is not set in this environment (confirmed: `env | grep GOOGLE` returns nothing). Cannot be honestly completed without a real key. Per the item's own text: "the absence of a locally configured API key ... is not, and must never be represented as, successful live validation." |

**Items classified D (1 and 7) cannot be closed by this stage in this environment.** Item 4 is
half-D. This is stated plainly now so the eventual readiness classification (section 24) is not a
surprise.

---

## 2. "Pilot ready" — a three-tier hierarchy, never collapsed

### TECHNICAL PILOT READINESS

Can be proven **entirely locally**, without a real operator or a live Google Routes key. The
deterministic core, application services, persistence, API, and frontend implement the full
supported workflow correctly, verifiably, and safely on synthetic representative data, with:

- Zero independently-validated hard-constraint violations on the pilot dataset's generated
  proposal.
- Every unscheduled trip carrying deterministic, structurally complete reason codes/facts.
- No consequential action reachable without an exact, explicit human approval.
- No outbound/external mutation surface connected to anything.
- Full backend + frontend automated test suites green, including PostgreSQL.
- Explicit, accurate documentation of every known limitation (routing snapshot, auth, scale,
  proposal history, live-provider verification).

This is what this stage can actually deliver and is expected to fully achieve.

### SUPERVISED PILOT READINESS

Builds on TECHNICAL PILOT READINESS. May be classified **conditionally** while explicit external
dependencies remain open — this is the tier this stage's evidence, if everything local passes,
actually reaches: **CONDITIONALLY READY FOR SUPERVISED PILOT — EXTERNAL VALIDATION REMAINING**
(section 24). It does not require real operator data, dispatcher review, or a live Google Routes
key to *reach this tier* — those are the explicit, named, tracked dependencies that keep it
"conditional" rather than unconditional.

### FULL MVP PILOT GATE COMPLETE

Requires **every literal BUILD_PLAN pilot-gate item** to be satisfied — all 7 items from section 1,
including real operator data/dispatcher review (item 1), human dispatcher comprehension review
(the human half of item 4), and live Google Routes verification (item 7). **Not achievable in this
environment.** This document will not claim it, manufacture evidence for it, or check off the
checklist items that require it. Reaching this tier is what allows the `pilot` BUILD_PLAN stage
itself to close (section 27) — this stage's local verification pass does not close the stage while
this tier is unreached.

Separately, **PRODUCTION READY** (a distinct, later concern, not part of this three-tier pilot
hierarchy) additionally requires: authenticated actor identity (not `NULL` `actor_id`), a resolved
routing-freshness/snapshot binding before any execution/write-back capability exists, a connected
and vetted outbound write-back adapter, access control, and real-world operational scale
validation beyond the synthetic benchmark tiers. **Explicitly out of scope for this stage** — the
`access-control`, `vendor-connectors`, and `external-agent-access` stages own these, in that
order, per BUILD_PLAN.

### What must be true before a first *supervised* pilot can start

- **TECHNICAL PILOT READINESS** is achieved (this stage's actual deliverable).
- The live Google Routes gate (item 7) is either satisfied with a real key, or the pilot explicitly
  runs on the deterministic/mocked travel provider with that limitation disclosed to the operator
  before the session — never silently.
- The operator/dispatcher present at the supervised session understands, going in, that: there is
  no execution/write-back (every action stays inside this app), there is no authenticated
  per-user identity, there is no persisted routing-freshness guarantee, and the session is
  ephemeral (no cross-session history).

---

## 3. End-to-end workflow test — design

One integration test exercising all 12 requested steps against the real HTTP API (mirrors the
existing `apps/api/tests/api/` style — `TestClient`, real Alembic-migrated database, fake
network-free `TravelTimeProvider`, no live network call), plus a companion manual/scripted browser
walkthrough (section 12) exercising the same steps through `apps/web`.

```text
1.  POST /v1/imports/csv with the new "pilot" dataset's CSV bundle -> 200, valid SchedulingRequest
2.  (canonical validation is structural to step 1 -- import_csv_bundle's two-pass design already
    runs validate_scheduling_request(); a malformed-bundle negative case is exercised separately,
    section 22)
3.  POST /v1/schedules/generate with the imported SchedulingRequest -> 201, a "generated" proposal
4.  (independent validation is structural to step 3 -- generate_schedule() already calls
    validate_schedule_or_raise() unconditionally; section 6 adds an EXPLICIT, separate
    check_proposal_approval-style report by calling independent_validator.validate_schedule()
    directly against the reconstructed final SchedulingResult, for a durable, inspectable pilot
    artifact rather than relying only on "the call didn't raise")
5.  Inspect the response: assert >=1 UnscheduledReasonCode present (the guaranteed
    over-wheelchair-capacity trip), assert scheduled_trip_count + unscheduled_trip_count ==
    total_trip_count, assert every ScheduledTripFact/UnscheduledTripReason has a structurally
    valid code
6.  POST /v1/schedules/{proposal_id}/overrides/simulate with a realistic override (section 8) ->
    201, a new "simulated" proposal derived from the baseline, baseline untouched
7.  POST /v1/schedules/compare with (baseline, candidate) -> factual metric/assignment/exception
    deltas; assert NOT_COMPARABLE for objective preference (input changed) while deltas are still
    real numbers, never fabricated
8.  POST /v1/schedules/{candidate_id}/approve with exact expected fingerprints and a fresh
    Idempotency-Key -> 201; retry the identical request with the SAME key -> 201 replay, exactly
    one approvals row
9.  POST /v1/schedules/{baseline_id}/exports -- MUST fail 409 PROPOSAL_NOT_APPROVED (baseline was
    never approved, proving approval never leaks across proposals)
10. POST /v1/schedules/{candidate_id}/exports with exact expected fingerprints and a fresh
    Idempotency-Key -> 200, ZIP bytes; retry with the SAME key -> 200, byte-identical bytes, no
    second exports row, no second success audit event
11. Unzip and assert: schedule.csv/exceptions.csv/manifest.json all present, manifest identity
    fields match the approved candidate proposal exactly, routing_snapshot_bound=false,
    operational_readiness=false
12. Query audit_events/idempotency_records/exports/approvals/manual_overrides directly against the
    test database session and assert one coherent, correlated trace exists end to end (no orphan
    rows, no missing audit rows for any successful step)
```

New test file: `apps/api/tests/test_pilot_e2e.py` (or `apps/api/tests/api/test_pilot_e2e.py` if it
needs the HTTP `client`/`db_session` fixtures — it does, so the latter). One long, narratively
ordered test function (not 12 tiny ones) is appropriate here since the whole point is proving
**continuity** across steps — matches this project's own precedent of narratively-ordered
integration tests where sequencing is the thing under test (e.g. the re-import/simulate/compare
test in `Workspace.test.tsx`).

---

## 4. Representative dataset — gap analysis and new design

### What exists today (read from `apps/api/sample_data/`, not assumed)

| Dataset | Trips/Pairings | Exceptions? | Appointment lateness? | `return_trip_id`? | Character |
|---|---|---|---|---|---|
| `tiny` | 5/2 | No (all scheduled by construction) | Uses the field once | Uses the field once | Toy, deliberately trivial |
| `normal` | 30/6 | **No** — measured outcome is all 30 scheduled, zero exceptions | Field used (~40% of trips) but no confirmed nonzero lateness case | No | Realistic demand bands, but zero-exception outcome |
| `wheelchair_heavy` | 20/4 | Yes, guaranteed (pigeonhole construction) | No | No | Deliberately adversarial (5 trips at one exact simultaneous instant) — built for validator/explanation stress testing, not workflow realism |
| `impossible` | 7/4 | Yes, heavily | No | No | Deliberately near-fully-infeasible, exercises all 9 `UnscheduledReasonCode`s |
| `stress` | 60/12 (opt-in) | Varies | No | No | Benchmark-only, not for workflow narrative |

**No existing dataset satisfies the pilot scenario's full requested mix** (a legitimate,
non-adversarial unscheduled outcome + observable appointment-lateness tradeoff + a
`return_trip_id` relationship + multi-vehicle/driver mix + capacity limits + time-window pressure,
all in one representative-scale scenario). `normal` is closest in realism but has zero exceptions
by its own measured, honest outcome; `wheelchair_heavy` has exceptions but by adversarial
construction, not organic demand pressure.

### Proposed new dataset: `pilot`

Smallest new dataset that covers the requested mix, sized well inside the already-validated
"medium" benchmark tier (20 trips/4 pairings, ceiling 3.0s, observed 0.15s-0.17s) — **not** a
stress dataset:

- **~25 trips, 6 pairings** (4 AMBULATORY, 2 WHEELCHAIR — mirrors `normal`'s proven pairing mix).
- Morning/afternoon demand-band pickup windows (`normal`'s already-proven, non-manufactured
  time-window-pressure pattern), reused, not reinvented.
- ~10 trips carry `appointment_time` with moderately tight margins — the *actual* resulting
  lateness (zero or nonzero) is **measured after construction and reported honestly**, exactly
  matching this project's own established discipline (`normal`'s and `wheelchair_heavy`'s
  docstrings both do this) — never forced to a specific value.
- **Exactly one** trip requesting more wheelchair passengers (3) than any vehicle's
  `wheelchair_capacity` (2) — a single-cause, non-adversarial, guaranteed
  `INSUFFICIENT_WHEELCHAIR_CAPACITY` unscheduled outcome (the same *mechanism* `wheelchair_heavy`
  already uses for its "guarantee 2," reused standalone without the adversarial simultaneous-pickup
  pigeonhole construction).
- **One `return_trip_id` pair**: an outbound trip and a same-day return trip, linked, to exercise a
  field no existing dataset uses at all. The pair is canonically valid (a real return leg with its
  own feasible pickup window after the outbound trip's dropoff) — no new scheduling rule beyond
  existing `return_trip_id`/IV5 semantics is introduced.
- Standard AMBULATORY/WHEELCHAIR vehicle-type and driver-qualification constraints throughout
  (reuses `normal`'s established vehicle/driver construction: `WHEELCHAIR_SERVICE`-qualified
  drivers paired only with `WHEELCHAIR` vehicles), plus each pairing's `Driver.shift`/
  `Vehicle.availability_window` bounding when trips can be served, exactly as every existing
  dataset already models.
- **No trip is forced to be late.** If the optimizer's own SO2 pass naturally produces >=1
  scheduled trip with `lateness_seconds > 0` under this data, that is recorded honestly as
  observed evidence; if it does not, the pilot report says so honestly rather than manufacturing
  one.

New files, mirroring the existing five datasets' exact pattern:
`apps/api/sample_data/pilot.py` (typed builder, `SampleDataset`/`DatasetExpectation`),
`sample-data/pilot/README.md` (repository-level identity + measured-outcome documentation, same
as the other four).

---

## 5. Real operator data boundary — what this stage can and cannot close

BUILD_PLAN's pilot-gate item 1 explicitly requires anonymized real operator data, actual operator
workflows, or direct dispatcher/operator review, and explicitly states that internally-reviewed
synthetic datasets are **not** a substitute. This stage:

- **Will** produce a representative *synthetic* pilot dataset and prove the full workflow against
  it (section 3/4).
- **Will not** describe any of this as "operator-reviewed," "real-world validated," or "production
  validated." Every report artifact this stage produces will say "representative synthetic
  data" explicitly, every time the dataset is referenced.
- **Will** leave pilot-gate item 1 (and the human-comprehension half of item 4) unchecked and
  explicitly flagged as requiring real operator/dispatcher engagement this stage cannot supply.

**Precise external follow-up requirement, recorded in `docs/PILOT_READINESS.md`** for whoever
executes it later:

1. Obtain anonymized/minimized representative operator data (no real passenger PII).
2. Import it through the same `dispatch_api.connectors.csv` connector this stage already exercises
   — no separate ingestion path.
3. Compare canonical fields/constraints/workflow assumptions against what the synthetic `pilot`
   dataset assumed (vehicle-type taxonomy, qualification vocabulary, capacity ranges, realistic
   trip volume/timing distribution).
4. Review the resulting schedule/exceptions with an actual dispatcher/operator.
5. Record discrepancies and any required model changes as their own follow-up decision(s) — not
   implemented speculatively now.

If a real anonymized dataset or dispatcher becomes available later, that is new evidence for a
**future** pass at this same checklist item — not something this stage can manufacture.

---

## 6. HC1-HC13 verification plan

Two complementary evidence sources, neither replacing the other:

1. **Existing dedicated constraint tests** (`apps/api/tests/test_constraints.py`) already prove
   every HC1-HC13 formula has both a valid-case and an invalid-case test, independent of any
   dataset. This is the authoritative source for "does the formula itself work," and is not
   re-derived here.
2. **New pilot-specific evidence**: run `independent_validator.validate_schedule()` (not just
   `validate_schedule_or_raise()`, so a full `ValidationResult` is captured even if empty) directly
   against the `pilot` dataset's actual generated `SchedulingResult`, and record a structured table:

   | HC | `ValidationViolationCode` | Result | Evidence |
   |---|---|---|---|
   | HC1 | `HC1_SEAT_CAPACITY_EXCEEDED` | PASS | 0 violations found by `validate_schedule()` against the pilot proposal |
   | HC2 | `HC2_WHEELCHAIR_CAPACITY_EXCEEDED` | PASS (exercised) | The overcapacity trip is correctly **unscheduled**, not incorrectly scheduled — proven by its presence in `exceptions`, not `assignments` |
   | HC3-HC6, HC11, HC12 | (per-code) | PASS | 0 violations found |
   | HC7 (dropoff window) | conditional | PASS or NOT APPLICABLE | Applicable only if the pilot dataset sets `dropoff_window` on any trip — record which |
   | HC8/HC9/HC10 (reachability) | conditional | PASS | Applicable whenever `_precompute_travel_arcs` runs, i.e. always for a nonempty schedule — record 0 violations |
   | HC13 (max ride time) | conditional | PASS or NOT APPLICABLE | Applicable only if `max_ride_minutes` is set on any pilot trip — record which |

   Not every HC needs to be *exercised at its failure boundary* by the pilot dataset itself — that
   is `test_constraints.py`'s job (evidence source 1). The pilot report's job is to prove the
   *actual end-to-end proposal* has zero violations of any applicable HC, using the real validator,
   not merely "the optimizer returned without raising."

No dataset is contorted to hit every HC's failure mode — per the brief's own instruction, that
job stays with `test_constraints.py`.

---

## 7. Exception understandability — verification approach

**A. Structural completeness (automated, this stage can fully verify):**

- Every trip in `exceptions` has >=1 `UnscheduledTripReason` with a valid
  `UnscheduledReasonCode` (already structurally guaranteed by `explain_result`'s own contract,
  but the pilot report asserts it directly against the pilot proposal).
- Every reason with a `source_violation` has a non-empty, deterministic
  `ConstraintViolation.message` (never `None`/empty for a reason that claims to have one).
- No explanation text contains a superlative or unprovable causal claim — already a settled,
  reviewed constraint from the `explanations` stage (`ASSIGNMENT_IN_MAX_COVERAGE_SCHEDULE`
  proves only schedule-count-optimality, never per-trip necessity) — the pilot report cites that
  existing guarantee rather than re-deriving it.
- Exported `exceptions.csv` rows match the in-app `UnscheduledView` data exactly (same
  `reason_code`/`fact_code`/`explanation_text` content) — a direct byte/field comparison test.

**B. Human/operator comprehension (requires an actual human, not claimed by this stage):**

- Whether the frontend's static `UNSCHEDULED_REASON_LABELS` phrasing, the raw `reason_code`
  values, and `ConstraintViolation.message` text are actually *comprehensible* to a real
  dispatcher is a judgment this document cannot make. This stage will **not** write "verified
  understandable to a dispatcher" anywhere. It will report structural completeness (A) as
  evidence *toward* understandability, explicitly labelled as automated/structural, and leave the
  human half of pilot-gate item 4 open pending real review.

---

## 8. Manual override pilot scenario

**Chosen override (Q2 — revised from the original draft's exclusion choice): a realistic
`TripPickupWindowOverride`** on one baseline-scheduled trip, shifted/tightened just enough to
meaningfully change the candidate schedule — a different assignment, changed pickup/dropoff
timing, changed lateness, or another trip's scheduled/unscheduled status flipping.
`TripDropoffWindowOverride` is the accepted fallback only if the final `pilot` dataset makes a
dropoff-window change materially more realistic or easier to prove once the dataset's actual
solved schedule is in hand. Whichever is used, the specific target trip and the exact new window
are chosen only after the baseline pilot proposal is generated and inspected — never designed
blind, and never by changing optimizer logic to force a particular outcome.

Verified directly (mirrors existing `test_overrides.py`/`test_export_router.py` assertions, no new
mechanism):

- Baseline proposal's `canonical_schedule_json`/`canonical_request_json` rows are byte-identical
  before and after the override call.
- The resulting candidate is a genuinely new `proposal_id`, `kind="simulated"`.
- `compare_proposals(baseline, candidate)` returns real, nonzero assignment/exception deltas, and
  `NOT_COMPARABLE` for SO1/SO2 objective preference (input content differs) — proven with the
  *actual* comparison response, not asserted in prose.
- The candidate has no approval by construction (`approvals` table has no row for it yet).
- Approving the baseline does **not** create any usable approval for the candidate (different
  `proposal_id`, different `proposal_fingerprint`) — direct negative test, mirrors section 9.

---

## 9. Approval gate pilot proof

Three-part proof, each already individually tested at the unit/HTTP level in the approval-workflow
and exports stages — the pilot's job is to run them **narratively in sequence** against one real
proposal chain, not to invent a new test technique:

1. `POST .../exports` on the **unapproved** baseline -> `409 PROPOSAL_NOT_APPROVED`.
2. `POST .../approve` then `POST .../exports` on the **exact same, now-approved** proposal ->
   `200`, real ZIP bytes.
3. The manual-override candidate (section 8), never itself approved -> `POST .../exports` on it
   still returns `409 PROPOSAL_NOT_APPROVED`, proving the baseline's approval did not leak to a
   derived proposal.

No automatic approval path exists anywhere in the codebase — confirmed by inspection: the only
caller of `insert_approval`/`approve_proposal` is `routers/approval.py`'s one endpoint, itself only
reachable via an explicit operator-initiated `POST`.

---

## 10. No-consequential-action proof

Static + runtime evidence, no new mechanism:

- **Static**: `test_outbound_port_no_connection.py` (already built, exports stage) proves via AST
  scan that `ApprovedScheduleWritebackPort`/`ApprovedScheduleWritebackCommand` have zero
  importers/callers outside their own definition module. Re-run as part of the pilot verification
  pass, not rewritten.
- **Inspection**: `grep -rn` across `apps/api/src/dispatch_api/` for any HTTP client call, SMTP/
  SFTP/webhook call, or subprocess/`os.system` invocation outside `production_travel/client.py`
  (the one legitimate outbound HTTP call, a **read-only** Google Routes request, never a write) —
  reported as a finding, not assumed.
- **Runtime**: the pilot E2E test (section 3) itself proves that generate/simulate/override/
  approve/export all complete using only the injected fake `TravelTimeProvider` — no real network
  call is made during the default pilot test run.

"No consequential action" is explicitly scoped to **operational mutation** (dispatch, write-back,
vendor sync) — a read-only Google Routes matrix request is travel-time lookup, not a consequential
action, and is not conflated with one anywhere in this report.

---

## 11. Live Google Routes verification plan (blocked in this environment)

Cannot be completed here — `DISPATCH_GOOGLE_ROUTES_API_KEY` is unset. Exact steps for whoever runs
this with a real key:

1. Export a real `DISPATCH_GOOGLE_ROUTES_API_KEY` (never committed, never logged — the existing
   `production_travel/config.py` already fails loudly if unset and never logs the key value).
2. `cd apps/api && uv run pytest -m live_provider -v` — the existing opt-in smoke test.
3. Additionally (new, narrow pilot-specific step): run the `pilot` dataset's `SchedulingRequest`
   through `generate_schedule()` with a real `GoogleRoutesTravelTimeProvider` instance (composed
   at the same application-startup composition root pattern already used, never inside a route
   handler) instead of the fake provider, and confirm:
   - Real HTTP requests reach Google's Compute Route Matrix endpoint (observable via the existing
     provider's own request logging/count, not by re-implementing logging).
   - No fallback/fabricated `TravelEstimate` is ever produced — any real failure surfaces as the
     existing `TravelTimeUnavailableError` -> `TRAVEL_ESTIMATE_UNAVAILABLE`, never a silently
     invented number.
   - `independent_validator.validate_schedule()` against the resulting real-provider schedule
     still reports zero violations (same report shape as section 6, run a second time with a real
     provider).
   - The provider's own `PROVIDER_VERSION`/`ROUTING_MODE` constants are reported truthfully in
     whatever log/report captures this run (never fabricated, never omitted).
   - No secret (the API key) appears in any log line, error message, or exported artifact —
     inspected directly, not assumed.
4. Record the result in `docs/PILOT_READINESS.md` as either PASS (with request/response evidence)
   or BLOCKED (with the exact missing-key reason) — never silently skipped without a record.

**If no key is available when this stage is executed, this item is reported as `BLOCKED — no
authorized API key available in this environment` in the final report, not marked complete, and
not glossed over.**

---

## 12. Browser smoke-test plan

**Recommended: yes**, a real, supervised browser click-through, mirroring the frontend stage's own
precedent (`apps/web`'s Next.js rewrite proxy verified live against a real running FastAPI
backend).

- Start `apps/api`'s FastAPI server and `apps/web`'s dev server locally, both talking to the same
  (SQLite or local PostgreSQL) database.
- Import the `pilot` dataset's CSV files through the real `ImportPanel` UI.
- Generate, inspect the schedule/unscheduled views, submit the section-8 override, observe the
  automatic comparison, approve, export, and confirm a real ZIP downloads with the expected
  contents (cross-checked against section 15).
- **Travel provider**: if a real `DISPATCH_GOOGLE_ROUTES_API_KEY` is available, prefer composing
  the real `GoogleRoutesTravelTimeProvider` for this one browser session (a genuine, valuable
  extra proof point). If not available, the browser workflow is still proven against the normal
  app stack with the existing fake/deterministic provider — **explicitly not** counted as
  satisfying pilot-gate item 7, which stays tracked and reported separately (section 11). The two
  are never conflated in the final report.
- Per this repository's own tooling convention (`gstack`'s `/browse` skill / `$B` CLI), this
  click-through would be performed via that tooling rather than ad hoc browser automation, once
  implementation is approved.

---

## 13. PostgreSQL plan

1. Run the complete existing opt-in `live_db` suite (all prior stages' tests, currently 28 tests)
   against a real temporary local PostgreSQL 17 instance — regression proof that nothing pilot
   work touches has broken anything already verified.
2. Run the section-3 end-to-end pilot workflow test **at least once** with the API's database
   session wired to that same PostgreSQL instance instead of SQLite (a `postgres_client`-style
   fixture, mirroring `tests/api/live_db/test_exports_postgres.py`'s own established pattern) —
   proving the full `scheduling_requests -> proposals -> manual_overrides -> approvals -> exports
   -> audit_events -> idempotency_records` chain is durable and correctly linked on the real
   production database engine, not just SQLite.
3. New test file: `apps/api/tests/api/live_db/test_pilot_e2e_postgres.py`, opt-in `live_db`
   marker, skips cleanly with no `DISPATCH_TEST_POSTGRES_URL` configured — same precedent as every
   other `live_db` test in this repository.

---

## 14. Idempotency/retry pilot evidence

Targeted, not exhaustive — the underlying mechanism (`claim_idempotency_key`/
`settle_idempotency_key`) already has full unit/HTTP/PostgreSQL coverage from the manual-overrides/
approval-workflow/exports stages. The pilot's job is one retry at each of the three consequential
persisted operations, within the *same* end-to-end narrative:

- Manual override: submit the section-8 override twice with the same `Idempotency-Key` -> the
  second call replays the first's response; exactly one `manual_overrides` row exists.
- Approval: submit the approval twice with the same key -> exactly one `approvals` row.
- Export: submit the export twice with the same key -> exactly one `exports` row, byte-identical
  ZIP content both times (this also re-proves the exports-stage's own timezone-normalization fix
  in a realistic pilot context, not just the exports-stage's own isolated tests).

---

## 15. Export artifact review — verification checklist

Direct inspection of the actual ZIP produced by the section-3/12 pilot run, not a fresh synthetic
example:

- **schedule.csv**: header row matches the exact approved schema (`docs/PROJECT_DECISIONS.md`'s
  "Exports" section); every assignment row present and correctly attributed; timestamps parse as
  valid ISO-8601; pickup/dropoff location data present; a targeted check that any pilot-dataset
  trip whose location label happens to start with a formula-injection-lookalike character (if any)
  is escaped correctly, or — more likely, given the dataset's synthetic labels — a direct unit
  assertion (already covered by `test_exports.py`) is cited rather than re-derived.
- **exceptions.csv**: the guaranteed overcapacity trip appears with the correct `reason_code`
  (`insufficient_wheelchair_capacity`) and non-empty `fact_code`/`explanation_text`; row content
  matches what the UI's `UnscheduledView` renders for the same trip (section 7's structural check).
- **manifest.json**: `proposal_id`/`proposal_version`/`proposal_kind`/`approval_id`/fingerprints
  all match the approved candidate exactly; `routing_snapshot_bound: false`;
  `operational_readiness: false`; `proposal_kind` truthfully reflects whether the exported proposal
  was the generated baseline or the simulated candidate.
- **Content hash**: `hashlib.sha256()` of the actually-downloaded ZIP bytes matches the persisted
  `exports.content_sha256` row exactly — direct comparison, not assumed from the exports stage's
  own prior tests alone.

---

## 16. Scale envelope

Read directly from `apps/api/tests/test_optimizer_benchmark.py` and this project's own recorded
history, not assumed:

| Tier | Trips/Pairings | Observed range (this dev machine) | Ceiling | Status |
|---|---|---|---|---|
| small | 5/2 | 0.006s-0.023s | 2.0s | Robust |
| medium | 20/4 | 0.15s-0.17s | 3.0s | Robust |
| large | 60/10 | 7.4s-8.4s baseline; **flaky in practice** | 18.0s (30.0s hang guard) | **Not reliably robust** — the manual-overrides stage's own PostgreSQL verification pass recorded two separate large-tier runs each failing a *different* check (one a timing miss, one a non-`OPTIMAL` CP-SAT status) at this same 60-trip tier, attributed to solver-timing/machine-load sensitivity, not a functional regression |

**Conservative pilot scale envelope: up to ~20-30 trips, single-digit pairing counts** — squarely
inside the proven-robust small/medium tiers. The new `pilot` dataset (section 4) is deliberately
sized at ~25 trips/6 pairings for exactly this reason. **This stage will not claim or market
100-150-trip pilot support** — that scale has never been benchmarked, let alone validated, and the
one tier that comes closest (60 trips) has documented flakiness in this environment.

---

## 17. Performance/UX — observed timings, not invented SLAs

The pilot report will record **observed** wall-clock timings for the section-3 workflow (import,
generate, simulate/override, compare, approve, export), each measured once during the actual pilot
E2E run (a simple `time.monotonic()` delta around each step, printed/logged, not a new
instrumentation framework). No SLA is asserted or enforced — the report states what was observed,
on this dataset, on this machine, once, honestly labelled as such.

---

## 18. Privacy / PII analysis

Read directly from `dispatch_api/models.py` (`Trip`, `Vehicle`, `Driver`, `Location`) — confirmed,
not assumed: the canonical domain model contains **no passenger name, phone number, medical
condition, or any other direct passenger-identifying field**. `Trip.trip_id` is an opaque string
identifier (CSV source IDs pass through directly, scoped to the import bundle only — no global
uniqueness or cross-reference claim). `Location` carries only `latitude`/`longitude`/an optional
free-text `label` (a pickup/dropoff site description, e.g. "Main Street Clinic" in
this repository's own synthetic fixtures — potentially sensitive as an *address*, though not
passenger-identifying by itself). `passenger_count`/`wheelchair_passenger_count` are integers, not
identities.

**Conclusion**: the current MVP does not model or require passenger PII. If real operator data is
ever used (pilot-gate item 1, section 5), the `Location.label` field and any CSV-source
`trip_id`/`vehicle_id`/`driver_id` values are the fields most likely to carry real-world
information (an address, a real vehicle/driver identifier) — anonymized/minimized real data is
recommended for any future real-operator pass, and no new PII field is introduced by this stage
merely for pilot realism.

---

## 19. Auth limitation — analysis against BUILD_PLAN

`actor_id` is `NULL` on every table that has it (`audit_events`, `manual_overrides`, `approvals`,
`exports`) — no authenticated caller identity exists anywhere, confirmed by direct inspection
across every stage's own closeout. BUILD_PLAN's own `access-control` stage (still `planned`, listed
*after* `pilot`) is where this is scoped to be resolved — the master checklist's "MVP pilot gate"
section does not itself list authenticated-actor-identity as a pilot-blocking item; only the
*post-MVP external agent access* section (a separate, later section) requires "authentication and
scoped authorization for external clients."

**Recommendation** (matches the brief's own expected answer, verified against BUILD_PLAN rather
than assumed): does **not** block a tightly supervised, single-operator-at-a-time pilot, where the
person clicking "Approve"/"Export" is known by direct human supervision, not by system-recorded
identity. **Does** block any claim of production-grade actor attribution or access control, and
blocks a broader multi-user pilot where the system itself would need to distinguish who did what.
This is stated as a limitation in the pilot report, not silently glossed over.

---

## 20. Routing-snapshot limitation — restated, not re-litigated

Already fully settled (`docs/PROJECT_DECISIONS.md`'s "Approval workflow" and "Exports" sections,
BUILD_PLAN's still-open routing-snapshot checklist item). The pilot stage changes nothing here: an
approved, exported proposal proves exact human approval of an exact proposal, never that routing
conditions remain current or that the proposal is execution-ready. Since this pilot's scope
includes no outbound execution/write-back (section 10), this stays a documented, explicit
limitation in the pilot report — never silently implied as resolved by the mere existence of a
successful approve/export pilot run.

---

## 21. Proposal-history/retrieval limitation — analysis

`apps/web`'s workspace is intentionally session-local (frontend stage decision, unchanged).
**Recommendation**: does not block a supervised, single-session pilot walkthrough — the entire
section-3/12 workflow happens within one continuous session, and every `proposals`/`approvals`/
`exports` row remains durably persisted server-side regardless (verifiable directly via the
database, section 13) even though no retrieval UI exists yet. It is a real operational-usability
limitation for any pilot spanning multiple sessions or requiring a dispatcher to reopen a prior
day's proposal — documented as a known limitation, not treated as a blocker, and **no history
endpoint is added in this stage** unless the actual pilot workflow proves impossible without one
(it does not, per this analysis).

---

## 22. Failure-scenario pilot checks

Each scenario below already has direct test coverage from an earlier stage — the pilot's job is a
consolidated, narratively-run pass proving the *operator-visible* behavior (safe error envelope,
no leakage, sane recovery path), not a new test technique:

| Scenario | Expected | Existing evidence |
|---|---|---|
| Invalid CSV (missing required file / malformed row) | `200` with typed `import_errors`/`row_errors`, never a raw exception | `connectors/csv` test suite (csv-import stage) |
| Unschedulable trip | Present in `exceptions` with a deterministic reason, never silently dropped | `impossible`/`wheelchair_heavy` datasets, `test_explanations.py` |
| Stale proposal fingerprint (approve or export) | `409 PROPOSAL_FINGERPRINT_MISMATCH`/`INPUT_FINGERPRINT_MISMATCH` | `test_approval_router.py`, `test_export_router.py` |
| Approval missing before export | `409 PROPOSAL_NOT_APPROVED` | `test_export_router.py` |
| Provider unavailable/error | `TravelTimeUnavailableError` -> `TRAVEL_ESTIMATE_UNAVAILABLE`, never a fabricated estimate | `test_travel.py`, `test_production_travel.py` |
| Malformed override command | `422 OVERRIDE_INVALID`/`OVERRIDE_UNSUPPORTED`/`OVERRIDE_TARGET_NOT_FOUND` | `test_overrides.py`, `test_overrides_router.py` |

Pilot-specific new check: for each scenario, confirm the HTTP response body is the existing typed
JSON error envelope (`code`/`message`/`correlation_id`, no stack trace, no SQL text, no vendor
payload) and, where applicable, that a corrected retry succeeds cleanly — a consolidated assertion
sweep, not 6 new independent test suites.

---

## 23. Pilot readiness report — format

New file: **`docs/PILOT_READINESS.md`**. Structure:

```markdown
# Dispatch Systems — Pilot Readiness Report

## Run metadata
- Tested commit: <sha>
- Date: <date>
- Environment: <local machine, OS, Python/Node versions>
- Database: SQLite / PostgreSQL <version>
- Dataset: `pilot` (synthetic, see sample-data/pilot/README.md) -- <trip/pairing counts>

## Workflow steps (section 3)
| Step | Result | Evidence |
|---|---|---|
| CSV import | PASS | ... |
| ... | ... | ... |

## Hard-constraint evidence (section 6)
| HC | Result | Evidence |
|---|---|---|
| HC1 | PASS | ... |
...

## Exception understandability (section 7)
- Structural completeness: PASS / PASS WITH LIMITATION / BLOCKED
- Human/operator comprehension: NOT RUN -- requires real dispatcher review (see section 5/7)

## Manual override / comparison (section 8)
## Approval gate (section 9)
## No-consequential-action proof (section 10)
## Live Google Routes verification (section 11)
- Result: PASS / BLOCKED -- <exact reason>

## Browser smoke test (section 12)
## PostgreSQL (section 13)
## Idempotency/retry (section 14)
## Export artifact review (section 15)
## Scale envelope (section 16)
## Observed performance (section 17)
## Privacy/PII (section 18)
## Known limitations (auth, routing snapshot, proposal history -- sections 19-21)
## Failure-scenario checks (section 22)

## Overall readiness classification
<A. READY FOR SUPERVISED PILOT | B. CONDITIONALLY READY -- external verification remaining |
C. NOT READY -- product defect: ...>
```

Every row uses exactly one of: **PASS**, **PASS WITH LIMITATION**, **BLOCKED**, **NOT RUN** — no
"looks good," no unqualified checkmarks.

---

## 24. Readiness classification rules

Per-item results use exactly one of: `PASS`, `PASS WITH LIMITATION`, `BLOCKED`, `NOT RUN`. Exactly
one overall classification is chosen from:

1. **READY FOR SUPERVISED PILOT** — used only if *every* pilot-gate prerequisite required before a
   pilot can start is genuinely satisfied, with no explicit external dependency still open.
2. **CONDITIONALLY READY FOR SUPERVISED PILOT — EXTERNAL VALIDATION REMAINING** — used if all
   software/local verification passes but one or more explicit external/operator checks remain
   (real operator data/dispatcher review, human comprehension review, live Google Routes). This is
   the tier SUPERVISED PILOT READINESS (section 2) actually describes.
3. **NOT READY — PRODUCT DEFECT** — used only if a genuine product correctness/safety defect
   blocks the workflow (section 25's bug policy). External dependencies are never classified this
   way.

Given this environment has no live Google Routes key and no real operator/dispatcher, **the
expected outcome if every locally-runnable check passes is classification 2: CONDITIONALLY READY
FOR SUPERVISED PILOT — EXTERNAL VALIDATION REMAINING**, with pilot-gate items 1 and 7 (and the
human half of item 4) explicitly reported as the exact remaining blockers to classification 1 and
to FULL MVP PILOT GATE COMPLETE (section 2). This is **not** a full BUILD_PLAN stage closeout —
the `pilot` stage itself stays open while those items remain (section 27).

---

## 25. Bug policy

If verification finds a genuine product defect: stop the affected check, fix only the smallest
change that resolves it, add a regression test, re-run only the affected evidence (not a full
re-verification sweep unless the fix's blast radius requires it), and record the fix honestly in
the pilot report (what broke, what changed, why it's not a broader regression) — mirroring this
project's own established pattern from every prior stage's closeout (e.g. the exports stage's
timezone-normalization fix). If verification surfaces a **new requirement** (not a bug — a
genuinely missing capability), it is reported for approval before any implementation, unless it is
strictly necessary to satisfy an already-approved pilot-gate criterion.

---

## 26. No new product scope — explicit reaffirmation

This stage does **not** add: proposal history/retrieval, authentication, routing snapshots,
write-back, new optimizer constraints, vendor-specific integrations, background jobs, PDF/XLSX
export, or user management. The only new artifacts this spec proposes are: one representative
dataset (`sample_data/pilot.py`), one end-to-end test file (backend + one opt-in PostgreSQL
variant), and one report document (`docs/PILOT_READINESS.md`). Anything else that verification
reveals is a genuine requirement gets reported, not built, unless it is the smallest possible fix
to a found defect (section 25).

---

## 27. File-by-file plan (once approved)

- `apps/api/sample_data/pilot.py` (new) — the representative dataset builder.
- `sample-data/pilot/README.md` (new) — repository-level identity + measured-outcome doc, mirrors
  the other four datasets' existing READMEs exactly.
- `apps/api/tests/test_sample_data.py` — extend with `pilot`'s own determinism/expectation tests
  (mirrors the existing per-dataset test pattern for `tiny`/`normal`/`wheelchair_heavy`/
  `impossible`).
- `apps/api/tests/api/test_pilot_e2e.py` (new) — the section-3 end-to-end workflow test (SQLite).
- `apps/api/tests/api/live_db/test_pilot_e2e_postgres.py` (new, opt-in `live_db`) — the same
  workflow against real PostgreSQL (section 13).
- `docs/PILOT_READINESS.md` (new) — the report artifact (section 23), populated after running the
  above.
- `docs/specs/pilot-readiness.md` — this spec, revised per approval.

No existing production source file is expected to change unless verification finds a genuine
defect (section 25), in which case the smallest fix plus its regression test are added to this
same list before implementation, reported first if not already covered by an approved pilot-gate
criterion.

---

## 28. Allowed paths

```text
apps/api/sample_data/pilot.py
sample-data/pilot/README.md
apps/api/tests/test_sample_data.py
apps/api/tests/api/test_pilot_e2e.py
apps/api/tests/api/live_db/test_pilot_e2e_postgres.py
docs/PILOT_READINESS.md
docs/specs/pilot-readiness.md
```

Plus, only if a genuine defect is found during verification (section 25): the smallest production
file(s) needed to fix it, plus their regression test(s) — reported before being added to this list
if not already covered by an approved pilot-gate criterion.

No file outside this list is touched. No change to `optimizer.py`, `constraints.py`,
`independent_validator.py`, `explanations.py`, any `services/` module, any existing migration, or
any existing router, unless section 25's bug-policy exception applies.

---

## 29. Verification commands

```bash
cd apps/api && uv run ruff format --check .
cd apps/api && uv run ruff check .
cd apps/api && uv run mypy
cd apps/api && uv run pytest
cd apps/api && uv run pytest -m benchmark            # confirm small/medium tiers still robust
cd apps/api && DISPATCH_TEST_POSTGRES_URL=... uv run pytest -m live_db
cd apps/api && DISPATCH_GOOGLE_ROUTES_API_KEY=... uv run pytest -m live_provider   # if a key exists
cd apps/web && pnpm test
cd apps/web && pnpm lint
cd apps/web && pnpm exec tsc --noEmit
cd apps/web && pnpm build
```

---

## Open questions requiring approval

- **Q1 — Confirm the `pilot` dataset design** (section 4): ~25 trips/6 pairings, one guaranteed
  wheelchair-overcapacity exception, one `return_trip_id` pair, morning/afternoon demand bands
  reused from `normal`. Confirm this composition, or adjust before it's built.
- **Q2 — Confirm the chosen manual-override scenario** (section 8): `TripExclusionOverride` on the
  return-trip pair's return leg. Confirm, or choose a different override type (e.g. a pickup-window
  change) if exclusion's interaction with the `return_trip_id` IV5 guarantee is not the scenario
  you want exercised.
- **Q3 — Confirm the browser smoke-test plan is in scope for this stage** (section 12), and that it
  should go through `gstack`'s `/browse` tooling per this repository's own established convention,
  rather than being skipped or done ad hoc.
- **Q4 — Confirm the expected readiness classification framing** (section 24): that "READY FOR
  SUPERVISED PILOT (deterministic provider) with items 1/7/4-human explicitly open" is the correct
  target outcome given this environment's real constraints (no API key, no real operator), rather
  than treating those as hard blockers to any positive classification at all.
- **Q5 — Confirm no additional pilot-gate items exist beyond the 7 read directly from
  `docs/BUILD_PLAN.md`'s `### MVP pilot gate` section** (section 1) — this spec treats that section
  as the sole authority, per the brief's own instruction, and does not infer additional gates from
  prose elsewhere in BUILD_PLAN.
