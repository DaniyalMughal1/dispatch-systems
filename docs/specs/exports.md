# Exports Stage — Approved Schedule and Exception Report Export

## Status

**APPROVED.** Q1-Q7 resolved below. Implementation may proceed exactly as specified here — no
broader scope than what this document now describes.

## Approved decisions (governs everything below)

- **Q1 — Exports are not blocked by the routing-snapshot gap.** A human-downloaded, human-reviewed
  file is not autonomous consequential execution; CLAUDE.md's non-negotiable boundary concerns the
  latter. An approved export may truthfully mean "this file represents the exact proposal that
  received explicit human approval." It must never mean "this proposal is cleared for execution
  under current routing conditions." The still-open BUILD_PLAN checklist item requiring
  external-data/routing-freshness binding **before export becomes an automated outbound
  write-back/execution mechanism** remains open and is **not** closed by this stage — a human file
  download does not satisfy or close it (see section 1).
- **Q2 — One deterministic ZIP bundle**: `schedule.csv` + `exceptions.csv` + `manifest.json`,
  always all three, always in that order. No independent per-file downloads, no XLSX/PDF/raw-JSON
  schedule export. `manifest.json` is bundle metadata, not a general JSON export API.
- **Q3 — The export request requires exact client-stated preconditions**: `expected_proposal_fingerprint`
  and `expected_input_fingerprint`, verified against the canonical persisted proposal before
  anything is built. A mismatch on either is a stable `409` (`PROPOSAL_FINGERPRINT_MISMATCH` /
  `INPUT_FINGERPRINT_MISMATCH`), reusing the identical error codes and `api/errors.py` helpers
  `/approve` already defines — no new error type for this case.
- **Q4 — `Idempotency-Key` is required.** Export now persists a durable record (an `exports` row)
  and a success audit event, so it is no longer a stateless, no-durable-effect read — the same
  class of operation as `/approve`/`/overrides/simulate`, which both already require it. Same key +
  identical command **regenerates** (not replays-from-storage) the exact same deterministic bytes
  without creating a second `exports` row or a second success audit event (section 11/26). Same
  key + a materially different command → `409 IDEMPOTENCY_KEY_CONFLICT`. Missing key → `422
  IDEMPOTENCY_KEY_REQUIRED`. Reuses the existing `claim_idempotency_key`/`settle_idempotency_key`
  mechanism unchanged — no second idempotency system.
- **Q5 — The outbound write-back port is defined, not connected, in this same stage.** A
  `Protocol`-only type declaration with zero implementations and zero callers (section 27).
- **Q6 — Exact CSV schemas approved** (sections 15/16), including the location/appointment-time
  columns on `schedule.csv` and the `fact_code`/`fact_details_json`/`explanation_text` shape on
  `exceptions.csv`.
- **Q7 — Not scope-expanding, confirmed within already-approved decisions.** Q7 asked whether to
  confirm a dedicated `exports` persistence table (as opposed to audit-events-only, or no
  persistence at all) as the persistence approach. This is the same decision the "export
  persistence" instruction above already settles directly (a minimal `exports` table, no file
  bytes, no object storage) — it introduces no new table beyond what was already approved, no new
  endpoint, no new format, no external integration, and no product behavior beyond what the rest
  of this document already describes. It does not require a separate stop.

---

## Core export principle (restated, governs everything below)

Exports must distinguish **informational/preview representation** from **approved operational
export**. An export labelled or represented as an *approved* schedule may only be produced when
`require_exact_proposal_approval(...)` (`dispatch_api.services.approval`) passes for the exact
proposal being exported. Proposal existence, `kind`, SO1/SO2 preference, and frontend selection
are never treated as approval. Approval is explicit and proposal-specific — exactly the same rule
`docs/PROJECT_DECISIONS.md`'s "Approval workflow" section already settled for `/approve` itself.

**Exact proposal approval != operational execution readiness**, unchanged from the
`approval-workflow` stage. An export may truthfully say "Approved proposal." It must never say or
imply "routing verified current," "ready for dispatch," "executed," "synchronized," or "live" —
those guarantees do not exist yet (`docs/specs/approval-workflow.md` section 2's routing-data
gap, still open). This stage does not solve the routing-snapshot gap and does not close the
still-open checklist item requiring it before automated write-back/execution (Q1 above).

---

## 1. BUILD_PLAN export requirements — exact inventory, not assumed

`docs/BUILD_PLAN.md`'s machine-readable stage record:

```json
{"id": "exports", "title": "Exports and approved write-back port", "status": "planned",
 "summary": "Export approved schedules and define the guarded connector port for later system write-back."}
```

The master checklist ("Existing-system connectors and human operator workflow" subsection) has
exactly two unchecked items that belong to this stage, plus one unchecked item explicitly
deferred here from the `csv-import` stage:

1. `[ ] Export approved schedules and exception reports in an operator-usable format.`
2. `[ ] Define, but do not yet connect, a guarded outbound connector port that accepts only
   approved commands and returns typed execution/reconciliation results.`
3. `[ ] Mitigate CSV/XLSX formula injection at the export/rendering boundary before any
   approved-schedule export or spreadsheet re-rendering feature ships.` (deferred from
   `csv-import`, `docs/specs/csv-import.md` Q6.)

**Explicitly NOT required by BUILD_PLAN for this stage, and not built**:

