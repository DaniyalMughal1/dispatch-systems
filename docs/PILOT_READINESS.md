# Dispatch Systems — Pilot Readiness Report

Verification pass for `docs/specs/pilot-readiness.md`. This is a **readiness/verification**
report, not a product announcement. Every result below uses exactly one of: `PASS`,
`PASS WITH LIMITATION`, `BLOCKED`, `NOT RUN`. External-dependency items are never marked `PASS`
when they were not performed.

## Run metadata

- **Tested commit**: `7f4033e` (test(pilot): add representative pilot dataset and E2E
  verification tests), on top of `3a23778` (exports stage closeout).
- **Date**: 2026-08-31.
- **Environment**: local development machine, macOS (Darwin), Python 3.12.14, Node v24.16.0,
  `uv`-managed virtualenv, `pnpm` via `npx`.
- **Database**: SQLite (default test suite) and a real temporary local PostgreSQL 17 instance
  (`initdb`/`pg_ctl`, torn down after verification, never committed to the repository).

## Readiness terminology (see `docs/specs/pilot-readiness.md` section 2)

- **TECHNICAL PILOT READINESS** — provable entirely locally.
- **SUPERVISED PILOT READINESS** — may be classified conditionally while explicit external
  dependencies remain open.
- **FULL MVP PILOT GATE COMPLETE** — requires every literal BUILD_PLAN pilot-gate item satisfied.

## Representative dataset

