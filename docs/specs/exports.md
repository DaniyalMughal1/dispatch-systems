# Exports Stage — Approved Schedule and Exception Report Export

## Status

**DRAFT — not yet approved. Do not implement.** This is the first draft for the `exports` stage
(`docs/BUILD_PLAN.md` `current_stage: "exports"`). It proposes decisions and asks explicit
questions; nothing here is authorized until a human approves it, per
`docs/DEVELOPMENT_WORKFLOW.md` step 6.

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
gap, still open). This stage does not solve the routing-snapshot gap; BUILD_PLAN does not require
it for export correctness (see section 1).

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
   `csv-import`, `docs/specs/csv-import.md` Q6: "any future CSV/XLSX export intended for
   spreadsheet opening must explicitly mitigate formula injection at that boundary.")

**Explicitly NOT required by BUILD_PLAN for this stage** (do not assume these):

- PDF, XLSX, or any format beyond what an operator can open in a spreadsheet program. BUILD_PLAN
  says "operator-usable format," not a specific format — CSV satisfies that and matches the
  existing connector architecture (the CSV import connector already established CSV as this
  product's spreadsheet interchange format).
- Vendor-specific write-back or actually connecting the outbound port (item 2 says "do not yet
  connect").
- Routing-snapshot binding. The still-open item "Bind every persisted/approved operational
  proposal to its exact `proposal_fingerprint` and the relevant persisted input/external-data/
  routing-snapshot versions..." is a **different**, still-unowned checklist item (currently
  correctly parked for "before any approved proposal can drive consequential operational
  execution/write-back/**export**"). Read literally, that sentence *names* export as one of the
  future things that will eventually need routing freshness. This spec takes the position that
  a **file download an operator manually reviews before acting on** is not the same class of
  action as autonomous write-back/execution — CLAUDE.md's non-negotiable boundary is about
  autonomous consequential action, and a human-triggered CSV a dispatcher opens and reads is not
  that. This export capability does not claim routing freshness, and every export's own metadata
  says so explicitly (section 8). **This is a judgment call, not a settled fact — flagged as Q1
  below.**
- Approval and execution-outcome audit facts' execution half (BUILD_PLAN: "this item stays
  unchecked because the execution-outcome half still has no capability to audit") — export is not
  execution; nothing here closes that item.

**Minimum required V1 export capability, per this inventory**: a way for an operator to get an
approved schedule and its exception report out of the product in a format they can open in a
spreadsheet program, truthfully labelled, gated on exact proposal approval. Item 2 (the outbound
port) is addressed separately and minimally in section 27, since it was not part of the detailed
brief driving this draft.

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
  `SchedulingRequestRow.canonical_request_json`. To include location/appointment-time columns,
  the export builder must also load the `SchedulingRequestRow` and reconstruct it via the
  already-existing `scheduling_request_from_json()` (`api/dto/scheduling_request.py`, built for
  manual-overrides' baseline reconstruction) and match trips by `trip_id`.
- **Lateness**: `SchedulingExplanation.assignment_explanations[].facts[]` — a
  `ScheduledTripFact` with `code == ScheduledFactCode.APPOINTMENT_LATENESS` and
  `lateness_seconds: int`, present only for a trip that had `appointment_time` set. No lateness
  fact exists for a trip without an appointment time — never fabricate one.
- **Proposal identity**: `kind` (`"generated"`/`"simulated"`), `proposal_id`, `proposal_version`,
  `proposal_fingerprint`, `input_fingerprint` — all on `ProposalRow`/`ScheduleMetadata`.

### Unscheduled trips / exceptions

`SchedulingResult.exceptions: list[SchedulingException]` (`trip_id`,
`violated_constraints: list[ConstraintViolation]`) and, with richer typed detail,
`SchedulingExplanation.exception_explanations[].reasons[]` — a `UnscheduledTripReason`:
`code: UnscheduledReasonCode`, `trip_id`, `candidate_driver_id`/`candidate_vehicle_id` (nullable),
`source_violation: ConstraintViolation | None`.

- **Deterministic reason codes**: `UnscheduledReasonCode` — 9 values (`INSUFFICIENT_SEAT_CAPACITY`
  … `GLOBAL_SCHEDULING_CONTENTION`). Backend-typed, stable string values via `.value`.
- **Safe deterministic explanation text that already exists, server-side**:
  `ConstraintViolation.message` — a plain string built entirely inside `dispatch_api/
  constraints.py` (e.g. `f"No travel estimate for {origin!r} -> {destination!r}: {exc.reason}"`),
  present only when `source_violation` is not `None` (a `GLOBAL_SCHEDULING_CONTENTION` or
  `NO_FEASIBLE_PAIRING` meta-code may have no single `source_violation`). This is **not** the
  same thing as `apps/web`'s `UNSCHEDULED_REASON_LABELS` table — that is a frontend-only static
  lookup and is presentation, not backend fact; reusing it here would duplicate a display concern
  into the backend. The export uses only `ConstraintViolation.message`, never a copy of the
  frontend's label table. No new explanation text is generated by this stage — no inference
  beyond what `constraints.py` already produced during scheduling.

### What is *not* available, so cannot be exported

- Original CSV source IDs / import provenance beyond the canonical `TripId`/`VehicleId`/
  `DriverId` already in the request — `ImportProvenance`/`RowProvenance` is not durably
  persisted (still-open checklist item). Exports use only canonical IDs, truthfully.
- A routing/`TravelEstimate` snapshot — never persisted anywhere (see the core principle above).
- Any authenticated actor identity — `actor_id` is `NULL` everywhere; an export cannot claim who
  approved or exported beyond what `ApprovalRow`/audit already record (which is nothing, today).

---

## 3. V1 export formats

**Recommended: CSV only.** Two logical documents:

- **A. Approved schedule CSV** — one row per scheduled assignment.
- **B. Exception/unscheduled report CSV** — one row per unscheduled-trip reason.

No XLSX, PDF, or generic JSON-schedule download — none is required by BUILD_PLAN (section 1), CSV
is the format this product has already standardized on for spreadsheet interchange (the CSV
import connector), and it needs no new dependency (Python's `csv` stdlib module is already used
by `dispatch_api/connectors/csv/importer.py`).

**Bundling**: see section 17 — a small **manifest** (metadata + the routing-readiness disclaimer)
is also produced. Whether A+B+manifest ship as one ZIP or as separate downloads is Q2 below.

---

## 4. Approved-only vs. preview exports

**Recommended: A — operational export requires exact approval. No downloadable preview/unapproved
export is built.**

- The operational export endpoint (section 18) always requires
  `require_exact_proposal_approval(...)` to pass for the proposal being exported. There is no
  "export a preview" mode, flag, or endpoint for an unapproved proposal.
- The frontend already lets an operator inspect an unapproved proposal's full schedule/exceptions
  on-screen (`ScheduleView`/`UnscheduledView`) — nothing here removes or weakens that. Only a
  *downloadable file* is gated on approval.

**Why**: a downloaded file is portable — it can be emailed, printed, or forwarded, and easily
loses the on-screen context ("Simulation — not executed," fingerprints, the fact that it was never
approved) that makes its status legible in the app. A preview CSV sitting in someone's Downloads
folder six weeks from now, disconnected from that context, is exactly the kind of artifact that
gets mistaken for an operational schedule. Gating the download itself on approval, not just the
in-app label, removes that failure mode instead of merely warning about it. This matches
CLAUDE.md's "human approval gates consequential actions" principle applied to the one output of
this stage that leaves the app's context entirely.

No concrete pilot/operator need for an unapproved-preview file has been identified. If one
surfaces, it is new scope requiring its own approval, not built speculatively now.

---

## 5. Simulation export semantics

**Yes — an approved simulation may be exported**, exactly as an approved generated proposal can.

- The gate is identical either way: `require_exact_proposal_approval()` for the proposal being
  exported, regardless of `kind`.
- The export's manifest (section 17) always carries `proposal_kind` (`"generated"`/`"simulated"`)
  verbatim, and — when `kind == "simulated"` — an explicit `"Simulation — not executed"` fact,
  worded identically to the frontend's own existing badge text
  (`apps/web/src/components/workspace/ProposalBadge.tsx`). A simulation is never silently
  relabelled as a generated/operational schedule anywhere in the export.
- No separate schema, column, or file for simulated vs. generated exports — the same schedule/
  exception CSV schemas apply to both; only the manifest's `proposal_kind` and (for a simulation)
  the added not-executed fact differ.

---

## 6. Export service boundary

New pure module, `dispatch_api/services/exports.py` (plus a `exports_types.py` shape-only module,
mirroring `comparison.py`/`comparison_types.py`'s and `approval.py`/`approval_types.py`'s existing
split):

```text
trusted, already-loaded proposal + trip data (Trip locations/appointment times from the
reconstructed SchedulingRequest) + trusted, already-checked ApprovalFact
        |
build_approved_schedule_export(...)  -> tuple[ScheduleExportRow, ...]   (typed rows, not bytes)
build_exception_report_export(...)   -> tuple[ExceptionExportRow, ...]  (typed rows, not bytes)
build_export_manifest(...)           -> ExportManifest                  (typed metadata)
        |
(separate, format-specific) CSV serializer -- dispatch_api/services/exports_csv.py
        |
deterministic bytes
```

- **Pure, no I/O, no database session, no scheduling/optimizer/simulation call, no LLM** — same
  discipline as `compare_proposals`/`approve_proposal`. Callers (the HTTP router) are responsible
  for loading the canonical proposal, the reconstructed request, and calling
  `require_exact_proposal_approval()` *before* calling anything in this module — this module
  itself does not call the approval service (mirrors `compare_proposals` never calling
  `validate_schedule` itself; the gate is the caller's job, not embedded inside the pure builder).
- Row-shape functions (`build_approved_schedule_export`/`build_exception_report_export`) are kept
  separate from CSV serialization (`exports_csv.py`) so a future non-CSV format would only need a
  new serializer, never a change to what data is in an export — this is the one place this draft
  adds a real (not speculative) seam, because BUILD_PLAN's own title ("Exports **and approved
  write-back port**") signals more export-adjacent work is coming, and the two responsibilities
  (what data / what bytes) are already naturally separable with zero extra code.
- No optimizer call, no re-simulation, no re-validation — the export reads only what
  `generate_schedule`/`simulate_schedule` already produced and what `approve_proposal` already
  recorded.

---

## 7. Approval gate — enforced exactly as specified

Server-side only, never trusting client-submitted schedule/approval/explanation data:

1. Router loads `proposal_row = get_proposal(session, proposal_id)`. `None` → `404
   PROPOSAL_NOT_FOUND` (existing error, reused verbatim).
2. Router loads `approval_row = get_approval_by_proposal_id(session, proposal_id)`. `None` → new
   `409 PROPOSAL_NOT_APPROVED` (expected, caller-facing case — this proposal genuinely has no
   approval yet).
3. Router constructs an `ApprovalFact` from `approval_row`'s columns (mirrors how the frontend
   already reconstructs `ApprovalResponseDTO` from the same row shape) and calls
   `require_exact_proposal_approval(fact, proposal_id=proposal_id,
   expected_proposal_fingerprint=proposal_row.proposal_fingerprint,
   expected_input_fingerprint=proposal_row.input_fingerprint, correlation_id=...)`.

   Because `proposals` rows are immutable and never updated, and `approve_proposal()` only ever
   wrote `approval_row` after matching it against this exact `proposal_row` at approval time, this
   third check can only fail if persisted state has been corrupted — it is **defensive integrity
   insurance, not the expected-case gate** (step 2 is). A failure here maps to a new `500
   EXPORT_INVALID_APPROVAL_STATE`, mirroring the existing `InvalidProposalForComparisonError ->
   500 COMPARISON_INVALID_PROPOSAL_STATE` precedent (`api/errors.py`) exactly — a defensive
   500, not a 409, because only canonically reloaded, already-persisted rows ever reach it.
4. Only after step 3 succeeds does the router call the pure builders in section 6.

The export endpoint does **not** accept client-submitted `expected_proposal_fingerprint`/
`expected_input_fingerprint` request fields the way `/approve` does — there is nothing for a
caller to state an expectation about; the server already knows the canonical identity from
`proposal_row` itself. (This is a deliberate difference from `/approve`'s contract, worth a human
confirming — see Q3.)

---

## 8. Routing-readiness disclaimer

**Recommendation: manifest-file metadata, not per-row CSV columns, not a scary banner on every
row.** One field for the machine-checkable fact, one field for the human sentence:

```text
routing_snapshot_bound: false
routing_disclaimer: "Human-approved exact proposal; routing freshness not independently verified."
```

Placed once in the manifest (section 17), never repeated per CSV row (that would be noisy and
would not fit CSV's flat row shape any better the second, third, or four-hundredth time). The
frontend additionally shows a one-line version of the same disclaimer next to the Export action
itself (section 20) — belt-and-suspenders, since the manifest lives inside a ZIP the operator may
not open, while the in-app text is seen before every click. Never written: "execution ready,"
"routing verified," "dispatch ready," or any synonym.

---

## 9. Export identity

**Yes — `export_id: UUID`, minted server-side, one per export request.** Kept fully distinct from:

- `correlation_id` — request-tracing identity, already exists.
- `Idempotency-Key` — see section 11 (this stage recommends none for export).
- `proposal_id` / `approval_id` — identify the thing being exported and the fact authorizing it.
- `execution_id` — still does not exist anywhere in this codebase; not invented here.

`export_id` is never used as, or substituted for, `approval_id`.

---

## 10. Export persistence

**Recommendation: A — persist export metadata + audit only. Never persist file bytes; no object
storage.** The file is regenerated deterministically on demand from already-immutable persisted
data (proposal + approval); there is nothing to durably store that isn't already durably stored
elsewhere, except the fact that an export happened.

**Why a new table, not just `audit_events`**: `AuditEventRow` (`api/persistence/models.py`) has no
column for `export_id`, `export_type`, or `content_sha256`, and no generic `details` JSON column
to carry them either. Extending `audit_events`' schema for one narrow new fact type would be a
wider change than adding one small table — the same call already made for `approvals` and
`manual_overrides` rather than overloading `audit_events`. New table, migration `0004`:

```text
exports
  export_id            UUID PK
  proposal_id           UUID FK -> proposals.proposal_id
  approval_id           UUID FK -> approvals.approval_id
  export_type           TEXT       ("schedule_and_exceptions_zip", see section 18)
  export_schema_version TEXT       ("v1")
  generated_at           TIMESTAMPTZ
  correlation_id         TEXT
  content_sha256         TEXT       (of the exact bytes returned to the caller)
  outcome                TEXT       ("success" | "failure")
```

No `UNIQUE(proposal_id)` — an operator may legitimately export the same approved proposal more
than once (e.g. re-downloading later); each attempt gets its own `export_id` row. No `actor_id`
column is added beyond the existing `NULL`-everywhere pattern (no auth yet).

---

## 11. Idempotency

**Recommendation: no `Idempotency-Key` mechanism for export — genuinely different from
`/approve`/`/overrides/simulate`, not an oversight.**

Both existing required-idempotency endpoints protect a **uniqueness invariant that a duplicate
request could violate** (`approvals.proposal_id UNIQUE`; one `manual_overrides` trace per
operator command). Export has no such invariant: repeating the same export request is expected,
harmless, and — because the builder is pure and deterministic over immutable inputs — produces
byte-identical file content every time (proven by a determinism test, section 28). A second
`exports` row for a retried request is not a duplicate-side-effect bug; it is an accurate second
record that the operator (or a retried client) asked for the file again. Building full
claim/replay/conflict semantics here would be inventing idempotency machinery to protect an
invariant that does not exist — the opposite of the "do not invent a second idempotency
mechanism" instruction, applied by recognizing this operation does not need the first one either.

This is a real divergence from the two most recent stages' pattern and is flagged for explicit
confirmation — Q4 below.

---

## 12. Audit model

Reuses `insert_audit_event()` unchanged (no schema change): `event_type="schedule_exported"`
(success) / `"schedule_export_failed"` (best-effort, failure path only — mirrors `approval.py`'s
router's own `_best_effort_failure_audit` pattern, called for the expected-case failures:
`PROPOSAL_NOT_APPROVED`; not called for `404`, matching the existing precedent that a not-found
lookup is not itself audited). Populates `proposal_id`, `proposal_version`, `proposal_fingerprint`,
`input_fingerprint`, `correlation_id`, `outcome`, `error_code` — every field `audit_events`
already has room for. `actor_id` stays `NULL`.

`export_id`/`approval_id`/`content_sha256` cannot be represented in `audit_events` (no columns for
them — see section 10) — the `exports` table itself is the durable trace carrying that
identity, joinable back to `proposal_id`/`correlation_id`. This does **not** close the still-open
"approval and execution-outcome audit facts" checklist item — export is neither approval nor
execution, and that item's execution half stays exactly as unchecked as it already is.

---

## 13. CSV formula-injection policy

Applies **only to the rendered CSV representation**, never mutating any canonical persisted or
domain value (mirrors the CSV *import* connector's own "never mutate inbound values" stance,
applied symmetrically at the opposite boundary, per `docs/specs/csv-import.md` Q6).

**Rule**: for every CSV cell whose source field's canonical type is **string/text** (not an
`int`/`float`/`datetime`/enum-rendered-as-its-own-fixed-value), if the cell's string value's first
character is one of `= + - @`, prefix the cell with a single leading apostrophe (`'`) before
writing it. This is the same escaping approach spreadsheet-injection guidance (OWASP) commonly
recommends and is trivially reversible by a human reader (Excel/Sheets render a leading `'` as
"this is text," not as part of the value) — no character is deleted, and canonical data is never
touched, only the exported byte representation.

**Which columns this can ever apply to** (from the schemas in sections 15/16): `trip_id`,
`driver_id`, `vehicle_id`, `pickup_location_label`, `dropoff_location_label`, `reason_code`,
`constraint_type`, `explanation`, `candidate_driver_id`, `candidate_vehicle_id`, manifest `note`.
None of these are ever numeric.

**Which columns this must never apply to**: `scheduled_pickup_time`/`scheduled_dropoff_time`/
`appointment_time` (ISO-8601 datetime strings — a leading `-` would only occur inside a malformed
value, which cannot occur here since these come from real `datetime` objects via `.isoformat()`,
never free text), `appointment_lateness_seconds` (an `int`, may legitimately be written with a
sign only if a future change ever allowed a negative value — today `lateness_seconds` is always
`>= 0` per `explanations.py`, but the column stays numeric-typed regardless, never re-typed as a
string merely because CSV itself has no native numeric type — the escaping check is applied by
*source field type*, not by inspecting the rendered string, so a numeric field's leading `-` is
never mistaken for an injection prefix), `pickup_latitude`/`pickup_longitude`/
`dropoff_latitude`/`dropoff_longitude` (floats — Canadian longitudes are legitimately negative,
e.g. `-79.38`; these are written as real numeric cells, never escaped).

Direct unit tests (section 28) cover: a `trip_id`/`label` starting with each of `=`,`+`,`-`,`@` is
escaped; a negative `longitude` and a `0`-or-negative-looking numeric field are never escaped; a
normal alphanumeric ID is never modified.

---

## 14. CSV serialization rules

- Python stdlib `csv` module (`csv.writer`), already used by the import side of this codebase —
  no `pandas`, no new dependency.
- **Encoding**: UTF-8 with a BOM (`utf-8-sig`) — Excel on Windows (the realistic operator
  environment) mis-detects encoding and mangles non-ASCII characters (accented names, French
  labels — plausible for a Canadian operator) without a BOM; Google Sheets and modern
  Excel/Numbers all handle a UTF-8 BOM transparently.
- **Newlines**: the `csv` module's own default `\r\n` line terminator (RFC 4180), written to an
  in-memory `io.StringIO` opened without translating newlines, then encoded to bytes — the
  standard, already-idiomatic way to use `csv.writer` for an in-memory buffer.
- **Column ordering**: fixed, stable, defined by the schemas below — never derived from dict
  iteration order or any other non-deterministic source.
- **Row ordering**: schedule CSV sorted by `(driver_id, vehicle_id, scheduled_pickup_time,
  trip_id)` — mirrors `apps/web`'s own `ScheduleView.tsx` grouping-by-pairing convention exactly,
  with `trip_id` as a final deterministic tiebreak. Exception CSV sorted by `(trip_id,
  reason_code)`. Both proven byte-identical across repeated calls for the same input by a
  determinism test.
- **Timestamps**: `datetime.isoformat()` — identical convention to `canonicalize()`
  (`services/canonical.py`) and every existing DTO, e.g. `"2026-08-31T12:00:00+00:00"`.
- **Enums**: `.value` (lowercase snake_case), matching every existing convention in this codebase.
- **Empty/null**: empty string `""` — the standard, unambiguous CSV convention; no invented
  sentinel like `"N/A"` or `"null"`.

---

## 15. Schedule CSV schema — exact V1 columns

One row per scheduled `Assignment`. Proposal-level facts (`proposal_id`, `proposal_kind`,
`approval_id`) are **not** repeated per row — they live once in the manifest (section 17),
avoiding the duplication the brief explicitly asked to avoid.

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

Every value is sourced directly from a persisted/reconstructed field — nothing is
reverse-engineered or guessed. `trip_id`-to-`Trip` matching uses the reconstructed
`SchedulingRequest` for the proposal's own `input_fingerprint` (section 2); a trip referenced by
an `Assignment` that cannot be found in the reconstructed request is an internal integrity defect
(should be structurally impossible — `Assignment.trip_id` always comes from the same request the
schedule was computed against), mapped to the same defensive `500
EXPORT_INVALID_APPROVAL_STATE`-class handling as section 7's integrity check, never silently
skipped.

**Driver/vehicle manifest view** (item 17 of the brief): no separate manifest/grouping export is
built. `apps/web`'s existing `ScheduleView.tsx` already groups on-screen by `driver_id`/
`vehicle_id`; the same grouping is trivially reproducible by sorting/filtering this one CSV in a
spreadsheet program (sort by `driver_id`, or use a pivot). BUILD_PLAN's stage title says
"schedules and exception reports," not "driver manifests" — a second export artifact for a need
already satisfiable by sorting the first one would be speculative.

---

## 16. Exception report CSV schema — exact V1 columns

**One row per `UnscheduledTripReason`** (per reason, not per trip) — a trip can have more than one
violated constraint/reason; collapsing them into one cell per trip would either lose information
or require inventing a multi-value cell convention. One row per reason keeps every cell a single
scalar, matching the backend's own granularity exactly.

| Column | Source | Type |
|---|---|---|
| `trip_id` | `UnscheduledTripReason.trip_id` | string |
| `reason_code` | `UnscheduledTripReason.code.value` | string |
| `constraint_type` | `source_violation.constraint_type.value`, if present | string or empty |
| `explanation` | `source_violation.message`, if present | string or empty |
| `candidate_driver_id` | `UnscheduledTripReason.candidate_driver_id`, if present | string or empty |
| `candidate_vehicle_id` | `UnscheduledTripReason.candidate_vehicle_id`, if present | string or empty |

No inferred/synthesized explanation text — when `source_violation` is `None` (the
`GLOBAL_SCHEDULING_CONTENTION`/`NO_FEASIBLE_PAIRING` meta-codes can lack one), `constraint_type`
and `explanation` are empty, never backfilled with invented prose.

---

## 17. Manifest file

A small JSON metadata document, distinct in kind from the excluded "download the whole schedule
as JSON" format — this is ~14 scalar fields describing the export, not a serialization of the
`SchedulingResult`/`SchedulingExplanation` domain objects.

```json
{
  "export_id": "…",
  "export_schema_version": "v1",
  "proposal_id": "…",
  "proposal_version": 1,
  "proposal_kind": "generated",
  "proposal_fingerprint": "…",
  "input_fingerprint": "…",
  "approval_id": "…",
  "approved_at": "2026-08-31T12:00:00+00:00",
  "approval_note": null,
  "exported_at": "2026-08-31T13:00:00+00:00",
  "scheduled_trip_count": 30,
  "unscheduled_trip_count": 0,
  "routing_snapshot_bound": false,
  "routing_disclaimer": "Human-approved exact proposal; routing freshness not independently verified."
}
```

Every field is truthfully derivable from already-loaded data (`ProposalRow`, `ApprovalRow`, the
built row counts) — nothing invented. `scheduled_trip_count`/`unscheduled_trip_count` are the
lengths of the two row lists just built, included because they cost nothing and let an operator
sanity-check the file without opening both CSVs.

---

## 18. API design

**`POST /v1/schedules/{proposal_id}/exports`**, `operation_id="exportScheduleV1"`.

Request body (typed, `extra="forbid"`, forward-extensible without a breaking shape change):

```json
{"export_type": "schedule_and_exceptions_zip"}
```

`export_type` is a `Literal["schedule_and_exceptions_zip"]` with that value as the default — V1
supports exactly one export type; a request omitting the field gets the same behavior. An
unrecognized value → `422 EXPORT_TYPE_UNSUPPORTED` (mirrors `OVERRIDE_UNSUPPORTED`'s existing
naming pattern), not silently ignored. This avoids generic file-format negotiation while staying
typed and not requiring a request-shape migration if a second `export_type` is approved later.

**Response, success**: `200`, `Content-Type: application/zip`, the ZIP bytes described in
section 19/Q2, `Content-Disposition: attachment; filename="dispatch-export-{proposal_id}.zip"`.
`200`, not `201` — nothing retrievable-by-URL is "created" (there is deliberately no `GET
/exports/{export_id}`, matching the same no-speculative-retrieval-surface precedent as proposal
history), even though an `exports` row is durably persisted for traceability (section 10).

**No `GET`/history/list endpoint** — same precedent as proposals/approvals/manual-overrides: no
retrieval surface until a real need justifies one.

Alternatives considered and rejected: a generic content-negotiated `/export?format=csv|zip`
(rejected — the brief explicitly excludes generic format negotiation); a `GET` with the export
type as a query parameter (rejected — this is a consequential, audited, gated operation with a
request body shape that will likely grow, `POST` fits the existing precedent set by
`/approve`/`/overrides/simulate`, both `POST`).

---

## 19. Content-Disposition / filename

`attachment; filename="dispatch-export-{proposal_id}.zip"` — `proposal_id` is a server-generated
UUID (never client-supplied free text), so the filename is always ASCII-safe and injection-free by
construction; no sanitization logic is needed beyond using the UUID's own `str()` form, which the
codebase already does everywhere else (`str(proposal_id)`).

---

## 20. Frontend UX

`apps/web` adds one new panel, `ExportPanel.tsx`, rendered in the "3. Inspect" card
(`Workspace.tsx`) **only when `state.approvals[inspectedProposal.proposal_id]` exists** — the
exact same gating expression already used for `<ApprovedBadge />`. An unapproved proposal shows no
Export action at all (not a disabled one) — matching the "do not show Export on an unapproved
proposal as if operational use is permitted" instruction literally; a disabled-but-visible button
would still visually suggest export is the next available step.

- One-click "Export" button (no two-step confirmation needed — unlike `/approve`, an export has
  no durable side effect an operator would want to undo or double-check first; it is a read/
  download action, not a state-changing one).
- A one-line caveat rendered next to the button, reusing the same disclaimer text as the manifest
  (section 8): *"Human-approved exact proposal; routing freshness not independently verified."*
- When the inspected proposal's `kind === "simulated"`, the existing `<ProposalBadge>`'s
  "Simulation — not executed" text stays visible exactly as today — the Export panel adds nothing
  that could be read as overriding it.
- **Backend remains authoritative**: this gating is UX convenience only. If frontend state is
  stale (e.g. two tabs), the backend's own gate (section 7) still enforces `409
  PROPOSAL_NOT_APPROVED` — the frontend never treats "the button is visible" as proof of approval.

---

## 21. Frontend download handling

`apiRequest<T>()` (`lib/api/client.ts`) always calls `response.json()` — it cannot be reused
as-is for a binary response. New `lib/api/exports.ts` with its own small fetch wrapper:

```text
1. fetch(`/api/v1/schedules/${proposalId}/exports`, jsonInit({export_type: "..."}))
2. if !response.ok: parse the JSON error body through the SAME typed ApiError path apiRequest
   already uses (never attempt to parse an error response as a blob) -- satisfies "API error
   response remains JSON on failure" even on this binary-response endpoint.
3. if response.ok: response.blob(), read the filename from Content-Disposition (fallback to a
   client-computed "dispatch-export-{proposalId}.zip" if the header is ever missing/malformed),
   create a temporary object URL, trigger it via a programmatic <a download>, then revoke the URL.
4. No blob content is ever written to localStorage/sessionStorage.
```

Loading state: a `RequestStatus` field (`export`) added to `WorkspaceState.requestStatus`,
identical pattern to `approve`/`override`. A typed error re-uses the existing `ErrorAlert`
rendering already shared by every other action.

---

## 22. Export schema version

**Yes: `EXPORT_SCHEMA_VERSION = "v1"`**, a module constant in `dispatch_api/services/
exports_types.py`, recorded on the manifest (`export_schema_version`) and the `exports` table row.
Kept fully distinct from: the HTTP `/v1` path version, `FINGERPRINT_SCHEMA_VERSION`,
`COMPARISON_SCHEMA_VERSION`, `OBJECTIVE_SET_IDENTIFIER`, and the Alembic migration revision (`0004`)
— five different, independently-versioned surfaces, matching this codebase's existing discipline
of never conflating them (`docs/PROJECT_DECISIONS.md`'s "Scheduling API" section already states
this precedent for the first three).

---

## 23. Content hash

`hashlib.sha256(zip_bytes).hexdigest()` computed over the **exact bytes returned to the caller**
(the final ZIP), stored as `exports.content_sha256`. This proves content identity for later
comparison/audit ("was this the file we actually sent"), not authenticity — no signing, no
certificate, matching the same "content-identity only, not a security mechanism" framing already
used for `proposal_fingerprint`/`input_fingerprint`.

---

## 24. External source IDs / provenance

Exports use only canonical `TripId`/`VehicleId`/`DriverId` — the same IDs already visible
everywhere else in the product. No attempt is made to reconstruct original CSV filenames, row
numbers, or source-system IDs, because `ImportProvenance`/`RowProvenance` was never durably
persisted (still-open checklist item, unchanged by this stage). The export never claims
reconciliation-grade source provenance it cannot actually produce.

---

## 25. Error model

| Code | Status | Case |
|---|---|---|
| `PROPOSAL_NOT_FOUND` | 404 | reused verbatim from the existing error set |
| `PROPOSAL_NOT_APPROVED` | 409 | new — no approval exists for this exact proposal |
| `EXPORT_TYPE_UNSUPPORTED` | 422 | new — unrecognized `export_type` |
| `EXPORT_INVALID_APPROVAL_STATE` | 500 | new, defensive — section 7's integrity self-check failed; should be unreachable |
| `EXPORT_GENERATION_FAILED` | 500 | new — an unexpected failure while building rows/serializing bytes |
| `EXPORT_PERSISTENCE_FAILED` | 500 | new — bytes were generated but the `exports`/audit row could not be committed (section 26) |
| `INTERNAL_ERROR` | 500 | existing catch-all |

Every case raises the existing `ApiError`/`ApplicationServiceError` types, handled by `app.py`'s
existing global exception handlers (`_handle_api_error`, etc.), which **always** return
`JSONResponse` regardless of what the success path of the same route would have returned — this
endpoint never streams partial bytes, so an error can never corrupt a partially-sent file: the
full ZIP is built and hashed in memory *before* anything is returned, and only a fully successful
build+persist path ever produces the binary response (section 26). No new exception-handling
mechanism is needed; this is a property of the existing architecture, verified by a test that a
forced mid-build failure still yields a clean JSON error body with the correct `Content-Type`.

---

## 26. Transaction semantics

```text
1. generate schedule/exception rows (pure, deterministic)
2. serialize to CSV bytes, build the manifest, zip all three -> final bytes
3. content_sha256 = sha256(final bytes)
4. persist `exports` row + `schedule_exported` audit event, atomically, in one transaction
5. only after step 4 commits: return the bytes (200)
```

If step 4 fails, roll back and return `500 EXPORT_PERSISTENCE_FAILED` — the operator does **not**
receive a file whose existence was not durably recorded, matching "do not record a successful
export before bytes are deterministically generated" combined with never handing out an
unaudited artifact silently. No object storage anywhere — bytes exist only in-memory for the
duration of one request/response cycle.

---

## 27. Outbound write-back port (BUILD_PLAN's second exports-stage item) — minimal, separate

This was not part of the detailed brief driving this draft, but it is the other half of
BUILD_PLAN's own `exports` stage title ("Exports **and approved write-back port**") and its own
explicit checklist item. Proposed minimal treatment, kept small enough not to expand this spec's
real scope:

- A single `Protocol` type declaration, `dispatch_api/connectors/outbound.py`:
  `ApprovedExportPort.write_back(command: ApprovedExportCommand) -> ExecutionResult` (both typed,
  shape-only, mirroring `TravelTimeProvider`'s existing Protocol style). **No implementation, no
  concrete adapter, no caller, nothing wired into any router or service.** This satisfies "define,
  but do not yet connect" literally — a type that exists in the codebase and compiles, nothing
  more.
- Explicitly **not** included: any concrete connector, any HTTP endpoint, any call site, any
  execution/write-back logic. Building any of those would need its own future approved spec.

**This is optional for this stage and flagged as Q5** — it could just as easily be its own tiny
follow-up spec once the export capability itself is approved and built, rather than riding along
here. Recommendation: leave it out of V1 implementation and close it separately, since it adds
review surface to this already-large spec for a capability with literally zero behavior.

---

## 28. Testing plan

**Pure builder tests** (`apps/api/tests/test_exports.py`):

- Approved-generated-proposal export succeeds and matches the exact schema (sections 15/16).
- Unapproved proposal cannot reach the builders (the gate is enforced by the caller — tested at
  the router level, not here — this file tests only the pure functions given already-valid
  inputs).
- Approved-simulation export retains `proposal_kind == "simulated"` and the not-executed manifest
  fact.
- Deterministic row ordering — same input twice produces byte-identical serialized output.
- Deterministic bytes end-to-end (same proposal + same approval + same schema version -> identical
  ZIP `content_sha256` across two separate calls).
- Formula-injection escaping: a `trip_id`/label starting with each of `=`,`+`,`-`,`@` is escaped
  with a leading `'`; a negative `longitude` and any numeric field are never escaped.
- UTF-8/non-ASCII labels round-trip correctly (a French-accented location label).
- Empty schedule (zero assignments) and empty exceptions (zero unscheduled trips) both produce a
  valid, correctly-headered, zero-data-row CSV, never an error.
- A trip with no `appointment_time` has empty `appointment_time`/`appointment_lateness_seconds`
  cells, never a fabricated `0`.
- An `UnscheduledTripReason` with `source_violation is None` produces empty `constraint_type`/
  `explanation` cells, never invented text.

**HTTP integration tests** (`apps/api/tests/api/test_export_router.py`):

- Approved proposal exports successfully (`200`, correct `Content-Type`/`Content-Disposition`).
- Unapproved proposal → `409 PROPOSAL_NOT_APPROVED`.
- Nonexistent proposal → `404 PROPOSAL_NOT_FOUND`.
- A new, never-approved proposal derived from the same input (re-`/generate`, a manual override's
  resulting simulation, a CSV-re-import-driven regeneration) does **not** inherit export
  eligibility from an unrelated approved proposal — each has its own `proposal_id`, own gate.
- Unsupported `export_type` → `422 EXPORT_TYPE_UNSUPPORTED`.
- API error response stays valid JSON on every failure path, including a forced mid-build failure
  (`Content-Type: application/json`, never a truncated/corrupt ZIP).
- `schedule_exported` audit event is written on success; a best-effort `schedule_export_failed`
  event is written for the `PROPOSAL_ALREADY_APPROVED` case (matching the `404`-is-not-audited
  precedent for the not-found case).
- `exports` row persisted with the correct `content_sha256`, `proposal_id`, `approval_id`.
- Forced persistence failure after byte generation rolls back cleanly (`500
  EXPORT_PERSISTENCE_FAILED`), no orphaned `exports` row.
- No optimizer/`independent_validator`/`explanations` call from the router — enforced by the
  existing `test_controller_boundary_tripwire.py` static check (the export router must call
  exactly the one new service-layer entry point, same discipline as every other router).

**Migration + PostgreSQL** (`apps/api/tests/api/test_migrations.py` extended;
`apps/api/tests/api/live_db/test_exports_postgres.py`, opt-in `live_db`):

- `0003 -> 0004 -> 0003 -> 0004` upgrade/downgrade cycle.
- FK enforcement (`exports.proposal_id -> proposals`, `exports.approval_id -> approvals`) actually
  rejected by PostgreSQL (unprovable on SQLite's default-off FK enforcement).
- Atomic persistence of the `exports` row + audit event.

**Frontend** (`apps/web/tests/components/ExportPanel.test.tsx`, `Workspace.test.tsx` extended):

- Export action is absent for an unapproved proposal, present for an approved one.
- Successful export triggers a download with the correct filename; a typed API error renders the
  existing `ErrorAlert`, never a broken/blank state.
- The routing-readiness caveat text is present next to the Export action.
- A simulated-and-approved proposal's Export panel coexists with the existing "Simulation — not
  executed" badge — neither is hidden or overridden by the other.

**Explicitly proven absent, not just asserted**: no optimizer call, no re-simulation, no
re-validation, no write-back/execution call anywhere in this stage's new code — a static grep-style
test (mirroring the controller-boundary tripwire's own approach) confirms
`dispatch_api/services/exports.py`/`exports_csv.py` import none of `optimizer`,
`independent_validator`, or `explanations`' `explain_result`.

---

## 29. Explicitly not built this stage (would over-engineer it)

- XLSX, PDF, or any format beyond CSV/ZIP/JSON-manifest.
- Object storage / persisted file bytes — regenerated on demand every time.
- Vendor-specific export format, external system sync, SFTP, email delivery.
- Digital signatures on export content (the content hash proves identity only, never authenticity).
- Background/async export jobs, bulk export across multiple proposals in one call.
- Any concrete implementation, adapter, or call site for the outbound write-back port (section 27)
  — a bare type declaration at most, and only if approved as in-scope for this same stage.
- Export revocation, export history/retrieval UI, a `GET /exports/{export_id}` endpoint.
- Routing-snapshot capture, freshness verification, or any change to the still-open
  routing/external-data-freshness checklist item.
- Authentication/authorization, agent/MCP access.
- Any driver-manifest-specific export beyond what sorting the schedule CSV already provides.

---

## 30. File-by-file implementation plan (once approved)

Backend:

- `apps/api/src/dispatch_api/services/exports_types.py` (new) — `ScheduleExportRow`,
  `ExceptionExportRow`, `ExportManifest` dataclasses; `EXPORT_SCHEMA_VERSION` constant.
- `apps/api/src/dispatch_api/services/exports.py` (new) — `build_approved_schedule_export()`,
  `build_exception_report_export()`, `build_export_manifest()` — pure.
- `apps/api/src/dispatch_api/services/exports_csv.py` (new) — CSV row escaping/serialization,
  formula-injection escaping helper, ZIP assembly.
- `apps/api/src/dispatch_api/services/errors.py` — no change expected (export errors are
  HTTP-layer `ApiError`s, following the same split `/approve` already uses — most of section 25's
  new codes are `ApiError`s in `api/errors.py`, not `ApplicationServiceError`s).
- `apps/api/src/dispatch_api/api/errors.py` — add `proposal_not_approved()`,
  `export_type_unsupported()`, `export_invalid_approval_state()`, `export_generation_failed()`,
  `export_persistence_failed()`.
- `apps/api/src/dispatch_api/api/dto/exports.py` (new) — `ExportRequestDTO`
  (`export_type: Literal[...] = "schedule_and_exceptions_zip"`, `extra="forbid"`).
- `apps/api/src/dispatch_api/api/persistence/models.py` — add `ExportRow`.
- `apps/api/src/dispatch_api/api/persistence/repository.py` — add `insert_export()`.
- `apps/api/src/dispatch_api/api/routers/exports.py` (new) — the one new endpoint.
- `apps/api/src/dispatch_api/api/app.py` — register the new router.
- `apps/api/migrations/versions/0004_add_exports.py` (new).
- `apps/api/tests/test_exports.py`, `apps/api/tests/api/test_export_router.py`,
  `apps/api/tests/api/live_db/test_exports_postgres.py` (new).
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

If section 27's outbound-port stub is approved as in-scope: `apps/api/src/dispatch_api/
connectors/outbound.py` (new, type-only).

---

## 31. Allowed paths

```text
apps/api/src/dispatch_api/services/exports_types.py
apps/api/src/dispatch_api/services/exports.py
apps/api/src/dispatch_api/services/exports_csv.py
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

(Plus, only if Q5 approves in-scope: `apps/api/src/dispatch_api/connectors/outbound.py`.)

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

---

## Open questions requiring explicit approval

- **Q1 — Is a human-triggered, manually-reviewed CSV download exempt from the still-open
  routing-snapshot/execution-readiness checklist item, or does BUILD_PLAN's literal wording
  ("before any approved proposal can drive consequential operational execution/write-back/
  **export**") mean this stage cannot ship without first resolving that item?** This draft's
  position (section 1) is that it's exempt because a human reviews the file before acting, but
  this is a judgment call about a sentence BUILD_PLAN already wrote, not something this draft can
  settle unilaterally.
- **Q2 — Bundling: one ZIP (schedule.csv + exceptions.csv + manifest.json) vs. separate
  downloads?** This draft recommends the ZIP (atomic single download, disclaimer travels with the
  artifact even after saving) but was told explicitly not to assume it — confirm or pick an
  alternative.
- **Q3 — Should the export endpoint accept caller-stated `expected_proposal_fingerprint`/
  `expected_input_fingerprint` (like `/approve`), or is server-side-only identity (this draft's
  recommendation, since export has nothing for the caller to state an expectation about) correct?**
- **Q4 — Confirm no `Idempotency-Key` requirement for export** (section 11) — a deliberate
  divergence from the `/approve`/`/overrides/simulate` precedent, reasoned from the absence of a
  uniqueness invariant to protect, not an oversight.
- **Q5 — Include the minimal outbound-write-back-port type stub (section 27) in this same stage,
  or split it into its own follow-up spec?** This draft recommends splitting it out.
- **Q6 — Confirm the exact schedule/exception CSV column sets (sections 15/16)** — in particular,
  whether `pickup_location_label`/`dropoff_location_label`/lat/lon columns are wanted at all for
  V1, since they require the extra `SchedulingRequestRow` reconstruction step (section 2) that a
  schedule-only export (using just `Assignment` fields) would not need.
- **Q7 — Confirm the `exports` table (section 10) as the persistence approach**, as opposed to
  (a) audit-events-only with no dedicated table (loses `export_id`/`content_sha256` traceability),
  or (b) no persistence at all beyond an audit event (loses export-count/history entirely, though
  none is exposed via any endpoint anyway).