- PDF, XLSX, or any format beyond CSV/ZIP/JSON-manifest.
- Vendor-specific write-back or actually connecting the outbound port (item 2 says "do not yet
  connect").
- Routing-snapshot binding. The still-open item "Bind every persisted/approved operational
  proposal to its exact `proposal_fingerprint` and the relevant persisted input/external-data/
  routing-snapshot versions... [b]efore any approved proposal can drive consequential operational
  execution/write-back/export..." remains open, unchanged, and is **not** closed by this stage
  (Q1). This stage's exports carry `routing_snapshot_bound: false` and an explicit caveat
  precisely so nothing here can be later misread as having closed that item.
- Approval and execution-outcome audit facts' execution half — export is not execution; nothing
  here closes that item.

---

## 2. Available schedule/exception data inventory — read from the actual persisted/domain types

Read directly from `dispatch_api/models.py`, `dispatch_api/explanations.py`,
`dispatch_api/api/persistence/models.py`, and `dispatch_api/api/dto/schedule_result.py`. Nothing
below is invented.

### Scheduled assignments

`SchedulingResult.assignments: list[Assignment]` — **each `Assignment` has only**: `trip_id`,
`driver_id`, `vehicle_id`, `scheduled_pickup_time`, `scheduled_dropoff_time`. No location fields,
no appointment time, no lateness on `Assignment` itself.

- **Pickup/dropoff location** (`label`/`latitude`/`longitude`) and **`appointment_time`** live on
  `Trip`, part of the `SchedulingRequest`, not the `SchedulingResult`. `ProposalRow` does not
  store the request — it references `input_fingerprint`, which joins to
  `SchedulingRequestRow.canonical_request_json`. The export builder also loads the
  `SchedulingRequestRow` and reconstructs it via the already-existing
  `scheduling_request_from_json()` (`api/dto/scheduling_request.py`) and matches trips by
  `trip_id` — durably available and deterministically joinable, confirmed (Q6).
- **Lateness**: `SchedulingExplanation.assignment_explanations[].facts[]` — a
  `ScheduledTripFact` with `code == ScheduledFactCode.APPOINTMENT_LATENESS` and
  `lateness_seconds: int`, present only for a trip that had `appointment_time` set. No lateness
  fact exists for a trip without an appointment time — never fabricated.
- **Proposal identity**: `kind` (`"generated"`/`"simulated"`), `proposal_id`, `proposal_version`,
  `proposal_fingerprint`, `input_fingerprint` — all on `ProposalRow`/`ScheduleMetadata`.

### Unscheduled trips / exceptions

`SchedulingExplanation.exception_explanations[].reasons[]` — a `UnscheduledTripReason`:
`code: UnscheduledReasonCode`, `trip_id`, `candidate_driver_id`/`candidate_vehicle_id` (nullable),
`source_violation: ConstraintViolation | None`.

- **Deterministic reason codes**: `UnscheduledReasonCode` — 9 values. Backend-typed, stable string
  values via `.value`.
- **`source_violation.constraint_type`** — a distinct, more granular `ConstraintType` code
  (16 values) underlying some reasons, present only when `source_violation is not None`.
- **Safe deterministic explanation text that already exists, server-side**:
  `ConstraintViolation.message` — a plain string built entirely inside `dispatch_api/
  constraints.py`, present only when `source_violation is not None`. This is **not** the same
  thing as `apps/web`'s `UNSCHEDULED_REASON_LABELS` table — that is a frontend-only static lookup
  and is presentation, not backend fact. The export uses only `ConstraintViolation.message`, never
  a copy of the frontend's label table, and generates no new explanation text of its own.

### What is *not* available, so cannot be exported

- Original CSV source IDs / import provenance beyond the canonical `TripId`/`VehicleId`/
  `DriverId` already in the request — `ImportProvenance`/`RowProvenance` is not durably persisted.
  Exports use only canonical IDs, truthfully.
- A routing/`TravelEstimate` snapshot — never persisted anywhere.
- Any authenticated actor identity — `actor_id` is `NULL` everywhere.

---

## 3. V1 export format

**One deterministic ZIP** (Q2), always containing exactly `schedule.csv`, `exceptions.csv`,
`manifest.json`, in that member order, every time. No independent downloads, no format
negotiation, no XLSX/PDF/raw-JSON-schedule export. `manifest.json` carries only the ~13 scalar
metadata fields in section 17 — it is not a general-purpose JSON export of the domain objects.

---

## 4. Approved-only vs. preview exports

**A — operational export requires exact approval. No downloadable preview/unapproved export is
built.**

- The export endpoint always requires `require_exact_proposal_approval(...)` to pass for the
  proposal being exported. There is no "export a preview" mode, flag, or endpoint.
- The frontend already lets an operator inspect an unapproved proposal's full schedule/exceptions
  on-screen (`ScheduleView`/`UnscheduledView`) — nothing here removes or weakens that. Only a
  *downloadable file* is gated on approval.

**Why**: a downloaded file is portable and easily loses the on-screen context that makes its
status legible in the app. Gating the download itself on approval, not just the in-app label,
removes that failure mode rather than merely warning about it.

---

## 5. Simulation export semantics

**Yes — an approved simulation may be exported**, exactly as an approved generated proposal can.

- The gate is identical either way: `require_exact_proposal_approval()`, regardless of `kind`.
- `manifest.json` always carries `proposal_kind` verbatim, and — when `kind == "simulated"` — an
  explicit not-executed fact, worded identically to the frontend's own existing badge text
  (`ProposalBadge.tsx`'s "Simulation — not executed"). A simulation is never silently relabelled
  as a generated/operational schedule.
- No separate schema, column, or file for simulated vs. generated exports — only the manifest's
  `proposal_kind` and (for a simulation) the not-executed fact differ.

---

## 6. Export service boundary

New pure module, `dispatch_api/services/exports.py` (plus `exports_types.py`, shape-only,
mirroring `comparison.py`/`comparison_types.py` and `approval.py`/`approval_types.py`):

```text
trusted, already-loaded proposal + trip data (Trip locations/appointment times from the
reconstructed SchedulingRequest) + trusted, already-checked ApprovalFact + a fixed generated_at
        |
build_approved_schedule_export(...)  -> tuple[ScheduleExportRow, ...]   (typed rows, not bytes)
build_exception_report_export(...)   -> tuple[ExceptionExportRow, ...]  (typed rows, not bytes)
build_export_manifest(...)           -> ExportManifest                  (typed metadata)
        |
(separate, format-specific) exports_csv.py -- CSV row serialization + formula-injection escaping
        |
exports_zip.py -- deterministic ZIP assembly (section 10a)
        |
deterministic bytes
```

- **Pure, no I/O, no database session, no scheduling/optimizer/simulation call, no LLM** — same
  discipline as `compare_proposals`/`approve_proposal`. The caller (the HTTP router) loads the
  canonical proposal, the reconstructed request, and the approval, verifies the client-stated
  preconditions (Q3/section 7), and calls `require_exact_proposal_approval()` *before* calling
  anything in this module.
- `generated_at` is always passed **in** to the builders/manifest/ZIP assembly — never computed by
  calling `datetime.now(UTC)` inside them. The router supplies either a freshly minted timestamp
  (first generation) or the persisted `ExportRow.generated_at` (idempotent regeneration) — see
  section 11/26. This is the load-bearing fact that makes replay byte-identical.
- Row-shape functions are kept separate from CSV serialization (`exports_csv.py`) and ZIP assembly
  (`exports_zip.py`) so a future non-CSV format or the outbound port (section 27) can reuse the
  typed rows without touching serialization.
- No optimizer call, no re-simulation, no re-validation, no re-approval — the export reads only
  what `generate_schedule`/`simulate_schedule`/`approve_proposal` already produced/recorded.

---

## 7. Approval gate — enforced exactly as specified, with client preconditions (Q3)

Server-side authoritative, but the client states what it believes it is exporting, checked before
anything is built:

1. Router loads `proposal_row = get_proposal(session, proposal_id)`. `None` → `404
   PROPOSAL_NOT_FOUND` (existing error, reused verbatim).
2. Idempotency-Key handling (section 11) — claimed/replayed before any further check, mirroring
   `/approve`'s existing ordering exactly.
3. Compare `body.expected_proposal_fingerprint` against `proposal_row.proposal_fingerprint`. A
   mismatch → `409 PROPOSAL_FINGERPRINT_MISMATCH` (existing `api/errors.py` helper, reused
   verbatim). Compare `body.expected_input_fingerprint` against `proposal_row.input_fingerprint` →
   `409 INPUT_FINGERPRINT_MISMATCH` on mismatch (existing helper, reused verbatim). Both checks
   run (not short-circuited to only the first), matching `/approve`'s own accumulate-what-you-can
   spirit where practical — though because there are only two boolean checks here (not a
   `reasons` tuple like `ApprovalPreconditionError`), the router simply checks proposal-fingerprint
   first, then input-fingerprint, raising on the first mismatch found (equivalent externally).
4. Router loads `approval_row = get_approval_by_proposal_id(session, proposal_id)`. `None` → new
   `409 PROPOSAL_NOT_APPROVED` (expected, caller-facing case — this proposal genuinely has no
   approval yet). This is the **only** genuinely-reachable "not approved" outcome; by the time
   this step runs, the caller has already proven it is asking about the exact right proposal.
5. Router constructs an `ApprovalFact` from `approval_row`'s columns and calls
   `require_exact_proposal_approval(fact, proposal_id=proposal_id,
   expected_proposal_fingerprint=proposal_row.proposal_fingerprint,
   expected_input_fingerprint=proposal_row.input_fingerprint, correlation_id=...)`.

   Because step 3 already proved the client's stated identity matches the canonical proposal, and
   `approve_proposal()` only ever wrote `approval_row` after matching it against this exact
   `proposal_row` at approval time (and `proposals`/`approvals` rows are immutable), this call can
   only fail if persisted state has been corrupted — **defensive integrity insurance, not an
   expected-case gate**. A failure here maps to a new `500 EXPORT_INVALID_APPROVAL_STATE`,
   mirroring the existing `InvalidProposalForComparisonError -> 500
   COMPARISON_INVALID_PROPOSAL_STATE` precedent exactly.
6. Only after step 5 succeeds does the router call the pure builders in section 6.

No client-submitted schedule, explanation, or approval payload is ever trusted as truth — every
value used to build the export comes from the server's own canonical, reloaded storage.

---

## 8. Routing-readiness disclaimer

Manifest-file metadata (section 17), not per-row CSV columns, not a banner on every row:

```text
routing_snapshot_bound: false
operational_readiness: false
routing_caveat: "This export represents a human-approved proposal. Current routing conditions
                 have not been independently revalidated for execution."
```

Placed once in `manifest.json`. The frontend additionally shows the same conceptual caveat next
to the Export action itself (section 20). Never written: "execution ready," "routing verified,"
"dispatch ready," or any synonym.

---

## 9. Export identity

**`export_id: UUID`**, minted server-side, one per **new** export (a regenerated replay reuses the
original `export_id`, never mints a second one — section 11). Kept fully distinct from:

- `correlation_id` — request-tracing identity.
- `Idempotency-Key` — the claim/replay mechanism, section 11.
- `proposal_id` / `approval_id` — identify the thing being exported and the fact authorizing it.
- `execution_id` — still does not exist anywhere in this codebase; not invented here.

---

## 10. Export persistence

Persist export metadata + audit only (Q7). Never persist file bytes; no object storage. The file
is regenerated deterministically on demand from already-immutable persisted data (proposal +
approval + the stored `generated_at`).

New table, migration `0004`:

```text
exports
  export_id             UUID PK
  proposal_id            UUID FK -> proposals.proposal_id
  approval_id            UUID FK -> approvals.approval_id
  export_type            TEXT       ("schedule_and_exceptions_zip")
  export_schema_version  TEXT       ("v1")
  generated_at            TIMESTAMPTZ  -- the ONE timestamp reused on every regeneration/replay
  correlation_id          TEXT
  content_sha256          TEXT       (of the exact bytes returned to the caller)
  outcome                 TEXT       ("success" | "failure")
```

No `UNIQUE(proposal_id)` — an operator may export the same approved proposal more than once
(distinct `Idempotency-Key`s each produce their own `export_id`/row; the *same* key regenerates
the *same* row's content without a new row — section 11). No `actor_id` column beyond the existing
`NULL`-everywhere pattern.

### 10a. Deterministic ZIP bytes — explicit, tested

Python's `zipfile` embeds per-entry timestamps/permissions by default, sourced from wall-clock
time or filesystem metadata unless explicitly overridden — both would break byte-identical replay.
This stage never lets that happen:

- Every ZIP member is written via an explicit `zipfile.ZipInfo(filename, date_time=<derived from
  the one `generated_at` passed into this build, truncated to whole seconds>)`, never the
  wall-clock-defaulting convenience path.
- `external_attr` is set to a fixed, explicit value (`0o644 << 16` — a normal readable file) for
  every entry, never left at whatever default the `zipfile` module would otherwise pick.
- `compress_type=zipfile.ZIP_STORED` (no compression) for every entry — removes any theoretical
  cross-platform/cross-zlib-version compressed-byte risk for these small (realistic-scale) files;
  simplicity over marginal size savings.
- Member order is always `schedule.csv`, `exceptions.csv`, `manifest.json` — a fixed sequence,
  never derived from dict/set iteration.
- `manifest.json`'s own JSON serialization uses fixed key order and `separators=(",", ":")` (no
  incidental whitespace differences).

A direct test builds the same export twice (same proposal, same approval, same stored
`generated_at`) and asserts **byte-identical** ZIP output, including identical `content_sha256`.

---

## 11. Idempotency — required (Q4)

`Idempotency-Key` is **required**. Mirrors `/approve`'s exact mechanics and ordering
(`claim_idempotency_key`/`settle_idempotency_key`, database-authoritative, no second system):

1. Missing header → `422 IDEMPOTENCY_KEY_REQUIRED`.
2. Idempotency fingerprint covers `{proposal_id, expected_proposal_fingerprint,
   expected_input_fingerprint}` (no `note` field exists for export — unlike `/approve` there is
   nothing else in the request body).
3. `claim_idempotency_key(...)`:
   - **New claim** → proceed to section 7's gate, then section 6's build (fresh
     `generated_at = datetime.now(UTC)`, fresh `export_id = uuid4()`).
   - **Settled replay of an identical command** → **regenerate**, never replay-from-storage: the
     stored `response_body_json` on settlement is a minimal pointer, `{"export_id": "..."}` — the
     router loads that `ExportRow` by id, and calls the exact same pure builders + CSV/ZIP
     serializers with `generated_at = export_row.generated_at` (the originally persisted value,
     never `datetime.now(UTC)` again). This reproduces byte-identical bytes (section 10a) without
     ever storing binary content in the idempotency table's JSON column. No new `exports` row, no
     new success audit event — matching "do not create another export row, do not create another
     success audit event" exactly.
   - **Settled, different command (different fingerprint)** → `IdempotencyConflict` → `409
     IDEMPOTENCY_KEY_CONFLICT`.
   - **Unexpired but unsettled** (a prior attempt claimed the key but never settled — e.g. it
     crashed mid-flight) → proceed to build fresh, exactly mirroring `/approve`'s own existing
     unsettled-claim behavior; no new semantics invented.
4. A precondition failure (fingerprint mismatch, `PROPOSAL_NOT_APPROVED`) leaves the idempotency
   claim **unsettled** — identical to `/approve`'s existing behavior — so a corrected retry with
   the same key can still proceed.
5. Only a fully successful build + persist (section 26) settles the key, with `response_status=200`
   and `response_body_json={"export_id": str(export_id)}`.

`Idempotency-Key` stays fully distinct from `Correlation-ID`, exactly as everywhere else in this
API.

---

## 12. Audit model

Reuses `insert_audit_event()` unchanged (no schema change): `event_type="schedule_exported"`
(success, on a **fresh** generation only — never on an idempotent replay) /
`"schedule_export_failed"` (best-effort, written only for the `PROPOSAL_NOT_APPROVED` case,
mirroring `/approve`'s own precedent that only that one expected-case failure gets a best-effort
audit — not `404`, not a fingerprint mismatch, matching `/approve`'s exact pattern). Populates
`proposal_id`, `proposal_version`, `proposal_fingerprint`, `input_fingerprint`, `correlation_id`,
`outcome`, `error_code` — every field `audit_events` already has room for. `actor_id` stays
`NULL`.

`export_id`/`approval_id`/`content_sha256` are not representable in `audit_events` (no columns,
and none are added — unrelated audit columns are never overloaded to force them in). The `exports`
table itself is the authoritative identity/content-hash trace, joinable back to `proposal_id`/
`correlation_id`. This does **not** close the still-open "approval and execution-outcome audit
facts" checklist item's execution half.

---

## 13. CSV formula-injection policy

Applies **only to the rendered CSV representation**, never mutating any canonical persisted or
domain value.

**Rule**: for every CSV cell whose source field's canonical type is **string/text**, if the cell's
string value's first character is one of `= + - @`, prefix the cell with a single leading
apostrophe (`'`) before writing it — trivially reversible by a human reader, no character deleted,
canonical data untouched.

**Applies to**: `trip_id`, `driver_id`, `vehicle_id`, `pickup_location_label`,
`dropoff_location_label`, `reason_code`, `fact_code`, `fact_details_json`, `explanation_text`,
`candidate_driver_id`/`candidate_vehicle_id` when embedded as string values inside
`fact_details_json`. None of these are ever numeric.

**Never applies to**: `scheduled_pickup_time`/`scheduled_dropoff_time`/`appointment_time`
(ISO-8601 strings from real `datetime` objects, never free text),
`appointment_lateness_seconds` (`int`, numeric-typed regardless of sign),
`pickup_latitude`/`pickup_longitude`/`dropoff_latitude`/`dropoff_longitude` (floats — Canadian
longitudes are legitimately negative, e.g. `-79.38`; written as real numeric cells). The escaping
check is applied by *source field type*, never by inspecting the rendered string — a numeric
field's leading `-` is never mistaken for an injection prefix.

Direct unit tests (section 28) cover all four prefixes (`=`,`+`,`-`,`@`), a normal alphanumeric ID
left unmodified, a negative `longitude` left unescaped/numeric, and UTF-8/non-ASCII text preserved
correctly through escaping.

---

## 14. CSV serialization rules

- Python stdlib `csv` module (`csv.writer`) — no `pandas`, no new dependency.
- **Encoding: UTF-8 with a BOM (`utf-8-sig`)** — confirmed per explicit preference: these are
  operator-facing artifacts realistically opened in Excel on Windows, which mis-detects encoding
  and mangles non-ASCII characters without a BOM. Fixed for `EXPORT_SCHEMA_VERSION = "v1"` and
  tested (a round-trip test with a French-accented label).
- **Newlines**: the `csv` module's own default `\r\n` line terminator (RFC 4180), written to an
  in-memory `io.StringIO`, then encoded to bytes.
- **Column ordering**: fixed, stable, defined by sections 15/16 — never dict-iteration-order.
- **Row ordering**: `schedule.csv` sorted by `(driver_id, vehicle_id, scheduled_pickup_time,
  trip_id)` — mirrors `ScheduleView.tsx`'s own pairing-grouping convention, `trip_id` as a final
  deterministic tiebreak. `exceptions.csv` sorted by `(trip_id, reason_code)`. Both proven
  byte-identical across repeated calls by a determinism test.
- **Timestamps**: `datetime.isoformat()` — identical convention to `canonicalize()`.
- **Enums**: `.value` (lowercase snake_case).
- **Empty/null**: empty string `""` — no invented sentinel.

---

## 15. Schedule CSV schema — exact V1 columns (Q6)

One row per scheduled `Assignment`. Proposal-level facts (`proposal_id`, `proposal_kind`,
`approval_id`) are **not** repeated per row — they live once in `manifest.json`.

| Column | Source | Type |
|---|---|---|
| `trip_id` | `Assignment.trip_id` | string |
| `driver_id` | `Assignment.driver_id` | string |
| `vehicle_id` | `Assignment.vehicle_id` | string |
| `scheduled_pickup_time` | `Assignment.scheduled_pickup_time` | ISO-8601 datetime |
| `scheduled_dropoff_time` | `Assignment.scheduled_dropoff_time` | ISO-8601 datetime |
| `appointment_time` | matched `Trip.appointment_time` (reconstructed request) | ISO-8601 datetime or empty |
| `appointment_lateness_seconds` | `APPOINTMENT_LATENESS` fact, if present | integer or empty |
| `pickup_location_label` | matched `Trip.pickup_location.label` | string or empty |
| `pickup_latitude` | matched `Trip.pickup_location.latitude` | float |
| `pickup_longitude` | matched `Trip.pickup_location.longitude` | float |
| `dropoff_location_label` | matched `Trip.dropoff_location.label` | string or empty |
| `dropoff_latitude` | matched `Trip.dropoff_location.latitude` | float |
| `dropoff_longitude` | matched `Trip.dropoff_location.longitude` | float |

Every value is sourced directly from a persisted/reconstructed field — nothing reverse-engineered
or guessed. A trip referenced by an `Assignment` that cannot be found in the reconstructed request
is an internal integrity defect (structurally impossible in normal operation), mapped to the same
defensive `500 EXPORT_INVALID_APPROVAL_STATE`-class handling as section 7, never silently skipped.

No separate driver/vehicle manifest export — `ScheduleView.tsx`'s own grouping is trivially
reproducible by sorting this one CSV.

---

## 16. Exception report CSV schema — exact V1 columns (Q6)

**One row per `UnscheduledTripReason`** (per reason, not per trip) in deterministic order — a trip
with multiple violated constraints/reasons emits multiple rows, never a flattened,
comma-separated, ambiguous combination.

| Column | Source | Type |
|---|---|---|
| `trip_id` | `UnscheduledTripReason.trip_id` | string |
| `reason_code` | `UnscheduledTripReason.code.value` | string |
| `fact_code` | `source_violation.constraint_type.value`, if present | string or empty |
| `fact_details_json` | see below | string (compact JSON) or empty |
| `explanation_text` | `source_violation.message`, if present | string or empty |

`fact_details_json` is a deterministic, compact (`separators=(",", ":")`, fixed key order) JSON
object string capturing the reason's own structured candidate data — `{"candidate_driver_id":
<str|null>, "candidate_vehicle_id": <str|null>}` — populated whenever `UnscheduledTripReason`
carries either candidate id; otherwise the cell is empty (`""`), never `"{}"`  written merely to
have *something* there. No inferred/synthesized explanation is ever added — when `source_violation`
is `None` (the `GLOBAL_SCHEDULING_CONTENTION`/`NO_FEASIBLE_PAIRING` meta-codes can lack one),
`fact_code` and `explanation_text` are empty, never backfilled with invented prose.

---

## 17. Manifest (`manifest.json`)

Exactly the fields below — no API secrets, no unrelated database IDs, no raw Google/provider
response data, no fabricated actor identity:

```json
{
  "export_schema_version": "v1",
  "export_id": "…",
  "proposal_id": "…",
  "proposal_version": 1,
  "proposal_kind": "generated",
  "proposal_fingerprint": "…",
  "input_fingerprint": "…",
  "approval_id": "…",
  "approved_at": "2026-08-31T12:00:00+00:00",
  "exported_at": "2026-08-31T13:00:00+00:00",
  "schedule_row_count": 30,
  "exception_row_count": 0,
  "routing_snapshot_bound": false,
  "operational_readiness": false,
  "routing_caveat": "This export represents a human-approved proposal. Current routing conditions have not been independently revalidated for execution."
}
```

`exported_at` is the same `generated_at` value threaded through section 6/10a/11 (reused verbatim
on a regenerated replay, never recomputed). `schedule_row_count`/`exception_row_count` are the
lengths of the two row lists just built. Every field is truthfully derivable from already-loaded
data — nothing invented.

---

## 18. API design

**`POST /v1/schedules/{proposal_id}/exports`**, `operation_id="exportScheduleV1"`.

Request body (typed, `extra="forbid"`):

```json
{
  "expected_proposal_fingerprint": "...",
  "expected_input_fingerprint": "..."
}
```

No `format`/`export_type` field — V1 has exactly one bundle format (Q2), so there is nothing to
negotiate.

Required header: `Idempotency-Key` (section 11).

**Response, success**: `200`, `Content-Type: application/zip`, the ZIP bytes (section 10a),
`Content-Disposition: attachment; filename="dispatch-schedule-{proposal_id}.zip"` (section 19),
`Correlation-ID` response header (existing convention, every response already carries it).

**No `GET`/history/list endpoint** — same precedent as proposals/approvals/manual-overrides.

---

## 19. Content-Disposition / filename

`attachment; filename="dispatch-schedule-{proposal_id}.zip"` — `proposal_id` is a server-generated
UUID (never client-supplied free text, never any CSV/source label), so the filename is always
ASCII-safe and injection-free by construction. No untrusted string ever reaches this header.

---

## 20. Frontend UX

`apps/web` adds one new panel, `ExportPanel.tsx`, rendered in the "3. Inspect" card
(`Workspace.tsx`) **only when `state.approvals[inspectedProposal.proposal_id]` exists** — the same
gating expression already used for `<ApprovedBadge />`. An unapproved proposal shows no Export
action at all (not a disabled one).

- One-click "Export" button.
- Shows, near the action: the "Approved" fact, the proposal's kind, and a concise routing-readiness
  caveat (the same conceptual text as `manifest.json`'s `routing_caveat`).
- Never uses: "Execute," "Dispatch," "Send," "Publish Live," or any synonym.
- When `kind === "simulated"`, the existing `<ProposalBadge>`'s "Simulation — not executed" text
  stays visible exactly as today.
- **Backend remains authoritative**: this gating is UX convenience only. The backend's own gate
  (section 7) still enforces `409 PROPOSAL_NOT_APPROVED`/`409 *_FINGERPRINT_MISMATCH` regardless
  of frontend state staleness.

On click: sends the current proposal's `expected_proposal_fingerprint`/`expected_input_fingerprint`,
generates a stable-per-submission `Idempotency-Key` (regenerated only when the proposal being
exported changes — same `useEffect`/`useRef` command-signature pattern as `ApprovalPanel.tsx`,
reused verbatim on a retry of the same submission), and triggers the browser download.

---

## 21. Frontend download handling

`apiRequest<T>()` (`lib/api/client.ts`) always calls `response.json()` — it cannot be reused as-is
for a binary response. New `lib/api/exports.ts`:

```text
1. fetch(`/api/v1/schedules/${proposalId}/exports`, jsonInit(request, {"Idempotency-Key": key}))
2. if !response.ok: parse the JSON error body through the SAME typed ApiError path apiRequest
   already uses -- never attempt to parse an error response as a blob.
3. if response.ok: response.blob(), read the filename from Content-Disposition (fallback to a
   client-computed "dispatch-schedule-{proposalId}.zip" if the header is ever missing/malformed),
   create a temporary object URL, trigger it via a programmatic <a download>, then revoke the URL.
4. No blob content is ever written to localStorage/sessionStorage.
```

Loading state: a `RequestStatus` field (`export`) added to `WorkspaceState.requestStatus`,
identical pattern to `approve`/`override`. A typed error re-uses the existing `ErrorAlert`.

---

## 22. Export schema version

`EXPORT_SCHEMA_VERSION = "v1"`, a module constant in `dispatch_api/services/exports_types.py`,
recorded on `manifest.json` and the `exports` table row. Kept fully distinct from: the HTTP `/v1`
path version, `FINGERPRINT_SCHEMA_VERSION`, `COMPARISON_SCHEMA_VERSION`, `OBJECTIVE_SET_IDENTIFIER`,
and the Alembic migration revision (`0004`).

---

## 23. Content hash

`hashlib.sha256(zip_bytes).hexdigest()` computed over the **exact bytes returned to the caller**,
stored as `exports.content_sha256`. Proves content identity only — not authenticity, not a
signature, not tamper-proof provenance. A test asserts the persisted `content_sha256` matches a
freshly computed SHA-256 of the actually-downloaded response bytes.

---

## 24. External source IDs / provenance

Exports use only canonical `TripId`/`VehicleId`/`DriverId`. No attempt is made to reconstruct
original CSV filenames, row numbers, or source-system IDs — `ImportProvenance`/`RowProvenance` was
never durably persisted (unchanged by this stage).

---

## 25. Error model

| Code | Status | Case |
|---|---|---|
| `PROPOSAL_NOT_FOUND` | 404 | reused verbatim |
| `IDEMPOTENCY_KEY_REQUIRED` | 422 | reused verbatim |
| `IDEMPOTENCY_KEY_CONFLICT` | 409 | reused verbatim |
| `PROPOSAL_FINGERPRINT_MISMATCH` | 409 | reused verbatim |
| `INPUT_FINGERPRINT_MISMATCH` | 409 | reused verbatim |
| `PROPOSAL_NOT_APPROVED` | 409 | new — no approval exists for this exact proposal |
| `EXPORT_INVALID_APPROVAL_STATE` | 500 | new, defensive — section 7 step 5's integrity self-check failed; should be unreachable |
| `EXPORT_GENERATION_FAILED` | 500 | new — an unexpected failure while building rows/serializing bytes |
| `EXPORT_PERSISTENCE_FAILED` | 500 | new — bytes were generated but the `exports`/audit/idempotency-settlement could not be committed |
| `INTERNAL_ERROR` | 500 | existing catch-all |

Every case raises the existing `ApiError`/`ApplicationServiceError` types, handled by `app.py`'s
existing global exception handlers, which **always** return `JSONResponse` regardless of what the
success path of the same route would have returned. The full ZIP is built and hashed in memory
*before* anything is returned — no true streaming, so an error can never corrupt a partially-sent
file. Tested directly with a forced mid-build failure still yielding a clean JSON error body with
the correct `Content-Type`.

---

## 26. Transaction semantics

```text
1. load proposal_row -> 404 if missing
2. Idempotency-Key present? -> 422 if missing
3. claim_idempotency_key(...) -> conflict: 409 / replay: regenerate from stored export_id +
   generated_at and return (no new row, no new audit event) / else: proceed
4. compare body fingerprints against proposal_row -> 409 on mismatch (idempotency claim left
   unsettled, matching /approve's precedent)
5. load approval_row -> 409 PROPOSAL_NOT_APPROVED if missing (best-effort failure audit written;
   idempotency claim left unsettled)
6. construct ApprovalFact, call require_exact_proposal_approval(...) -> 500
   EXPORT_INVALID_APPROVAL_STATE if this defensive check somehow fails
7. generate schedule/exception rows (pure, deterministic), generated_at = now(UTC), export_id = uuid4()
8. serialize to CSV bytes, build the manifest, zip all three (section 10a) -> final bytes
9. content_sha256 = sha256(final bytes)
10. persist `exports` row + `schedule_exported` audit event + settle the idempotency claim
    (response_status=200, response_body_json={"export_id": ...}), atomically, in one transaction
11. only after step 10 commits: return the bytes (200)
```

If step 10 fails, roll back and return `500 EXPORT_PERSISTENCE_FAILED` — no orphaned `exports`
row, no falsely-settled idempotency record, no success response. No object storage anywhere —
bytes exist only in-memory for the duration of one request/response cycle. Never re-runs the
optimizer, simulation, or approval creation.

---

## 27. Outbound write-back port (Q5 — approved, contract only, not connected)

A single `Protocol` type declaration, `dispatch_api/connectors/outbound.py`:

```python
class ApprovedScheduleWritebackCommand(Protocol-adjacent typed dataclass):
    """Structurally requires an already-gated approved artifact -- never an arbitrary
    SchedulingResult. Carries proposal_id, approval_id, export_id, content_sha256, and the
    already-built typed export rows -- not a raw SchedulingResult, so a caller cannot construct
    one without having gone through the approval+export gate first."""
    proposal_id: uuid.UUID
    approval_id: uuid.UUID
    export_id: uuid.UUID
    content_sha256: str
    schedule_rows: tuple[ScheduleExportRow, ...]
    exception_rows: tuple[ExceptionExportRow, ...]

class WritebackResult(typed dataclass):
    """Shape only -- outcome/typed reconciliation facts a future adapter would return."""
    ...

class ApprovedScheduleWritebackPort(Protocol):
    def write_approved_schedule(
        self, command: ApprovedScheduleWritebackCommand
    ) -> WritebackResult: ...
```

- **No implementation.** No concrete adapter, no vendor API, no webhook, no SFTP, no file share, no
  database sync, no dispatch-system mutation.
- **No caller.** Nothing in `dispatch_api.api`, `dispatch_api.services`, or anywhere else
  constructs or invokes this Protocol. It compiles and is directly unit-testable for its shape
  (mypy `Protocol` structural check on a test-only dummy implementation), nothing more.
- The command type **structurally requires** an already-approved, already-exported artifact
  (`proposal_id` + `approval_id` + `export_id` + `content_sha256` + the already-built typed rows)
  — it is impossible to construct one from a raw `SchedulingResult` alone, so a future caller
  cannot accidentally bypass the approval/export gate merely by having scheduling data in hand.
- The port itself calls nothing — no `optimizer`, no `approval` service, no Google Routes. If a
  future stage needs a routing-freshness gate before invoking this port, that gate belongs in the
  future orchestration layer that calls the port, never inside the port's own (still nonexistent)
  implementation.
- A static test (`test_no_outbound_writeback_caller.py`, mirroring the existing
  `test_controller_boundary_tripwire.py`'s AST-based approach rather than a brittle string grep)
  asserts no module under `dispatch_api/` imports `ApprovedScheduleWritebackPort`/
  `ApprovedScheduleWritebackCommand` except the type-definition module itself and this test file —
  proving there is no concrete implementation or call site, not just asserting it in prose.

---

## 28. Testing plan

**Pure builder tests** (`apps/api/tests/test_exports.py`):

- Approved-generated-proposal export succeeds and matches the exact schema (sections 15/16).
- Approved-simulation export retains `proposal_kind == "simulated"` and the not-executed manifest
  fact.
- Deterministic row ordering — same input twice produces byte-identical serialized output.
- Deterministic ZIP bytes end-to-end (section 10a): same proposal + same approval + same
  `generated_at` + same schema version → identical ZIP bytes and `content_sha256` across two
  separate build calls; ZIP member order, per-entry timestamps, and `external_attr` are all
  asserted, not just the aggregate hash.
- Formula-injection escaping: a `trip_id`/label/`fact_details_json` string starting with each of
  `=`,`+`,`-`,`@` is escaped with a leading `'`; a negative `longitude` and
  `appointment_lateness_seconds` are never escaped (remain numeric); normal text is unmodified.
- UTF-8/non-ASCII labels round-trip correctly (a French-accented location label) including through
  the BOM-prefixed encoding.
- Empty schedule (zero assignments) and empty exceptions (zero unscheduled trips) both produce a
  valid, correctly-headered, zero-data-row CSV, never an error.
- A trip with no `appointment_time` has empty `appointment_time`/`appointment_lateness_seconds`
  cells, never a fabricated `0`.
- An `UnscheduledTripReason` with `source_violation is None` produces empty `fact_code`/
  `explanation_text` cells; `fact_details_json` empty when neither candidate id is present,
  populated (compact, fixed key order) when at least one is.

**HTTP integration tests** (`apps/api/tests/api/test_export_router.py`):

- Approved proposal exports successfully (`200`, correct `Content-Type`/`Content-Disposition`).
- Unapproved proposal → `409 PROPOSAL_NOT_APPROVED`.
- Nonexistent proposal → `404 PROPOSAL_NOT_FOUND`.
- Stale/mismatched `expected_proposal_fingerprint` → `409 PROPOSAL_FINGERPRINT_MISMATCH`;
  mismatched `expected_input_fingerprint` → `409 INPUT_FINGERPRINT_MISMATCH`.
- A new, never-approved proposal derived from the same input (re-`/generate`, a manual override's
  resulting simulation, a CSV-re-import-driven regeneration) does **not** inherit export
  eligibility from an unrelated approved proposal.
- Missing `Idempotency-Key` → `422 IDEMPOTENCY_KEY_REQUIRED`.
- Same key + identical command → regenerates byte-identical bytes, same `export_id`, no second
  `exports` row, no second `schedule_exported` audit event (directly asserted via a row-count
  check).
- Same key + a materially different command (different `expected_proposal_fingerprint`) → `409
  IDEMPOTENCY_KEY_CONFLICT`.
- API error response stays valid JSON on every failure path, including a forced mid-build failure.
- `schedule_exported` audit event written on success (fresh generation only); best-effort
  `schedule_export_failed` written for `PROPOSAL_NOT_APPROVED`.
- `exports` row persisted with the correct `content_sha256` (matching a fresh hash of the actually
  downloaded bytes), `proposal_id`, `approval_id`, `generated_at`.
- Forced persistence failure after byte generation rolls back cleanly (`500
  EXPORT_PERSISTENCE_FAILED`), no orphaned `exports` row, idempotency claim left unsettled.
- No optimizer/`independent_validator`/`explanations`/re-approval call from the router — enforced
  by the existing `test_controller_boundary_tripwire.py` static check.

**Migration + PostgreSQL** (`apps/api/tests/api/test_migrations.py` extended;
`apps/api/tests/api/live_db/test_exports_postgres.py`, opt-in `live_db`), run before closeout:

1. `0003 -> 0004 -> 0003 -> 0004` upgrade/downgrade cycle.
2. `exports.proposal_id -> proposals` FK actually enforced (dangling reference raises
   `IntegrityError`).
3. `exports.approval_id -> approvals` FK actually enforced.
4. A successful export atomically persists the `exports` row + audit event + settled idempotency
   record together.
5. The persisted `content_sha256` exactly matches a fresh SHA-256 of the returned bytes.
6. Same-key/same-command replay creates no duplicate `exports` row.
7. Same-key/different-command returns `409 IDEMPOTENCY_KEY_CONFLICT`.
8. A forced mid-persistence failure rolls back with no orphan `exports` row and the idempotency
   claim remains unsettled (clean retry).
9. The approved-only gate (`PROPOSAL_NOT_APPROVED`) is proven against real persisted PostgreSQL
   data, not just SQLite.

**Frontend** (`apps/web/tests/components/ExportPanel.test.tsx`, `Workspace.test.tsx` extended):

- Export action is absent for an unapproved proposal, present for an approved one.
- Successful export triggers a download with the correct filename; a typed API error renders the
  existing `ErrorAlert`.
- The routing-readiness caveat text is present next to the Export action.
- A simulated-and-approved proposal's Export panel coexists with the existing "Simulation — not
  executed" badge.

**Outbound port** (`apps/api/tests/test_outbound_port_no_connection.py`): a static AST-based test
(not a brittle string grep) proving no module under `dispatch_api/` other than the type-definition
module itself imports/calls `ApprovedScheduleWritebackPort`.

---

## 29. Explicitly not built this stage

- XLSX, PDF, or any format beyond CSV/ZIP/JSON-manifest.
- Object storage / persisted file bytes.
- Vendor-specific export format, external system sync, SFTP, email delivery.
- Digital signatures on export content.
- Background/async export jobs, bulk export across multiple proposals in one call.
- Any concrete implementation, adapter, or call site for the outbound write-back port.
- Routing-snapshot capture or freshness verification.
- Export revocation, export history/retrieval UI, a `GET /exports/{export_id}` endpoint.
- Authentication/authorization, agent/MCP access.

---

## 30. File-by-file implementation plan

Backend:

- `apps/api/src/dispatch_api/services/exports_types.py` (new) — `ScheduleExportRow`,
  `ExceptionExportRow`, `ExportManifest` dataclasses; `EXPORT_SCHEMA_VERSION` constant.
- `apps/api/src/dispatch_api/services/exports.py` (new) — `build_approved_schedule_export()`,
  `build_exception_report_export()`, `build_export_manifest()` — pure.
- `apps/api/src/dispatch_api/services/exports_csv.py` (new) — CSV row serialization,
  formula-injection escaping helper.
- `apps/api/src/dispatch_api/services/exports_zip.py` (new) — deterministic ZIP assembly.
- `apps/api/src/dispatch_api/connectors/outbound.py` (new) — the Q5 Protocol/typed contract only.
- `apps/api/src/dispatch_api/api/errors.py` — add `proposal_not_approved()`,
  `export_invalid_approval_state()`, `export_generation_failed()`, `export_persistence_failed()`.
- `apps/api/src/dispatch_api/api/dto/exports.py` (new) — `ExportRequestDTO`, response header DTO
  if needed.
- `apps/api/src/dispatch_api/api/persistence/models.py` — add `ExportRow`.
- `apps/api/src/dispatch_api/api/persistence/repository.py` — add `insert_export()`,
  `get_export(session, export_id)`.
- `apps/api/src/dispatch_api/api/routers/exports.py` (new) — the one new endpoint.
- `apps/api/src/dispatch_api/api/app.py` — register the new router.
- `apps/api/migrations/versions/0004_add_exports.py` (new).
- `apps/api/tests/test_exports.py`, `apps/api/tests/api/test_export_router.py`,
  `apps/api/tests/api/live_db/test_exports_postgres.py`,
  `apps/api/tests/test_outbound_port_no_connection.py` (new).
- `apps/api/tests/api/test_migrations.py` — extend `_TABLES`.
- `apps/api/openapi.json` — regenerated via `scripts/export_openapi.py`.

Frontend:

- `apps/web/src/lib/api/exports.ts` (new) — the blob-download fetch wrapper.
- `apps/web/src/components/workspace/ExportPanel.tsx` (new).
- `apps/web/src/components/workspace/Workspace.tsx` — render `<ExportPanel>` gated on approval.
- `apps/web/src/types/workspace.ts` — add `requestStatus.export`.
- `apps/web/src/lib/state/WorkspaceContext.tsx` / `useWorkspace.ts` — wire the export action.
- `apps/web/src/lib/api/types.ts` — regenerated via `pnpm gen:api-types`.
- `apps/web/tests/components/ExportPanel.test.tsx` (new); `Workspace.test.tsx` extended.

---

## 31. Allowed paths

```text
apps/api/src/dispatch_api/services/exports_types.py
apps/api/src/dispatch_api/services/exports.py
apps/api/src/dispatch_api/services/exports_csv.py
apps/api/src/dispatch_api/services/exports_zip.py
apps/api/src/dispatch_api/connectors/outbound.py
apps/api/src/dispatch_api/api/errors.py
apps/api/src/dispatch_api/api/dto/exports.py
apps/api/src/dispatch_api/api/persistence/models.py
apps/api/src/dispatch_api/api/persistence/repository.py
apps/api/src/dispatch_api/api/routers/exports.py
apps/api/src/dispatch_api/api/app.py
apps/api/migrations/versions/0004_add_exports.py
apps/api/tests/test_exports.py
apps/api/tests/api/test_export_router.py
apps/api/tests/api/live_db/test_exports_postgres.py
apps/api/tests/test_outbound_port_no_connection.py
apps/api/tests/api/test_migrations.py
apps/api/openapi.json
apps/web/src/lib/api/exports.ts
apps/web/src/components/workspace/ExportPanel.tsx
apps/web/src/components/workspace/Workspace.tsx
apps/web/src/types/workspace.ts
apps/web/src/lib/state/WorkspaceContext.tsx
apps/web/src/lib/state/useWorkspace.ts
apps/web/src/lib/api/types.ts
apps/web/tests/components/ExportPanel.test.tsx
apps/web/tests/components/Workspace.test.tsx
docs/specs/exports.md
```

No file outside this list is touched. No change to `optimizer.py`, `constraints.py`,
`independent_validator.py`, `explanations.py`, `services/approval.py`,
`services/approval_types.py`, `services/comparison.py`, `overrides.py`, or any existing migration.

---

## 32. Verification commands

```bash
cd apps/api && uv run ruff format --check .
cd apps/api && uv run ruff check .
cd apps/api && uv run mypy
cd apps/api && uv run pytest
cd apps/api && DISPATCH_TEST_POSTGRES_URL=... uv run pytest -m live_db   # opt-in, local PostgreSQL
cd apps/web && pnpm test
cd apps/web && pnpm lint
cd apps/web && pnpm exec tsc --noEmit
cd apps/web && pnpm build
```