`sample_data.pilot` (`apps/api/sample_data/pilot.py`, `sample-data/pilot/README.md`) — **SYNTHETIC
ENGINEERING DATA, not real operator data.** 23 trips, 6 pairings (4 AMBULATORY, 2 WHEELCHAIR),
inside the already-validated "medium" benchmark tier. Composition: 20 realistic demand-band
trips (reusing `normal.py`'s proven pattern), 1 legitimate `return_trip_id` pair, 1 guaranteed
non-adversarial wheelchair-overcapacity unscheduled trip. Every trip is valid canonical input —
no artificially invalid data was constructed to force an exception.

**Measured outcome** (not assumed): 22/23 trips scheduled, 1 unscheduled
(`pilot-trip-wc-overcapacity`), zero appointment lateness observed among scheduled trips (every
`APPOINTMENT_LATENESS` fact present was `lateness_seconds == 0` — the fleet is comfortably
provisioned enough at this seed that no scheduled trip lands late; this is reported honestly, not
forced either way, per the approved decision). Solve time: ~0.28s.

**Result: PASS.**

## Workflow — step-by-step results

Backend workflow proven end to end via `apps/api/tests/api/test_pilot_e2e.py`
(`test_pilot_end_to_end_workflow`), against the real HTTP API and a real (SQLite, then separately
PostgreSQL) database — never bypassing persistence with manually constructed rows.

| Step | Result | Evidence |
|---|---|---|
| CSV import | PASS | Real connector import (`export_pilot_csv.py`-generated bundle) verified both via direct connector call (23 trips/6 vehicles/6 pairings) and via a real browser upload (see "Browser smoke evidence" below) |
| Canonical validation | PASS | Structural to `generate_schedule()` — a `201` is impossible otherwise |
| Schedule generation | PASS | `201`, 22 scheduled / 1 unscheduled, matches measured dataset outcome exactly |
| Independent validation | PASS | `validate_schedule()` called explicitly against the generated proposal: `valid=True`, 0 violations (see HC1-13 table below) |
| Explanations | PASS | Every scheduled trip has facts; the unscheduled trip has deterministic reason codes with non-empty, deterministic `message` text |
| Scheduled assignments | PASS | 22/22 assignments present and explained |
| Unscheduled exception(s) | PASS | `pilot-trip-wc-overcapacity`, `INSUFFICIENT_WHEELCHAIR_CAPACITY` present among its reasons |
| Manual override | PASS | `TripPickupWindowOverride` on `pilot-trip-9`, observable timing change confirmed (see below) |
| Simulation | PASS | Candidate is `kind="simulated"`, distinct `proposal_id` |
| Comparison | PASS | Real factual deltas returned; `preference: "not_comparable"` (input fingerprint differs) |
| Candidate approval | PASS | `201`, idempotent retry replays the same `approval_id`, exactly 1 `approvals` row |
| Export | PASS | `200`, ZIP bytes; unapproved baseline still rejected (`409 PROPOSAL_NOT_APPROVED`) throughout |
| Export content verification | PASS | See "Export artifact evidence" below |
| Persistence/audit continuity | PASS | See "PostgreSQL evidence" / continuity assertions below |
| Retry/idempotency | PASS | See "Idempotency/retry evidence" below |

## HC1-HC13 evidence

Per `validate_schedule()` called directly against the pilot dataset's real generated proposal
(`apps/api/tests/test_sample_data.py::test_pilot_independent_validator_reports_zero_violations`),
plus the pre-existing dedicated per-HC tests in `apps/api/tests/test_constraints.py` for the two
constraints this one dataset does not exercise.

| HC | Result | Evidence |
|---|---|---|
| HC1 (seat capacity) | PASS | 0 violations on the pilot proposal |
| HC2 (wheelchair capacity) | PASS | 0 violations; the overcapacity trip is correctly unscheduled, not incorrectly scheduled |
| HC3 (vehicle type compatible) | PASS | 0 violations |
| HC4 (driver-vehicle qualification) | PASS | 0 violations |
| HC5 (trip-driver qualification) | PASS | 0 violations |
| HC6 (pickup window) | PASS | 0 violations |
| HC7 (dropoff window) | NOT APPLICABLE | No pilot trip sets `dropoff_window` — evidence instead from `test_constraints.py`'s dedicated HC7 valid/invalid cases |
| HC8 (start-of-day reachable) | PASS | 0 violations |
| HC9 (inter-trip reachable) | PASS | 0 violations (most pairings serve multiple trips) |
| HC10 (end-of-day reachable) | PASS | 0 violations; every pilot pairing sets `end_location` |
| HC11 (resource window) | PASS | 0 violations |
| HC12 (travel duration consistent) | PASS | 0 violations |
| HC13 (max ride time) | NOT APPLICABLE | No pilot trip sets `max_ride_minutes` — evidence instead from `test_constraints.py`'s dedicated HC13 valid/invalid cases |

**The crucial pilot requirement — zero independent-validator violations on the final schedule —
is PASS**, proven by the real validator, not inferred from optimizer success alone.

## Exception evidence

- **A. Structural completeness — PASS.** Every unscheduled trip (`pilot-trip-wc-overcapacity`) has
  deterministic `UnscheduledReasonCode`s and structured facts; `INSUFFICIENT_WHEELCHAIR_CAPACITY`
  is present (checked against every pairing, correctly co-occurring with
  `NO_COMPATIBLE_VEHICLE`/`TRIP_QUALIFICATION_UNMET` against the AMBULATORY pairings — honest
  multi-cause reporting, same pattern `impossible.py` already documents). Every reason with a
  `source_violation` has non-empty, deterministic `message` text. Exported `exceptions.csv` rows
  match the persisted proposal exactly (verified byte-for-byte in the E2E test).
- **B. Human/operator comprehension — NOT RUN.** Requires an actual dispatcher/operator review.
  Not available in this environment. This pilot-gate item (BUILD_PLAN item 4's human half) stays
  open.

## Manual-override evidence

`TripPickupWindowOverride` on `pilot-trip-9` (baseline pickup ~08:50, shifted to a new window
2026-03-05T12:00–12:30Z). Result: **PASS**.

- Baseline proposal's canonical schedule data is byte-identical before and after the override
  (direct DB comparison, not inferred).
- The candidate is a genuinely new, distinct `proposal_id`, `kind="simulated"`.
- `pilot-trip-9`'s scheduled pickup time observably changed between baseline and candidate.
- `compare_proposals` returns real, non-fabricated metric/assignment/exception deltas.
- Objective (SO1/SO2) preference is correctly `not_comparable` (input fingerprint changed) —
  comparison semantics were not weakened to produce a more favorable result.
- The candidate has no approval by construction; approving the baseline never created a usable
  approval for the candidate (verified as a direct negative case in the same test run — see
  "Approval/export gate evidence").

## Approval/export gate evidence

**Result: PASS.**

- Export of the **unapproved baseline** → `409 PROPOSAL_NOT_APPROVED` (checked both before and
  after the candidate's own approval, proving approval never leaks across proposals).
- Export of the **approved candidate** → `200`, real ZIP bytes.
- `ApprovedScheduleWritebackPort`/`ApprovedScheduleWritebackCommand`
  (`dispatch_api/connectors/outbound.py`) have **zero concrete implementations and zero
  production callers**, proven by the existing static AST tripwire
  (`test_outbound_port_no_connection.py`), re-run as part of this verification pass — not
  re-derived by a new mechanism.
- `grep -rn` across `apps/api/src/dispatch_api/` found the one legitimate outbound HTTP call
  (`production_travel/client.py`, a read-only Google Routes matrix request) and no other
  HTTP/SMTP/SFTP/webhook/subprocess call anywhere in the deterministic core or application
  services. No vendor mutation occurs. Google Routes reads are not write-back — the current
  workflow ends at **approved export**, nothing further.

## PostgreSQL continuity

**Result: PASS.** Full opt-in `live_db` suite: **29/29 passed** (28 pre-existing + 1 new pilot
continuity test) against a real temporary local PostgreSQL 17 instance.
`test_pilot_workflow_persistence_continuity_on_postgres`
(`apps/api/tests/api/live_db/test_pilot_e2e_postgres.py`) proves, through the real HTTP API and
real repository code (never manually constructed rows):

```text
SchedulingRequest -> proposal (x2: baseline + candidate) -> manual_overrides (1 row,
correctly linking baseline -> candidate) -> approvals (1 row, on the candidate only) ->
exports (1 row, correct content_sha256, correct approval_id) -> audit_events
(proposal_approved + schedule_exported present) -> idempotency_records (all 3 keys settled)
```

No orphaned rows, no bypassed persistence.

## Idempotency/retry evidence

**Result: PASS.** One retry exercised at each consequential persisted operation, within the same
end-to-end narrative (not re-deriving the exhaustive per-endpoint coverage already proven in the
manual-overrides/approval-workflow/exports stages' own test suites):

- **Manual override**: same `Idempotency-Key` retried → replays the same candidate `proposal_id`;
  exactly 1 `manual_overrides` row.
- **Approval**: same key retried → replays the same `approval_id`; exactly 1 `approvals` row.
- **Export**: same key retried → byte-identical ZIP bytes; exactly 1 `exports` row; exactly 1
  `schedule_exported` success audit event (proving the exports stage's own timezone-normalization
  determinism fix holds in a realistic pilot context, not just its own isolated tests).

## Export artifact evidence

**Result: PASS.** ZIP bytes from the E2E test's actual export call were unzipped and inspected
directly (`test_pilot_end_to_end_workflow`):

- `schedule.csv`: exact approved header row; row count matches the candidate's 22 assignments
  exactly; negative longitude values remain numeric (never formula-injection-escaped, confirmed
  no cell starts with a stray `'`).
- `exceptions.csv`: exact approved header row; `pilot-trip-wc-overcapacity` present with its
  reason/fact data intact.
- `manifest.json`: `proposal_id`/`approval_id` match the approved candidate exactly;
  `proposal_kind: "simulated"` (truthful — the exported artifact was the override candidate, not
  the generated baseline); `routing_snapshot_bound: false`; `operational_readiness: false`; a
  routing-readiness caveat is present.
- **SHA-256 check**: `hashlib.sha256(actual ZIP bytes)` matches the persisted
  `exports.content_sha256` row exactly, on both SQLite and PostgreSQL.

## Browser smoke evidence

**Result: PARTIAL / BLOCKED BY LIVE PROVIDER CREDENTIAL.** Real browser tooling (`gstack`'s
`browse` skill, headless Chromium) was available and connected — this is not a "tooling
unavailable" `NOT RUN`. A real
local session was run: `apps/web` (Next.js) on port 3123, proxying to a real FastAPI backend on
port 8123 (fresh SQLite database, fully migrated).

- **Steps 1-2 (load UI, import the pilot CSV bundle through the real upload inputs): PASS.**
  Screenshot evidence: "Import successful. Import ID 83114551…, Files 5, Accepted rows 42"
  (23 trips + 6 vehicles + 6 drivers + 6 pairings + 1 metadata row = 42, exactly matching the
  dataset).
- **Step 3 onward (Generate Schedule): BLOCKED.** The production app's composition root
  (`dispatch_api/api/dependencies.py`) constructs the real `GoogleRoutesTravelTimeProvider`
  unconditionally and by design never falls back to a fake/silent provider — it raised
  `MissingApiKeyError` because no `DISPATCH_GOOGLE_ROUTES_API_KEY` is configured in this
  environment. The UI correctly rendered a safe, generic error ("an unexpected error occurred")
  with **no stack trace or secret exposed to the browser** — itself useful evidence for the
  safe-error-envelope requirement (section 22). This is the *same* missing credential already
  tracked as pilot-gate item 7, now confirmed to also block any *live-browser* session past CSV
  import — a real, previously-unstated coupling between items 6 and 7 worth recording.
- No product code was changed to work around this (per the approved instruction not to build
  around missing browser/credential availability). The remainder of the target 12-step browser
  workflow was **not completed** for this reason.
- **Strongest available substitute evidence** (does not convert this to PASS, cited only as
  supporting evidence per the approved fallback): the full backend E2E integration test
  (real HTTP API, real database) proves every step past generation; `apps/web`'s own
  `Workspace.test.tsx` integration test suite (React Testing Library, 52/52 passing) exercises
  the identical UI flow — import, generate, inspect, simulate/override, compare, approve,
  export-triggers-download — against a fake/deterministic provider.

## Google Routes status

**Result (superseded — see "Live Google Routes attempt (2026-09-01)" below, which records both a
Google Cloud configuration block and, once cleared, a product defect, and then "Live Google
Routes verification (2026-09-04)", which records the PASS): BLOCKED — external
credential unavailable.** `DISPATCH_GOOGLE_ROUTES_API_KEY` is not
set in this environment (confirmed via direct inspection, not assumed). No fake/mocked live-
provider verification was run in its place. Future procedure when a key becomes available (see
`docs/specs/pilot-readiness.md` section 11 for the full 4-step procedure): run
`uv run pytest -m live_provider`, then run the `pilot` dataset through `generate_schedule()` with
a real `GoogleRoutesTravelTimeProvider`, confirming a real Compute Route Matrix request, no
fallback/fabricated `TravelEstimate`, `validate_schedule()` still reports zero violations, the
provider's `PROVIDER_VERSION`/`ROUTING_MODE` are reported truthfully, and no key appears in any
log/error/artifact. The key must never be committed or stored in this repository.

## Live Google Routes attempt (2026-09-01)

Two attempts were made on 2026-09-01, in sequence. The first was blocked by Google Cloud
configuration; after that was corrected, the second reached the live API and surfaced a **product
defect**. Pilot-gate item 7 therefore remains `[ ]`.

### Attempt 1 — BLOCKED (Google Cloud configuration)

`403 PERMISSION_DENIED`, `reason: SERVICE_DISABLED`, `service: routes.googleapis.com` — the Routes
API was not enabled on the credential's Google Cloud project. Not a rejected key, not a product
defect. Recorded here because section 11 step 4 requires the attempt be recorded either way.

### Attempt 2 — smoke test PASS, pilot dataset run FAILED on a product defect

Environment: 2026-09-01, working tree at `182b8a2`, macOS, Python 3.12.14. Routes API enabled on
the same project; key restricted to Routes API. `DISPATCH_GOOGLE_ROUTES_API_KEY` confirmed present
by existence check only — never printed, logged, or written to any file.

| Section 11 step | Result |
|---|---|
| 2 — `pytest -m live_provider` (minimum 1x1 request) | **PASS** |
| 3 — `pilot` dataset through the real provider | **FAILED — product defect (see below)** |
| 3 — `validate_schedule()` zero violations | **PASS** (`valid=True`, 0 violations) |
| 3 — no fabricated `TravelEstimate` on failure | **PASS** |
| 3 — `PROVIDER_VERSION`/`ROUTING_MODE` truthful | **PASS** (`google-routes-v1` / `TRAFFIC_UNAWARE`) |
| 3 — no secret in any log/error/artifact | **PASS** |
| 4 (browser workflow) | **NOT RUN** — deliberately not attempted; see "Why the remaining steps were not run" |

**Measured live outcome**: 18 scheduled / 5 unscheduled, against the **22 scheduled / 1
unscheduled** recorded for the same dataset under the fake provider. 48 real Compute Route Matrix
requests, 534 billable elements, of which 21 cells returned `ROUTE_NOT_FOUND`.

### Product defect found: identity-pair responses fail to parse

**This is a genuine product defect, not a vendor or configuration problem.** It is invisible to
every existing test because the fake haversine provider computes a self-pair distance of `0`
without complaint, and the mocked-transport tests never encode the real vendor's zero-value
omission behaviour.

Google's Compute Route Matrix serialises proto3 JSON, which **omits zero-valued fields**. For an
identity pair (origin == destination) it returns:

```json
{"originIndex":0,"destinationIndex":0,"status":{},"duration":"0s","condition":"ROUTE_EXISTS"}
```

`distanceMeters` is absent. `client.py`'s `_parse_response` reads `raw_element["distanceMeters"]`
directly, raising `KeyError` -> `MalformedResponseError`. Verified against the exact captured
vendor payload: the parser raises `KeyError: 'distanceMeters'` on that element, and parses the
same payload cleanly once the identity row is removed.

**Blast radius is larger than one arc.** `provider._fetch_and_cache_chunk` catches
`MalformedResponseError` and calls `_negative_cache_all(origin, destinations, ...)`, so a single
unparseable identity cell negative-caches **every destination for that origin** — up to
`MAX_ELEMENTS_PER_REQUEST` (625) arcs lost per poisoned chunk.

**Operational significance**: identity pairs arise from the most ordinary pattern in
non-emergency medical transport — a round trip whose return leg begins where the outbound leg
ended. The optimizer's between-arc enumeration adds `(trip_a.dropoff, trip_b.pickup)`, which for a
round trip is exactly `(clinic, clinic)`. Both pilot return-trip legs
(`pilot-trip-return-outbound`, `pilot-trip-return-leg`) were dropped for this reason, with the
honest but misleading operator-facing message `malformed response: could not parse response:
'distanceMeters'`. A real operator dataset would hit this on essentially every round trip.

**Not fixed in this pass**, per the standing instruction to report the sanitized error before
changing any product code. The apparent fix is one line (tolerate an absent zero-valued
`distanceMeters`), but it needs its own change, a regression test encoding the real vendor payload
shape above, and a review of whether chunk-wide negative caching is the right failure granularity.

### Correctly-behaving results worth recording

- **`ROUTE_NOT_FOUND` handling — PASS.** One synthetic coordinate, `Pilot Pickup 4 (fictional)` at
  `43.5825, -79.3031`, lies in Lake Ontario, south of the Toronto shoreline, and is genuinely
  unroutable. A 1xN probe from Union Station confirmed **49 of 50** distinct pilot locations are
  routable and only this one is not. The system dropped `pilot-trip-4` with the accurate reason
  `ROUTE_NOT_FOUND`. This is a **dataset** flaw (randomly generated coordinates were never checked
  against real road geometry), not a product flaw.
- **No fabrication — PASS.** Across every real vendor failure the provider raised
  `TravelTimeUnavailableError` and produced no fallback or invented `TravelEstimate`.
- **Independent validation — PASS.** `validate_schedule()` reported `valid=True`, 0 violations
  against the real-provider schedule. The core pilot requirement holds under live routing.
- **Determinism — PASS within a provider instance, UNVERIFIED across processes.** Three
  consecutive runs on one cached provider returned identical results (runs 2 and 3 consumed 0 new
  elements). However, two separate fresh-process runs returned **17/6** and **18/5** respectively.
  That cross-process variance is consistent with chunk-poisoning granularity interacting with
  chunk composition, but it was **not** isolated to a proven cause and must not be reported as
  understood.

### Secret handling

**PASS.** The key appears only in the `X-Goog-Api-Key` request header. Every diagnostic script
scrubbed it from all output and asserted its absence before writing. Confirmed by direct search
that the key value appears in neither the git diff nor anywhere in the working tree. All
diagnostic scripts were written to a scratchpad outside the repository.

### Why the remaining steps were not run

The browser workflow (import -> generate -> inspect -> override -> compare -> approve -> export)
and the manifest check were **not** attempted. Running them would have exercised the same defective
parse path and produced an export whose unscheduled set is contaminated by the identity-pair bug —
misleading evidence, at additional API cost. Pilot-gate item 7 is **not** marked complete.

### Exact remaining actions to close pilot-gate item 7

1. Fix the identity-pair parse defect in `production_travel/client.py`, with a regression test
   encoding the real vendor payload shape recorded above.
2. Decide whether `_negative_cache_all` should poison a whole chunk on a single malformed cell.
3. Correct `Pilot Pickup 4`'s coordinate in `sample_data/pilot.py` so the synthetic dataset is
   routable against real road geometry, and re-baseline the documented 22/1 outcome — the
   fake-provider figure does not survive contact with real routing.
4. Isolate the cross-process 17/6 vs 18/5 variance to a proven cause.
5. Re-run section 11 steps 2 and 3, then the browser workflow.

### Follow-up (2026-09-04) — product-side actions closed, live re-run still pending

Working tree at `511a27e` plus the fixes below. `DISPATCH_GOOGLE_ROUTES_API_KEY` is **not** set in
this environment (existence check only, never printed), so nothing in this table is a live result.

| Remaining action | Status |
|---|---|
| 1. Identity-pair parse defect | **FIXED** (`9e3703f`). An absent `distanceMeters` on a `ROUTE_EXISTS` element parses as exactly zero (proto3 zero-value omission); an absent `duration`, or a present-but-wrong-typed `distanceMeters`, stays malformed. Regression tests encode the captured vendor payload verbatim. |
| 2. Chunk-wide negative caching on one malformed cell | **DECIDED and FIXED** (`9e3703f`). Failure granularity follows element identity: an element whose pair is known degrades only that pair; a response whose elements cannot be associated with pairs still fails whole. Regression-tested. |
| 3. Unroutable `Pilot Pickup 4` coordinate | **FIXED** (`511a27e`). The point, in Lake Ontario, was replaced by a road-accessible point inside the same generation box; the RNG stream is unchanged and every other dataset value is byte-identical. The fake-provider outcome is unchanged at 22/1. **The live re-baseline has not been run** — the 18/5 figure recorded above predates all of these fixes and must not be cited as the current live outcome. |
| 4. Cross-process 17/6 vs 18/5 variance | **ISOLATED to a proven cause, and FIXED.** `optimizer._enumerate_travel_pairs` returns a `set`, and `Location` is a frozen dataclass whose hash covers its `str` label, so set iteration order — and therefore which pairs shared one matrix request — changed with each process's hash seed. Demonstrated directly on the pilot input, not inferred: `PYTHONHASHSEED=1` and `PYTHONHASHSEED=2` produced different origin orders and different per-origin destination orders for the same 805 pairs. Under the pre-fix chunk-wide negative caching, which valid pairs were poisoned alongside an identity cell therefore differed per process. `prefetch()` now sorts pairs by their own coordinates before grouping (`production_travel/provider.py`, `_canonical_pair_order`), so the request sequence is a function of the pair set alone; `test_prefetch_request_sequence_is_independent_of_pair_iteration_order` fails against the previous code and passes now. Schedule output for a fully successful run is unchanged (cache lookups do not depend on request order); partial-failure outcomes and the billed request sequence are now reproducible. |
| 5. Re-run section 11 steps 2–3, then the browser workflow | **NOT RUN — BLOCKED, no key in this environment.** Still required before item 7 can be marked complete. The exact command now exists and is documented in `docs/SHADOW_PILOT.md` ("Live Google Routes verification"): `uv run pytest tests/test_pilot_live_provider.py -v -m live_provider -s`, which runs the `pilot` dataset through the real product path with the real provider in this process and in a fresh child process and asserts a valid schedule, matching proposal fingerprints, truthful provider provenance, and no key material in any artifact. Expected on re-run against the fixed code: both identity pairs resolve, `Pilot Pickup 4` routes, and both processes return the same scheduled/unscheduled split. That split becomes the dataset's live baseline; it is not predicted here. |

### Shadow-pilot readiness pass (2026-09-04) — one product defect found and fixed

Probing pilot-shaped inputs at 30-50 trips (to size a realistic rehearsal day) found that on 4 of
5 larger variants the optimizer returned one assignment whose `scheduled_dropoff_time` preceded its
`scheduled_pickup_time` by 24 seconds. The independent validator rejected it
(`INVALID_ASSIGNMENT_TIMING`), so `generate_schedule()` failed loud (`SCHEDULE_VALIDATION_FAILED`,
HTTP 500) on valid input; no invalid schedule ever reached a caller. Cause: `dropoff_time`'s
domain is the HC12 band `[nominal - 60s, nominal + 60s]`, and when dwell + travel for a trip's own
leg is shorter than 60s (a ~400 m hop; a real routing provider returns similarly short legs for
near-identical stops) the band's lower edge lies before the pickup, which SO2 then selects.
**FIXED**: the validator's existing invariant (a dropoff never precedes its pickup) is transcribed
into the model as a lower bound; HC7/HC12 semantics, SO1/SO2, and every other constraint are
unchanged, the `pilot` dataset still measures 22/1, and the regression test fails against the
previous code. After the fix every probed size validates (23/6 0.14s, 30/7 0.5s, 40/8 1.8s,
45/10 2.7s, 50/10 3.5-4.7s, all `valid=True`).

The same pass added the `shadow` dataset (42 trips / 8 pairings, mixed shifts, wheelchair dwell
time, HC7/HC13 fields, tight appointments, three constructed unschedulable trips; measured 39/3,
~1.5s) and the shadow-pilot runner (`apps/api/shadow_pilot/`, `docs/SHADOW_PILOT.md`), which runs
a CSV bundle through the real product path in-process and reports counts, reasons, independent
validation, SO1/SO2 metrics, loaded/deadhead travel, fingerprints, and in-process plus
fresh-process reproducibility. Measured on `shadow` with the synthetic provider: 39/42 assigned,
validator valid, both reproducibility checks identical, ~7s wall clock including the child process.
None of this is live-provider or operator evidence; items 1, 4, and 7 remain exactly as recorded.

### Live Google Routes verification (2026-09-04) — PASS, pilot-gate item 7 closed

Section 11 steps 2 and 3 re-run against the fixed code, at `0f4f0f9` (clean working tree), on
2026-09-04 local time (run timestamps 2026-09-05T03:27:26Z to 03:27:35Z). The credential was
present in the shell environment only (existence check; never printed, logged, passed in argv,
or written to any file) and the Routes API was enabled on its project. Nothing in the product,
the tests, or the dataset was changed to obtain this result.

| Section 11 step | Result |
|---|---|
| 2 — `uv run pytest tests/test_production_travel_live.py -v -m live_provider` (1x1 smoke) | **PASS** (1 passed, 0.25s) |
| 3 — `uv run pytest tests/test_pilot_live_provider.py -v -m live_provider -s` (`pilot` dataset through the runner, `--provider google --fresh-process`) | **PASS** (1 passed, 10.59s; runner outcome `ok`) |
| 3 — real Compute Route Matrix requests reach Google | **PASS** — every leg of every assigned sequence was estimated by the real provider (48 legs, 0 `unavailable_legs`); no fallback path exists and none ran |
| 3 — no fabricated `TravelEstimate` | **PASS** — zero `travel_estimate_unavailable` reasons; every pilot location, including the corrected `Pilot Pickup 4`, routed |
| 3 — `validate_schedule()` zero violations against real routing | **PASS** (`valid=True`, 0 violations, re-run on the proposal reloaded from the database) |
| 3 — `PROVIDER_VERSION`/`ROUTING_MODE` truthful | **PASS** (`google-routes` / `google-routes-v1` / `TRAFFIC_UNAWARE`, `synthetic=false`, recorded in both processes' reports) |
| 3 — no secret in any log, error, or artifact | **PASS** — the test asserts the key is absent from every `.json`/`.md`/`.csv`; a separate byte-level sweep of all 22 artifact files (including both SQLite databases) found 0 occurrences; all pytest output was piped through a scrubber that reported 0 redactions |
| Two fresh-process runs agree | **PASS** — parent (random `PYTHONHASHSEED`) and child (`PYTHONHASHSEED=4242`) produced the identical proposal fingerprint; the in-process repeat also matched |

**Live baseline for the `pilot` dataset** (23 trips / 6 pairings, provider `google-routes-v1`,
`TRAFFIC_UNAWARE`):

| Fact | Value |
|---|---|
| Scheduled / unresolved | **21 / 2** (91.3% coverage), 6 of 6 pairings used |
| Proposal fingerprint (both processes) | `65051327a68633324e3fb52365065e11f187909daa88d282ab4e0e2ffc101432` |
| Input fingerprint | `c12b379175f39019b7a764076d1e640fa7dac6f2eaaed6adaca056a6ce4d597a` |
| Bundle fingerprint | `c8b809d7a975b3aec66e65c1857d97d60364fd3a0234eb7c73a8ab76464c3187` |
| Objective set | `dispatch-scheduling-so1-so2-v1` |
| SO2 | 7 trips with an appointment, 6 assigned; 1 late trip (`pilot-trip-0`, 2514s); every other appointment met |
| Travel (provider estimates, not an objective) | loaded 10h03m / 256.3 km over 21 legs; deadhead 8h59m / 235.8 km over 27 legs |
| Timings | generate 4.37s (cold cache), repeat 0.31s (warm cache), fresh-process check 4.49s |

Unresolved-trip reasons, both structured and deterministic:

| Trip | Reason codes | Reason text |
|---|---|---|
| `pilot-trip-wc-overcapacity` | `insufficient_wheelchair_capacity` (+ `no_compatible_vehicle`, `trip_qualification_unmet` against the AMBULATORY pairings) | `trip.wheelchair_passenger_count (3) exceeds vehicle.wheelchair_capacity (2)` — the constructed unschedulable trip, exactly as under the fake provider |
| `pilot-trip-11` | `global_scheduling_contention` | `trip 'pilot-trip-11' had at least one statically eligible pairing but was not selected in the optimal solution due to resource contention with other trips` (`schedule.exceptions[].violated_constraints[].message`, constraint type `resource_contention`) |

The live split differs from the fake-provider 22/1 by exactly one trip: real road travel times
are longer than the synthetic straight-line estimate, so `pilot-trip-11` loses to contention.
This is the expected effect of real routing, not a defect; the fake-provider figure remains the
default-suite regression value and this 21/2 is the dataset's **live baseline** from now on. Both
`return_trip_id` legs (`pilot-trip-return-outbound`, `pilot-trip-return-leg`) scheduled, proving
the identity-pair fix against the real vendor payload.

Two honest limits of this record. The runner does not count billed matrix elements, so no
element count is recorded for this run (the 2026-09-01 attempt measured 534 per cold run; this
run made two cold runs). And the shadow report's Markdown "Reasons" column renders only
`source_violation` text, so `pilot-trip-11`'s contention message appears blank in that table
even though it is present in `proposal.json`, the API response, and the export's
`exceptions.csv`; this is a report-presentation gap in the developer runner, not missing product
data, and it is recorded here rather than changed in this pass.

**Shadow rehearsal re-run at the same HEAD** (`uv run python -m shadow_pilot --dataset shadow
--fresh-process --approve`, synthetic provider, no network): 42 trips, 39 assigned, 3 unresolved,
exactly the three constructed trips (`shadow-trip-wc-overcapacity` HC2,
`shadow-trip-group-overcapacity` HC1, `shadow-trip-after-hours` HC11 surfaced as
`no_feasible_pairing`); validator `valid=True`; 0 late trips; in-process and fresh-process
fingerprints identical (`b08445f50e4e6b164ec218c512c613fdc670da4d675acc53af549d3b51a7b2f2`);
`export.zip` inspected directly: `schedule.csv` 39 rows equal to the proposal's assignments,
`exceptions.csv` 31 reason rows over the 3 unresolved trips, `manifest.json` carrying the same
`proposal_id`/`proposal_fingerprint`/`input_fingerprint`/`approval_id`, and the ZIP's SHA-256
equal to the `exports.content_sha256` row; audit events `schedule_generate_succeeded` x2,
`proposal_approved` x1, `schedule_exported` x1. Wall clock ~6.5s.


### Solver-configuration stages (2026-09-06) — the 2026-09-04 live baseline is preserved, a new live baseline is pending

Two solver stages landed after the live baseline above was recorded at `0f4f0f9`: provably safe
arc pruning and symmetry breaking (`89cc525`, `d52f6a0`, `d579be3`, docs/STRESS_TEST_MATRIX.md
section 10) and the structural exact-solver profiles `STANDARD_EXACT` / `DENSE_EXACT` (`9f8c7af`,
section 11). Neither changes HC1-HC13, SO1/SO2, the OPTIMAL-only contract, the guard or
single-worker determinism, and the `pilot` dataset selects `STANDARD_EXACT` under the synthetic
provider (`mutual_pair_ratio` 0.070, below the 0.09 threshold), i.e. the exact CP-SAT parameters
the 2026-09-04 run used. Both stages can nevertheless return a different one of several equally
optimal schedules (a tie-break, docs/STRESS_TEST_MATRIX.md sections 10.8 and 11.8), so the
proposal fingerprint of the `pilot` dataset against Google Routes may differ from `65051327…`
while the scheduled/unresolved split, SO1 count, SO2 lateness and validator verdict stay equal.

**The record above is historical evidence produced at `0f4f0f9` and is not edited, overwritten or
re-baselined.** It stays citable as "the 2026-09-04 live baseline at `0f4f0f9`". The next live run
records a separate, versioned baseline in this section rather than replacing it.

Reference values at HEAD of this stage (`9f8c7af` and later), synthetic provider, for comparison
with the next live run: 22 scheduled / 1 unresolved, `solver_profile=STANDARD_EXACT`, input
fingerprint `c12b379175f39019b7a764076d1e640fa7dac6f2eaaed6adaca056a6ce4d597a` (unchanged: the
dataset is unchanged), synthetic-provider proposal fingerprint
`ce2633395a5ab361b3b8a5c9fb67a4d596928b7f58d831f794624800256f93b3`.

**Live re-baseline status (as recorded on 2026-09-06; superseded — see "Live Google Routes
verification v2 (2026-09-07)" below, which records the PASS): NOT RUN — BLOCKED,
`DISPATCH_GOOGLE_ROUTES_API_KEY` is not present in this environment** (checked in the process
environment, a login shell, the usual shell profiles and the macOS keychain; nothing was printed or persisted). Exactly as on 2026-09-01, the run is
external-credential-gated, not product-gated. To record the new baseline:

```bash
cd apps/api
# key exported in the shell only (never in argv, never in a file):
uv run pytest tests/test_pilot_live_provider.py -v -m live_provider -s
```

The resulting versioned table is recorded in the next section as the 2026-09-07 baseline v2,
together with the old fingerprint next to the new one and the attribution of the difference. The
2026-09-04 table is never modified.

### Live Google Routes verification v2 (2026-09-07) — PASS, versioned live baseline v2 for the `pilot` dataset

Section 11 step 3 re-run at `d2a3c51` (HEAD of the exact-solver configuration stage, clean
working tree) on 2026-09-07 local time, run timestamps 2026-09-07T20:06:05Z to 20:06:14Z. macOS,
Python 3.12.14, pytest 9.1.1. The credential was present in the shell environment only (existence
check; never printed, logged, passed in argv, or written to any file). An earlier run the same day
at the same commit (report timestamps 20:02:11Z to 20:02:21Z, `1 passed in 11.18s`) returned the
identical proposal fingerprint, objective values and travel totals; its report artifact was
inspected, not re-derived. Before the first run the development environment quirk already
documented in `apps/api/README.md` ("Troubleshooting") recurred — `apps/api/.venv` carried the
macOS `hidden` flag and pytest failed with `ModuleNotFoundError: No module named 'dispatch_api'`
— and was cleared the documented way (`chflags -R nohidden .venv`); the flag reappeared once more
later the same day, before the post-documentation test run, and was cleared the same way. No
product, test or dataset change was made to obtain this result.

| Check | Result |
|---|---|
| `uv run pytest tests/test_pilot_live_provider.py -v -m live_provider -s` | **PASS** (1 passed, 10.18s; runner outcome `ok`) |
| Real Compute Route Matrix requests reach Google | **PASS** — 48 legs of assigned sequences estimated by the real provider, 0 `unavailable_legs`, in both processes |
| No fabricated `TravelEstimate` | **PASS** — zero `travel_estimate_unavailable` reasons; every pilot location routed |
| `validate_schedule()` against real routing | **PASS** (`valid=True`, 0 violations, both processes) |
| `PROVIDER_VERSION` / `ROUTING_MODE` truthful | **PASS** (`google-routes` / `google-routes-v1` / `TRAFFIC_UNAWARE`, `synthetic=false`, both reports) |
| No secret in any log, error, or artifact | **PASS** — test assertion over every `.json`/`.md`/`.csv`; separate byte-level sweep of all 36 files produced this day (the pytest run's 22 artifacts across parent and child, including both SQLite databases, plus the control run's artifacts and the captured outputs) found 0 occurrences; captured pytest output 0 occurrences |
| Two fresh processes agree | **PASS** — parent (random `PYTHONHASHSEED`) and child (`PYTHONHASHSEED=4242`) produced the identical proposal fingerprint; the in-process repeat also matched |

**Live baseline v2 for the `pilot` dataset** (commit `d2a3c51`, 2026-09-07, provider
`google-routes` / `google-routes-v1`, routing mode `TRAFFIC_UNAWARE`, solver profile
`STANDARD_EXACT`):

| Fact | Value |
|---|---|
| Commit / solver configuration | `d2a3c51`; CP-SAT profile `STANDARD_EXACT` selected structurally (`SolveDiagnostics.mutual_pair_ratio` **0.0058** under live estimates, below the 0.09 `DENSE_EXACT` threshold); single worker, fixed seed, OPTIMAL-only |
| Solver diagnostics (one in-process `schedule()` call at `d2a3c51` against the same live estimates, assignments identical to the runner's) | 23 trips, 6 pairings, 82 statically eligible pairs; 1,380 between-arcs considered, 550 kept (R3 pruned 678 before travel and 152 after), 82/82 depot arcs kept, 0 symmetry groups; 846 CP variables, 2,406 constraints; phase A `OPTIMAL` objective 21 = bound 21 (0.13s); phase B `OPTIMAL` objective 2137 = bound 2137 (0.35s); build 3.79s including the provider fetch; 888 provider lookups |
| Provider | `google-routes`, version `google-routes-v1`, `TRAFFIC_UNAWARE`, `synthetic=false` |
| Total / scheduled / unresolved | **23 / 21 / 2** (91.3% coverage) |
| Pairing usage | 6 of 6 pairings used (6 vehicles, 6 drivers); per-pairing trips 3 / 5 / 4 / 6 / 1 / 2 (`amb-0..3`, `wc-0`, `wc-1`) |
| Objective set | `dispatch-scheduling-so1-so2-v1` |
| SO1 | 21 assigned |
| SO2 | 7 trips with an appointment, 6 assigned; total lateness **2137s**, max 2137s, 1 late trip (`pilot-trip-0`, appointment 16:22:00Z, dropoff 16:57:37Z); `pilot-trip-9`, `-7`, `-17`, `-15`, `-10` met their appointments (0s) |
| Exception summary | 2 unresolved trips, reason codes `global_scheduling_contention` 1, `insufficient_wheelchair_capacity` 1, `no_compatible_vehicle` 1, `trip_qualification_unmet` 1 (detail table below) |
| Independent validator | `valid=True`, 0 violations, both processes |
| Proposal fingerprint (parent, in-process repeat, fresh child) | `507eaf90720109aa29ddf4aeadd1112eeceba86ebc88226e05f967b6be01ab68` |
| Proposal fingerprint, 2026-09-04 baseline at `0f4f0f9` (for comparison, unchanged record above) | `65051327a68633324e3fb52365065e11f187909daa88d282ab4e0e2ffc101432` |
| Input fingerprint | `c12b379175f39019b7a764076d1e640fa7dac6f2eaaed6adaca056a6ce4d597a` (unchanged from 2026-09-04) |
| Bundle fingerprint | `c8b809d7a975b3aec66e65c1857d97d60364fd3a0234eb7c73a8ab76464c3187` (unchanged from 2026-09-04) |
| Fresh-process reproducibility | identical (`PYTHONHASHSEED=4242` child, 4.12s wall clock); in-process repeat identical |
| Travel (provider estimates, not an objective) | loaded 9h44m (35,065s) / 262.6 km over 21 legs; deadhead 9h18m (33,536s) / 224.3 km over 27 legs; total 19h03m / 486.9 km; 0 unavailable legs |
| Timings | import 0.007s, generate 4.28s (cold cache), repeat 0.46s (warm cache), fresh-process check 4.60s |

Unresolved-trip reasons, both structured and deterministic, the same two trips with the same
reason codes and messages as on 2026-09-04:

| Trip | Reason codes | Reason text |
|---|---|---|
| `pilot-trip-wc-overcapacity` | `insufficient_wheelchair_capacity` (+ `no_compatible_vehicle`, `trip_qualification_unmet` against the AMBULATORY pairings) | `trip.wheelchair_passenger_count (3) exceeds vehicle.wheelchair_capacity (2)` against the wheelchair pairings; capacity (0), vehicle-type and `WHEELCHAIR_SERVICE` qualification messages against the four ambulatory pairings |
| `pilot-trip-11` | `global_scheduling_contention` | `trip 'pilot-trip-11' had at least one statically eligible pairing but was not selected in the optimal solution due to resource contention with other trips` (constraint type `resource_contention`) |

The developer runner's Markdown "Reasons" column still renders `pilot-trip-11`'s message blank
(the report-presentation gap recorded on 2026-09-04); the message is present in `proposal.json`
and `shadow_report.json`. Unchanged, not fixed in this pass.

**Comparison against the 2026-09-04 baseline** (`0f4f0f9`, same dataset, same provider and
routing mode):

| Fact | 2026-09-04 at `0f4f0f9` | 2026-09-07 at `d2a3c51` | Δ |
|---|---|---|---|
| Scheduled / unresolved | 21 / 2 | 21 / 2 | none |
| Unresolved trips and reason codes | `pilot-trip-wc-overcapacity`, `pilot-trip-11` | same | none |
| SO1 assigned | 21 | 21 | none |
| SO2 total lateness (late trip) | 2514s (`pilot-trip-0`) | 2137s (`pilot-trip-0`) | −377s |
| Validator | `valid=True`, 0 violations | `valid=True`, 0 violations | none |
| Proposal fingerprint | `65051327…` | `507eaf90…` | **differs** |
| Input / bundle fingerprint | `c12b3791…` / `c8b809d7…` | same | none |
| Loaded travel (21 legs, identical trip set) | 10h03m / 256.3 km | 9h44m / 262.6 km | −19m / +6.3 km |
| Deadhead travel (27 legs) | 8h59m / 235.8 km | 9h18m / 224.3 km | +19m / −11.5 km |
| Solver profile | (not yet named; the parameters `STANDARD_EXACT` now states) | `STANDARD_EXACT` | same parameters |

**Why the fingerprint differs — Google's estimates changed, not the schedule logic.** Two
independent facts settle the attribution:

1. *The provider's answers moved.* The 21 loaded legs are the pickup→dropoff pairs of the 21
   assigned trips, and the assigned trip set is identical to 2026-09-04. Under `TRAFFIC_UNAWARE`
   the request and cache key carry no departure time, and `shadow_pilot/metrics.py`,
   `production_travel/provider.py`, the `pilot` dataset and the fingerprint code are byte-identical
   between `0f4f0f9` and `d2a3c51` (the only change under `production_travel/` is `client.py`
   rejecting negative values, which cannot alter a positive estimate). The loaded totals can
   therefore differ only if Google returned different durations/distances for the same
   origin–destination pairs on 2026-09-07 than on 2026-09-04. They did: about 19 minutes less and
   6.3 km more over the same 21 pairs.
2. *Control run: the old code reproduces the new fingerprint.* The `0f4f0f9` tree was checked out
   into a separate worktree with its own `uv sync` environment and run the same day
   (2026-09-07T20:11:46Z) through the same product path against the live provider
   (`python -m shadow_pilot --dataset pilot --out … --provider google`, one cold run plus the
   in-process repeat). Result: outcome `ok`, 21 / 2, SO2 2137s, validator `valid=True`,
   identical travel totals (35,065s / 262,586 m loaded; 33,536s / 224,306 m deadhead), in-process
   repeat identical, proposal fingerprint **`507eaf90720109aa29ddf4aeadd1112eeceba86ebc88226e05f967b6be01ab68`**
   — the same fingerprint `d2a3c51` produces. None of the 27 commits between `0f4f0f9` and
   `d2a3c51` (arc pruning, symmetry breaking, the HC13 prefetch changes, the exact-solver
   profiles, the window rounding, the route-order and explanation fixes) changed the `pilot`
   dataset's live proposal.

Against the four questions the 2026-09-06 stage posed: (1) the schedule's timings and SO2 value
changed, as the correct optimal response to changed travel inputs — the split, the unresolved
trips, SO1 and the validator verdict did not; whether individual assignments moved relative to
2026-09-04 cannot be stated because that run's `proposal.json` was not retained (only the
documented totals were), and that is recorded as a limit rather than guessed; (2) it is not an
equal-optimum tie-break — the SO2 optimum itself is different because the inputs are; (3) exception
content did not change; (4) no versioned implementation change explains it — the control run
excludes every commit in the range. The 2026-09-04 record stays exactly as written; it is
evidence of the schedule Google's 2026-09-04 data produced at `0f4f0f9`.

Consequence for this baseline: because no persisted routing snapshot exists (the honest limit
stated in `services/fingerprint.py`), a live proposal fingerprint is reproducible only while the
vendor's routing data is stable. This record therefore carries the leg totals so a future
movement can be attributed the same way: an identical assigned-trip set with different loaded
totals is provider drift; identical loaded totals with a different fingerprint would point at the
product. The runner still does not count billed matrix elements (same limit as 2026-09-04); this
day made four cold runs against the live API in total (two in the pytest run, one diagnostics
solve, one control run).

## Real operator/dispatcher review status

**Result: NOT RUN — external dependency, cannot be honestly completed from synthetic local
testing alone.** No anonymized real operator data or real dispatcher was available in this
environment. The synthetic `pilot` dataset provides **representative technical rehearsal evidence
only** — it is never described as operator-reviewed, real-world validated, or production
validated anywhere in this report. Precise external follow-up required (recorded in
`docs/specs/pilot-readiness.md` section 5): obtain anonymized/minimized representative operator
data, import it through the same CSV connector, compare canonical fields/constraints/workflow
assumptions against what the synthetic dataset assumed, review the resulting schedule/exceptions
with an actual dispatcher/operator, and record discrepancies and required model changes as their
own future decision(s).

## Observed timings

Measured once during a real run of the workflow against the pilot dataset (SQLite, fake travel
provider, this machine) — **observations, not SLA targets**:

| Step | Observed |
|---|---|
| CSV import (connector call) | ~0.001s |
| Schedule generation | ~0.30s |
| Manual-override simulation | ~0.25s |
| Comparison | ~0.005s |
| Approval | ~0.008s |
| Export | ~0.009s |

## Scale envelope

**Validated supervised-pilot working range: ~20-30 trips per single-day scheduling request, with
roughly ~5-7 fixed driver-vehicle pairings.** This is the currently evidenced range, not a hard
product limit. Read directly from `apps/api/tests/test_optimizer_benchmark.py` and this project's
own recorded history:

| Tier | Trips/Pairings | Observed | Status |
|---|---|---|---|
| small | 5/2 | 0.006s-0.023s | Robust (re-run this stage: PASS) |
| medium | 20/4 | 0.15s-0.17s | Robust (re-run this stage: PASS) |
| large | 60/10 | 7.4s-8.4s baseline; documented flaky in this environment (a prior stage's PostgreSQL verification pass recorded two separate runs each failing a *different* check at this tier — a timing miss and a non-`OPTIMAL` status) | **Not reliably robust — deliberately not re-run this stage, per the approved instruction not to chase a flaky result** |

**No 100-150-trip production-scale claim is made.** Larger-fleet support is not yet claimed.
Optimizer behavior/limits were not changed in this stage.

## Privacy / PII findings

**Result: PASS.** Read directly from `dispatch_api/models.py` (`Trip`, `Vehicle`, `Driver`,
`Location`) — confirmed, not assumed: the canonical domain model contains **no passenger name,
phone number, medical condition, or any other direct passenger-identifying field.** Current
models use only operational identifiers (`trip_id`/`vehicle_id`/`driver_id`, opaque strings),
time windows, location coordinates plus an optional free-text `label`, capacity integers, and
vehicle/driver type/qualification enums. The `pilot` dataset contains no real passenger
information — every label is a fictional placeholder (`"Pilot Pickup 3 (fictional)"`, etc.). For
any future real operator data: anonymization/minimization is required before repository or
testing use, and `Location.label`/source system IDs are the fields most likely to carry
real-world information if that data is ever used unminimized.

## Auth / routing / history limitations

- **Auth (`actor_id` is `NULL` everywhere)**: **PASS WITH LIMITATION.** Does not block a tightly
  supervised, single-operator/internal pilot (confirmed against BUILD_PLAN — the MVP pilot gate
  does not itself require authenticated actor identity; only the later, separate
  `post-MVP external agent access` section does). Blocks any claim of authenticated attribution,
  role-based access control, or production multi-user accountability.
- **Routing-snapshot limitation**: **PASS WITH LIMITATION.** Exact proposal approval/export
  remains distinct from execution readiness (unchanged, settled in the approval-workflow/exports
  stages). Since this pilot scope includes no execution/write-back, this does not block a
  supervised workflow rehearsal. The routing-freshness requirement is **not** marked complete.
- **Proposal-history/retrieval limitation**: **PASS WITH LIMITATION.** `apps/web` remains
  session-local; every `proposals`/`approvals`/`exports` row is durably persisted server-side
  regardless (verified directly via the database in this report's own PostgreSQL evidence), but no
  retrieval UI/endpoint exists. Does not block a single-session supervised pilot. Not implemented
  in this stage — the current workflow did not require it.

## Failure scenarios

| Scenario | Result | Evidence |
|---|---|---|
| Invalid CSV (missing file / malformed row) | PASS | Pre-existing `connectors/csv` test suite (not re-derived) |
| Unschedulable trip | PASS | Exercised directly by the pilot dataset's own guaranteed overcapacity trip |
| Malformed override target | PASS | New pilot-context test: `422 OVERRIDE_TARGET_NOT_FOUND`, safe envelope, no stack trace |
| Stale proposal fingerprint | PASS | New pilot-context test: `409 BASELINE_PROPOSAL_MISMATCH`, safe envelope |
| Export before approval | PASS | Exercised directly in the main E2E workflow (see "Approval/export gate evidence") |
| Provider unavailable (controlled/fake provider) | PASS | Pre-existing `test_travel.py`/`test_production_travel.py` suites (not re-derived) |
| Live provider unavailable (missing credential) | BLOCKED | Separate, already-tracked evidence — see "Google Routes status" and "Live Google Routes attempt (2026-09-01)" above, and the real `MissingApiKeyError` observed live in the browser smoke test |

All checked error responses use the existing typed JSON error envelope; no stack trace, SQL text,
or vendor secret was observed in any response body or the browser UI.

## Known issues / blockers

The 2026-08-31 verification pass found no product defect. The 2026-09-01 live Google Routes
attempt then found two (identity-pair parsing, chunk-wide negative caching), plus one unroutable
synthetic coordinate and one unexplained cross-process variance; all four are fixed at HEAD with
regression tests (see "Follow-up (2026-09-04)"). The open items are again exclusively external
dependencies:

1. Real anonymized operator data / dispatcher review — not available in this environment.
2. Human dispatcher comprehension review — not available in this environment.
3. ~~Live Google Routes verification~~ — **closed 2026-09-04**: section 11 steps 2 and 3 passed
   against the fixed code (see "Live Google Routes verification (2026-09-04)"). What remains
   from the original item is only the live-browser click-through past CSV import (section 11
   step 4 / section 12), which is a supervised UI rehearsal, not a product gate, and was not run
   in this pass.

## BUILD_PLAN pilot-gate checklist status (checkpoint, not a stage closeout)

This report's evidence supports a **partial** checklist update to `docs/BUILD_PLAN.md`'s `### MVP
pilot gate` section — 5 of 7 items now `[x]`, 2 remain `[ ]`. The `pilot` stage itself stays
active; `current_stage` is not advanced.

| # | Item | Status |
|---|---|---|
| 1 | Compare synthetic vs. real operator data/dispatcher review | `[ ]` still open — external dependency |
| 2 | Run the complete human workflow on representative and pilot data | `[x]` |
| 3 | Confirm zero independently validated hard-constraint violations | `[x]` |
| 4 | Confirm every assignment/exception is understandable to a dispatcher | `[ ]` still open — automated structural sub-gate passed, human comprehension review required |
| 5 | Confirm no consequential action occurs without approval + audit trail | `[x]` |
| 6 | Confirm the operator can import/review/adjust/approve/export without hidden repair | `[x]` (workflow correctness proven via integration/API/frontend coverage; complete live-browser click-through against the real provider remains blocked by item 7) |
| 7 | Run the opt-in live Google Routes provider smoke test | `[x]` Closed 2026-09-04: the 1x1 smoke test and the full `pilot` dataset run both PASSED against the live API through the real provider at `0f4f0f9`; validator `valid=True`, provenance truthful, two fresh processes returned the same proposal fingerprint, no key material in any artifact. Live baseline 21/2. See "Live Google Routes verification (2026-09-04)". |

## Overall readiness classification

**2. CONDITIONALLY READY FOR SUPERVISED PILOT — EXTERNAL VALIDATION REMAINING.**

Every locally-runnable software check passed: the full backend suite, PostgreSQL continuity, the
end-to-end workflow, HC1-13 evidence, the approval/export gate, the no-consequential-action
proof, export artifact integrity, idempotency/retry behavior, and frontend automated tests.
TECHNICAL PILOT READINESS is achieved. SUPERVISED PILOT READINESS is reached conditionally, not
unconditionally, because two explicit external dependencies remain open (see "Known issues"
above): real operator data and a real dispatcher review. The live Google Routes dependency closed
on 2026-09-04. The product defects the 2026-09-01 live attempt found are fixed at HEAD and were
re-verified live; none of the remaining items is a product defect.

## Exact remaining actions before FULL MVP PILOT GATE COMPLETE

1. Obtain anonymized/minimized representative operator data; import it through the existing CSV
   connector; compare canonical fields/constraints/workflow assumptions against the synthetic
   `pilot` dataset; review the resulting schedule/exceptions with an actual dispatcher/operator;
   record discrepancies and any required model changes.
2. That same dispatcher/operator review also closes the human-comprehension half of pilot-gate
   item 4 (structural completeness is already PASS; only human judgment is missing).
3. Done 2026-09-04 — the live-provider procedure passed against the fixed code and the live
   baseline (21/2, fingerprint `65051327…`) is recorded above. Optional, not a gate: the
   supervised browser click-through past CSV import (section 12) with the same key, ideally as
   part of the first dispatcher review session rather than as a separate exercise.
4. Done 2026-09-07 — the live procedure was re-run at `d2a3c51` and the versioned baseline v2
   (21/2, fingerprint `507eaf90…`, `STANDARD_EXACT`) is recorded next to the 2026-09-04 one; the
   fingerprint movement is attributed to changed Google estimates by a control run of the
   `0f4f0f9` code (see "Live Google Routes verification v2 (2026-09-07)"). Nothing remains open
   from the solver stages.

No other work is required to close the `pilot` BUILD_PLAN stage once items 1 and 2 are
satisfied — this report identifies no product-side blocker.
