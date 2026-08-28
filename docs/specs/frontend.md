# Frontend Stage — First Operator Web UI

## Status

**Proposed. Not approved for implementation until this document is approved.** Written for the
`frontend` build-plan stage per its BUILD_PLAN scope: "Build the operator UI on the same
application services used by the API. Let operators generate, inspect, simulate, compare, and
revise schedules."

## Goal

Give a dispatcher one coherent web workflow — import data, review its validity, generate a
schedule, inspect assignments and exceptions, create a simulated alternative, and compare it
against the original — built entirely on the existing, already-approved backend contracts
(`dispatch_api.api`'s four routes, `dispatch_api.connectors.csv`). The frontend reproduces no
scheduling logic, no IV1-IV9/HC1-HC13 rule, and no CSV-parsing rule; every fact it shows comes from
a backend response, verbatim or lightly formatted for display. No optimizer/service/API/CSV
connector redesign is proposed — one small, explicitly flagged backend addition (a CSV upload
endpoint) is the only backend surface this spec touches, because nothing else can bridge "the
connector exists" to "a browser can use it" without either duplicating the connector in
TypeScript (explicitly rejected) or leaving CSV import unusable from the UI.

## 1. Inventory of existing web/frontend scaffolding

Inspected directly, not assumed:

- `apps/web/` exists as a directory but is **completely empty** — `find apps/web -type f` returns
  nothing, and `git ls-files apps/web` returns nothing. It is not even tracked by git yet.
- `packages/shared/` is the same — empty, untracked (only a stray `.DS_Store`, itself untracked).
- **No root `package.json`, no lockfile, no workspace config** (`pnpm-workspace.yaml`,
  `turbo.json`, `nx.json`, `lerna.json` — none exist). This is a fully greenfield frontend decision;
  no framework, package manager, or dependency has been chosen anywhere in the repository.
- The root `.gitignore` already anticipates a Node/Next.js toolchain (`node_modules/`, `.next/`,
  `dist/`, `build/`) — evidence someone expected Next.js specifically at some point, but nothing
  was ever scaffolded. This is corroborating evidence for the framework recommendation in section
  2, not a decision already made.
- `docker-compose.yml` is a tracked but **empty** file (0 bytes) — no existing container topology
  to fit a frontend service into.
- No CORS middleware exists anywhere in `dispatch_api.api` (confirmed by reading `app.py` in
  full) — the backend has never needed to serve a browser caller from a different origin before.

**Conclusion: every frontend tooling decision in this spec is a fresh choice**, not a continuation
of existing convention. Sections 2, 7, and 8 are flagged as approval questions accordingly.

## 2. Framework/dependency recommendation

**Recommend Next.js 15 (App Router), TypeScript, pnpm.** (Approval question Q1/Q2.)

- **Next.js over React+Vite**: the product roadmap's own explicit exclusion list still names
  authentication as a near-future stage (`access-control`), and this is meant to become "the"
  operator app, not a throwaway internal tool. Next.js's route groups/middleware give a clean,
  low-friction place to add auth gating later without a framework migration. Its built-in
  `rewrites()` config also solves the dev-time CORS problem (section 16) with **zero backend
  change** — a real, concrete near-term benefit, not just a hedge. Used here purely as a
  client-rendered app: no server components doing data fetching, no exotic SSR, per the explicit
  instruction to keep server/client boundaries simple.
- **React+Vite** would be a defensible, lighter-weight alternative if this were staying a pure
  internal SPA indefinitely — flagged as the explicit alternative in Q1, not dismissed.
- **pnpm over npm/yarn**: fast, disk-efficient, and its native workspace support fits the existing
  (empty but present) `packages/shared/` directory if a shared types package is ever wanted — no
  functional requirement forces this choice, it's a reasonable default given `uv`'s own
  fast/deterministic-tooling precedent on the Python side.

**Styling: Tailwind CSS.** Utility-first, no separate design-system package to build or maintain,
matches "dense enough for operations, minimal, no marketing gradients" directly.

**Interactive primitives needing real accessibility semantics (tabs, dialogs if any): Radix UI
primitives**, styled with Tailwind (the "shadcn/ui" pattern — copied local component files, not a
runtime UI-framework dependency). Buttons, badges, alerts, simple tables are plain semantic HTML +
Tailwind, no library needed. This avoids hand-rolling ARIA keyboard behavior for the handful of
components that genuinely need it (accessibility is required, not optional — section 16), without
adding a heavy component-library dependency for everything else.

**Data fetching / server-state: TanStack Query.** Generate/simulate/compare/import are all POST
calls with a clear loading → success/error lifecycle TanStack Query models directly (`useMutation`),
including built-in `isLoading`/`isError`/`error` state this spec's loading/error design (section 14)
needs. **No Redux/Zustand/Jotai** — the small amount of cross-cutting workspace state (current
request, current proposals, selection) fits plain React Context (section 6); a global state library
is not justified by this scope.

**Every dependency listed above requires explicit approval before `pnpm add` runs** — see section
22 for the complete, exact list with versions left to implementation-time `pnpm add` resolution
(not pinned in this spec) unless a specific version constraint is later required.

## 3. Exact operator workflow

One coherent, single-page workflow — not a page-per-step dashboard, per the explicit instruction
and the refresh/persistence constraint in section 17 (there is no backend to reload an in-progress
step from, so route-per-step would break on refresh anyway):

```text
1. IMPORT     Select the 5 required CSV files (+ optional compatibility file) -> Import
                  |
                  v
2. REVIEW     Success: see accepted counts, provenance summary, "Ready to generate/simulate."
              Failure: see every row-level and import-level error (file, row, source ID, code,
              message) -- no partial state, matching the connector's own all-or-nothing contract.
                  |
                  v (only on success)
3. GENERATE   "Generate Schedule" -> POST /v1/schedules/generate -> a "generated" proposal
                  |
                  v
4. INSPECT    Scheduled-trips view + unscheduled/exception view for the generated proposal.
                  |
                  v (optional, repeatable)
5. SIMULATE   Operator edits their CSV files externally, re-imports (replacing the current
              request), clicks "Simulate Schedule" -> POST /v1/schedules/simulate -> a
              "simulated" proposal, added to a small list of simulation candidates. Step 4's
              inspect view works identically for a simulated proposal, visually marked as such.
                  |
                  v
6. COMPARE    Pick any two held proposals (generated or simulated) as baseline/candidate ->
              POST /v1/schedules/compare -> comparability status, metric deltas, assignment/
              exception changes, SO1/SO2 preference (or an honest NOT_COMPARABLE).
```

At every step, the UI makes visible: what data is loaded (file names + row counts), whether it's
valid, which proposal is "current" for inspection, whether that proposal is generated or simulated,
and whether two selected proposals are actually comparable before showing a preference.

## 4. Page/route structure

**Recommend a single route, no sub-pages for workflow steps.** (Rationale: no
`GET /v1/schedules/{proposal_id}` exists — see section 17 — so a `/schedules/[proposalId]` route
would be unable to reload its own data on a direct visit or refresh; it would only ever work
immediately after a client-side navigation with in-memory state, which a plain in-page panel
already achieves without the illusion of a bookmarkable/shareable URL that would actually 404 or
render empty.)

```text
apps/web/src/app/
  layout.tsx     — root layout: fonts, global Tailwind import, minimal header (product name,
                   backend health indicator)
  page.tsx       — the single operator workspace ("/"); renders <Workspace /> which internally
                   shows the Import / Inspect / Simulate / Compare panels as progressive sections
                   of one page (tabs once more than one proposal exists, plain stacked sections
                   before that — see section 5)
  globals.css    — Tailwind directives + minimal base styles
```

No `/import`, no `/schedules/[proposalId]`. If a future stage adds real proposal persistence with a
GET-by-ID endpoint, splitting into real routes becomes viable then — not speculatively now.

## 5. Component structure

```text
apps/web/src/
  app/
    layout.tsx
    page.tsx
    globals.css
  components/
    workspace/
      Workspace.tsx            — top-level orchestrator; owns no business logic, wires state +
                                  the panels below
      ImportPanel.tsx          — 6 labeled file-drop slots (5 required, 1 optional), Import button
      ImportSummary.tsx        — provenance summary + accepted/rejected counts on success
      ImportErrorTable.tsx     — row-level + import-level error table (file, row, source ID,
                                  field, code, message)
      ProposalActions.tsx      — "Generate Schedule" / "Simulate Schedule" buttons, gated on a
                                  successful import
      ProposalBadge.tsx        — "Generated" vs "Simulated" visual marker + fingerprint/id
      ScheduleView.tsx         — scheduled-trips table for the selected proposal
      UnscheduledView.tsx      — unscheduled-trips + reason-code table for the selected proposal
      ProposalTabs.tsx         — switches the inspected proposal among held generated/simulated
                                  proposals (only rendered once >1 proposal exists)
      ComparisonPicker.tsx     — baseline/candidate selectors from held proposals
      ComparisonView.tsx       — compatibility status, metric deltas, assignment/exception change
                                  tables, preference result
    ui/
      Button.tsx, Badge.tsx, Alert.tsx, Card.tsx, Table.tsx  — plain Tailwind, no library
      Tabs.tsx                 — Radix `@radix-ui/react-tabs`-backed
      FileDropzone.tsx         — plain `<input type="file">` + drag/drop handlers, no library
      Spinner.tsx              — used only inside an active button/panel, never full-page
                                  (section 14)
  lib/
    api/
      client.ts                — the one place every `fetch` call is made (section 7)
      imports.ts                — `importCsvBundle(files)`
      schedules.ts               — `generateSchedule()`, `simulateSchedule()`, `compareProposals()`
      health.ts                  — `checkHealth()`
      errors.ts                  — `ApiError` type + envelope parsing (section 7)
      types.ts                   — generated OpenAPI types (section 7), re-exported narrowly
    state/
      WorkspaceContext.tsx        — React Context provider (section 6)
      useWorkspace.ts              — the one hook components use to read/mutate workspace state
    storage/
      sessionCache.ts               — sessionStorage read/write for refresh survival (section 17)
  types/
    workspace.ts                    — frontend-only view types (RequestStatus, WorkspaceState) —
                                       never a second copy of a backend DTO shape
  next.config.ts
  tailwind.config.ts
  tsconfig.json
  package.json
  vitest.config.ts
  tests/
    ...  (section 18)
```

## 6. State model

One `WorkspaceState`, held in a single React Context provider (`WorkspaceContext`), populated only
from real backend responses — no field re-derives or duplicates a backend business rule:

```ts
type RequestStatus = "idle" | "loading" | "success" | "error";

interface ApiErrorInfo {
  code: string;
  message: string;
  correlationId: string;
  details: Record<string, unknown> | null;
}

interface WorkspaceState {
  // Step 1-2: import
  importResult: CsvImportResponseDTO | null;      // full backend response, including errors
  currentSchedulingRequest: SchedulingRequestDTO | null; // present only when importResult.success

  // Step 3-5: proposals held this session (both generated and simulated)
  proposals: ScheduleProposalResponseDTO[];         // append-only for this session
  inspectedProposalId: string | null;                // which held proposal Step 4's views show

  // Step 6: comparison
  baselineProposalId: string | null;
  candidateProposalId: string | null;
  comparison: ProposalComparisonResponseDTO | null;

  // cross-cutting request/error state, one slot per distinct backend call kind
  requestStatus: {
    import: RequestStatus;
    generate: RequestStatus;
    simulate: RequestStatus;
    compare: RequestStatus;
  };
  lastError: ApiErrorInfo | null;   // most recent typed error, for the active panel to render
}
```

`proposal_id`, `kind`, `metadata.correlation_id`, `metadata.input_fingerprint`,
`metadata.proposal_fingerprint` are read directly off each held `ScheduleProposalResponseDTO` —
**no frontend-local proposal ID is ever minted** for a persisted proposal (only TanStack Query's
own internal mutation bookkeeping, which never crosses into rendered UI as an identity). Correlation
IDs are surfaced in the UI (e.g. an "error details" disclosure) for support/debugging, never as a
primary label.

## 7. API client / type strategy

**Types: generate from FastAPI's own OpenAPI schema via `openapi-typescript`** (a single
zero-runtime-dependency dev tool that emits one `.d.ts` file; no server needs to be running at
generation time). (Approval question Q5.)

- **Export command** (new, small, backend-side script — not touching any route/DTO):
  `apps/api/scripts/export_openapi.py`, a ~5-line script that imports `dispatch_api.api.app.app`
  and writes `app.openapi()` to a JSON file. Deterministic given the same route/DTO code — no live
  server, no network call, safe to run in CI.
- **Generation command**: `pnpm --filter web exec openapi-typescript ../api/openapi.json -o
  src/lib/api/types.ts` (or an equivalent path — exact wiring is an implementation-time detail).
- **Generated file is committed.** Small, diffable, lets anyone type-check the frontend without
  running Python/codegen first; regenerated on demand when the backend's DTOs change (a manual
  `pnpm gen:api-types` step this stage — no CI drift check is added yet, flagged as a
  nice-to-have, not built now, to avoid over-scoping this stage with new CI wiring).
- **No full client/hook codegen** (rejecting `orval`/`openapi-generator-cli`): the existing error
  envelope (`{error: {code, message, correlation_id, details}}`, section 7 below) is a custom
  shape a generic codegen tool models awkwardly at best; a small hand-written client on top of
  generated *types only* keeps full, explicit control over error handling with no heavyweight
  codegen platform.

**Client: one thin wrapper module (`lib/api/client.ts`), no scattered `fetch` calls.**

```ts
async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, { ...init, headers: { ...init?.headers, "Content-Type": init?.body instanceof FormData ? undefined : "application/json" } });
  const body = await res.json();
  if (!res.ok) {
    throw new ApiError(body.error.code, body.error.message, body.error.correlation_id, body.error.details);
  }
  return body as T;
}
```

Every call goes through `/api/...`, proxied server-side by Next.js `rewrites()` (section 16) to the
real backend — the browser never sees or needs the backend's real URL/port. `Correlation-ID` and
`Idempotency-Key` headers are set by `lib/api/schedules.ts`'s specific functions where useful
(`Idempotency-Key` for generate/simulate retry-safety, matching the backend's own contract), not by
the generic `client.ts` wrapper.

At minimum, `lib/api/schedules.ts`/`imports.ts`/`health.ts` expose:

```ts
generateSchedule(request: SchedulingRequestDTO): Promise<ScheduleProposalResponseDTO>
simulateSchedule(request: SchedulingRequestDTO): Promise<ScheduleProposalResponseDTO>
compareProposals(baselineId: string, candidateId: string): Promise<ProposalComparisonResponseDTO>
checkHealth(): Promise<HealthResponseDTO>
importCsvBundle(files: CsvFileSelection): Promise<CsvImportResponseDTO>   // only if Q6 approved
```

**`ApiError` is a typed class** carrying `code`/`message`/`correlationId`/`details` verbatim from
the backend envelope — never collapsed into a generic string, never rendered as an undifferentiated
toast (section 14). A component decides how to render a given `code` (e.g.
`SCHEDULE_COMMAND_INVALID` gets a specific "your data is invalid" treatment;
`PERSISTENCE_FAILED`/`INTERNAL_ERROR` get a generic "something went wrong, try again" treatment with
the correlation ID surfaced for support).

## 8. CSV-import integration decision

**The connector cannot be reached from a browser today, and must not be duplicated in
TypeScript.** The only viable smallest-correct option is **Option A**: a new, thin backend
multipart endpoint. (Approval question Q6 — this is the one backend/public-contract change this
spec proposes, and it is flagged precisely because it touches the already-closed API boundary.)

**`POST /v1/imports/csv`** (new router, `dispatch_api/api/routers/imports.py`):

- Accepts `multipart/form-data` with up to six optional parts, keyed by the connector's own fixed
  filenames: `metadata.csv`, `trips.csv`, `vehicles.csv`, `drivers.csv`, `pairings.csv`,
  `vehicle_type_compatibility.csv`. Every part is `UploadFile | None` at the FastAPI parameter
  level — **the endpoint does not decide what's "required"**; it reads whichever parts are present
  into `dict[str, bytes]` and hands that straight to
  `dispatch_api.connectors.csv.import_csv_bundle`, which already has its own correct
  `MISSING_REQUIRED_FILE` logic. No duplicated presence-checking.
- **Always returns `200 OK`** with a `CsvImportResponseDTO` body — CSV validation failure is
  expected, data-shaped output (mirroring `CsvImportResult.success`), not an HTTP-layer error; a
  genuinely malformed multipart request (wrong content-type entirely) still 422s via FastAPI's
  normal `RequestValidationError` handling, reusing the existing envelope.
- **New DTO** (`dispatch_api/api/dto/csv_import.py`): typed mirrors of `RowProvenance`,
  `ImportProvenance`, `CsvRowError`, `CsvImportError`, and:

  ```python
  class CsvImportResponseDTO(BaseModel):
      success: bool
      scheduling_request: SchedulingRequestDTO | None
      provenance: ImportProvenanceDTO | None
      row_errors: list[CsvRowErrorDTO]
      import_errors: list[CsvImportErrorDTO]
  ```

- **One small addition to the existing `dto/scheduling_request.py`**: a `scheduling_request_dto()`
  function (the reverse of the existing `SchedulingRequestDTO.to_domain()`), serializing the
  connector's output `SchedulingRequest` domain object into the exact same DTO shape
  `POST /v1/schedules/generate`/`/simulate` already accept as a request body. This is what lets the
  frontend hold the imported request and submit it, unchanged, to either endpoint — no new request
  shape, no duplicated field mapping beyond completing a mapper that already exists in one
  direction.
- **The endpoint calls exactly one thing**: `import_csv_bundle`. It never calls
  `generate_schedule`/`simulate_schedule` itself, never persists anything to
  `scheduling_requests`/`proposals`/`audit_events` — persistence still only happens when the
  frontend separately calls `/generate` or `/simulate` with the resulting JSON, exactly like any
  other caller of those endpoints. This keeps the new route a single-purpose adapter, consistent
  with the existing controller-boundary tripwire's spirit (it imports nothing from `optimizer.py`,
  `independent_validator`, or `explanations`).
- **Existing 5MB `PayloadSizeLimitMiddleware` request-body cap already applies** to this endpoint's
  multipart body unchanged — no new size-limit code needed; it composes with the connector's own
  per-file 5MB limit (whichever is smaller effectively binds first for a large single file).

**Frontend CSV import UX** (`ImportPanel.tsx`): six labeled drop slots (five marked "Required",
one marked "Optional"); each slot accepts exactly one `.csv` file via native file input or
drag-and-drop; the *slot* the operator drops a file into determines its multipart field name, not
the file's own on-disk name (an operator's local file can be named anything). "Import" is disabled
until all five required slots are filled. On response: `success: true` shows a provenance summary
(file hashes not shown to the operator — internal identity data — but row counts and accepted/
rejected counts are) and enables Step 3's actions; `success: false` shows every `row_errors`/
`import_errors` entry in a table (source file, row number, source entity ID, field, code, message)
and disables Step 3 entirely — no partial-success state is ever rendered, matching
`CsvImportResult`'s own all-or-nothing contract exactly.

No XLSX. No ZIP. No re-implementation of any connector rule in the browser.

## 9. Schedule view design

**A single table, grouped by driver/vehicle pairing, ordered by scheduled pickup time within each
group** — the simplest view that's operationally useful for a dispatcher checking "what is this
driver doing today," per the explicit instruction to avoid a complex dispatch board this stage.

Columns: trip/source ID (`trip_id`), pickup time, dropoff time, driver ID, vehicle ID, appointment
lateness (only shown when the assignment's `AssignmentExplanation` carries an `APPOINTMENT_LATENESS`
fact — rendered as "+Xm late" or "on time," never fabricated for a trip with no appointment time),
and a "Generated"/"Simulated" badge in the panel header (once per proposal, not per row — see
`ProposalBadge.tsx`). A compact facts disclosure per row (expandable) lists the raw
`ScheduledFactCode` values backing that assignment (`SEAT_CAPACITY_SATISFIED`,
`VEHICLE_TYPE_COMPATIBLE`, etc.) verbatim — the frontend never rewords or infers a new fact.

No timeline/gantt view, no manifests-per-vehicle export, no drag/drop — explicitly deferred (BUILD_PLAN
does not require them this stage; a future dispatch-board stage would be its own spec).

## 10. Unscheduled/exception view design

A second table, below or alongside the schedule view (tab-switchable), listing every unscheduled
trip: trip/source ID, and one row per `UnscheduledTripReason` — `code` (one of
`INSUFFICIENT_SEAT_CAPACITY`, `INSUFFICIENT_WHEELCHAIR_CAPACITY`, `NO_COMPATIBLE_VEHICLE`,
`NO_QUALIFIED_DRIVER_FOR_VEHICLE`, `TRIP_QUALIFICATION_UNMET`, `MAX_RIDE_TIME_INFEASIBLE`,
`TRAVEL_ESTIMATE_UNAVAILABLE`, `NO_FEASIBLE_PAIRING`, `GLOBAL_SCHEDULING_CONTENTION`), rendered with
a small static lookup table mapping each code to one short, pre-written, human-readable label (e.g.
`NO_FEASIBLE_PAIRING` → "No driver/vehicle pairing could ever satisfy this trip's requirements,"
`GLOBAL_SCHEDULING_CONTENTION` → "Feasible on its own, but lost to competing trips in this
schedule") — a static string table shipped with the frontend, not a per-call backend field, not an
LLM rewrite, and not a frontend-invented new explanation. Where `source_violation` is present, its
`constraint_type`/`message` is shown in the same expandable disclosure pattern as section 9's facts.
If zero unscheduled trips exist, the panel shows an explicit empty state ("All trips scheduled" —
section 14), never a blank table.

The frontend performs **zero inference** beyond this fixed code→label lookup: it never combines
codes, never ranks severity, never suggests a fix.

## 11. Simulation UX and exact editable/re-import behavior

**Visual distinction** (`ProposalBadge.tsx`): a "Generated" proposal gets a solid-filled badge; a
"Simulated" proposal gets an outlined badge plus the literal word "Simulation" and a fixed
sub-label, "Not executed — for comparison only." Never colored red/green to imply good/bad
(section 15/16 — not color-alone, and simulation isn't a verdict). The proposal's `proposal_id`
(truncated with a copy affordance), `proposal_fingerprint`, and `input_fingerprint` are shown in a
small identity strip under the badge — useful for support/debugging, per section 13.

**Editable fields in V1: none.** (Approval question Q8 — strongly recommend **re-import only**.)
There is no general editing API or UI capability anywhere in the backend today — inventing one
(even a "narrow set of editable fields," which would still need a client-side mapping back into a
full `SchedulingRequestDTO`, plus decisions about which fields are safe to edit without breaking
domain invariants Pydantic/the domain model would otherwise reject) is exactly the kind of premature
abstraction CLAUDE.md's "no unnecessary abstractions"/"MVP only" principles rule out for this
stage. The only currently honest way to produce a *changed* `SchedulingRequest` is: the operator
edits their CSV files outside the app (spreadsheet software, text editor) and re-imports through the
same `ImportPanel` used in step 1 — the new import **replaces** `currentSchedulingRequest` in
workspace state (never merges/patches the old one), and clicking "Simulate Schedule" submits that
replaced request. This keeps the frontend from ever silently constructing a
`SchedulingRequest` shape the backend hasn't already validated through the exact same path as a
fresh import.

Simulation remains side-effect-free in backend semantics unchanged from today (`simulate_schedule`
is not touched by this stage) — the frontend adds no client-side notion of "committing" a
simulation; a simulated proposal is exactly as durable (and exactly as un-executed) as the backend
already makes it.

## 12. Comparison UX

`ComparisonPicker.tsx` lets the operator pick any two held proposals (by badge/short ID) as
baseline and candidate — both must already be `proposals` in workspace state (i.e., created this
session via generate/simulate); comparison is never offered against a proposal the frontend doesn't
already hold.

`ComparisonView.tsx` renders `ProposalComparisonResponseDTO` **verbatim**, never re-derived:

- **Compatibility status** first, always: four flags
  (`same_input_fingerprint`/`same_objective_set`/`same_operating_day`/
  `same_fingerprint_schema_version`) and the typed `reasons` list, shown as plain sentences from a
  static code→text lookup (same pattern as section 10) — e.g.
  `input_fingerprint_differs` → "The two proposals were built from different imported data."
- **Metric deltas always rendered**, comparable or not: `scheduled_count`, `coverage_percent`,
  `total_appointment_lateness_seconds`/`max_appointment_lateness_seconds`, `late_trip_count`,
  `vehicles_used_count`/`drivers_used_count`, each shown as baseline → candidate → delta (with a
  neutral ↑/↓/= glyph plus a text label, not a color-alone indicator).
- **Preference**: if `preference.preference === "not_comparable"`, an explicit "Not directly
  comparable" banner is shown instead of any "better/worse" language, with `reasons` listed
  (identical to the compatibility reasons above — the backend intentionally mirrors them). If
  `"candidate_preferred"`/`"baseline_preferred"`/`"objective_tie"`, the exact backend result and
  `decided_by` (`"SO1"`/`"SO2"`/`null` for a tie) are shown — **no frontend tie-breaker is ever
  invented**; a tie is shown as a tie.
- **Assignment changes**: a table keyed by `trip_id`, one row per `AssignmentChange`, `codes`
  rendered as short badges (`vehicle_changed`, `driver_changed`, `pickup_time_changed`,
  `dropoff_time_changed`, `scheduled_to_unscheduled`, `unscheduled_to_scheduled`,
  `still_unscheduled`, `unchanged` — `unchanged`-only rows collapsed/hidden behind a toggle by
  default to keep the table operationally scannable).
- **Exception changes**: a table keyed by `trip_id` (only trips unscheduled in *both* proposals),
  `code` (`unchanged_reason`/`reason_added`/`reason_removed`/`reason_set_changed`) plus the
  baseline/candidate reason-code sets.

Never labels one proposal "better" outside the backend's own `preference` field, and never invents
a metric the backend doesn't return (no cost/distance/emissions — matching the already-approved
simulation-comparison decision that no such metric is truthfully computable yet).

## 13. Proposal identity handling

Every proposal shown anywhere carries, read directly from its `ScheduleProposalResponseDTO`, never
a frontend-generated substitute:

- `proposal_id` (server UUID4) — the only identity used to reference a proposal in
  `ComparisonPicker`/`compareProposals()`.
- `kind` (`"generated"`/`"simulated"`) — drives `ProposalBadge`.
- `metadata.proposal_fingerprint` / `metadata.input_fingerprint` — shown in the identity strip
  (section 11), explained on hover/disclosure as content-identity digests, never described as
  security/authentication (matching the backend's own honest framing).
- `metadata.generated_at` — shown as a plain timestamp.
- `metadata.correlation_id` — shown only in an error/debug disclosure, not in the primary proposal
  header (it identifies the *request*, not the proposal, and is more useful for support than for
  normal operator review).

## 14. Loading / error / empty states

No full-page spinner anywhere. Each panel owns its own state:

| State | Where | Treatment |
|---|---|---|
| No data imported yet | Workspace, before any import | `ImportPanel` shown alone; Steps 3-6 rendered as disabled/greyed sections with a one-line "Import data first" note, not hidden entirely (so the operator sees the whole workflow shape up front). |
| Import invalid | After a failed import | `ImportErrorTable` shown in full; no partial success language anywhere. |
| Import in progress | During the import call | `ImportPanel`'s Import button shows an inline spinner + disables re-submission; nothing else on the page changes. |
| Generation/simulation in progress | During generate/simulate | The clicked button shows an inline spinner and disables both action buttons; the rest of the page (schedule/comparison views for already-held proposals) stays interactive. |
| Generation failed | `generate`/`simulate` request errors | `Alert` with the typed `ApiError` (section 7) rendered per its `code`; the previous held proposals are untouched. |
| Persistence failed (`PERSISTENCE_FAILED`) | Same as above, specific code | Explicit copy: "The schedule was computed but could not be saved — try again," since this is truthfully what the backend contract means. |
| No unscheduled trips | `UnscheduledView`, empty list | Explicit "All trips scheduled" message, not a blank table. |
| No comparison selected | `ComparisonView`, before two proposals chosen | Explicit prompt to pick baseline/candidate; view renders nothing else until both are set. |
| Proposal not found | N/A this stage — no lookup-by-ID exists (section 17), so this state cannot occur | Not built. |
| API unavailable | Any call, network failure or 5xx with no envelope | A generic "Can't reach the server" `Alert`, distinct from a typed `ApiError` — the one place a non-typed fallback message is shown, since there is truthfully no structured error to show. |

## 15. Accessibility and responsiveness

**Accessibility (required, not post-MVP polish):**

- Every interactive control (file drop slots, buttons, tabs) is keyboard-operable; drop zones also
  expose a real `<input type="file">` reachable by keyboard/screen reader, never drag-and-drop-only.
- All form controls have associated `<label>`s; icon-only controls (if any) get `aria-label`.
- Visible focus rings kept (never `outline: none` without a replacement focus style).
- Schedule/unscheduled/comparison tables are real `<table>` markup with `<th scope="col">` headers
  — not `<div>` grids — so screen readers announce row/column context correctly.
- Every status distinction (generated vs. simulated, comparable vs. not, error severity) pairs a
  text label/icon with any color used — never color alone.
- Tailwind color choices meet WCAG AA contrast for body text and interactive elements.

**Responsiveness:** desktop-first (dispatchers are workstation users, per the product definition).
Tables scroll horizontally within their own container on a tablet-width viewport rather than
breaking the page layout; the workspace remains usable (not visually broken) down to a typical
tablet width. No mobile-specific layout, condensed navigation, or touch-first redesign is built —
explicitly out of scope this stage.

## 16. Minimal backend/API changes required

Exactly one new capability, three small file additions, zero modification to any existing route,
DTO, or business-logic module:

1. **New**: `dispatch_api/api/routers/imports.py` — `POST /v1/imports/csv` (section 8).
2. **New**: `dispatch_api/api/dto/csv_import.py` — `CsvImportResponseDTO` and its nested DTOs
   (section 8).
3. **Small addition** to the existing `dispatch_api/api/dto/scheduling_request.py`:
   `scheduling_request_dto()`, the reverse mapper the new endpoint needs (section 8). No existing
   function in that file changes.
4. **New, tiny**: `apps/api/scripts/export_openapi.py` — dumps `app.openapi()` to a file for
   frontend type generation (section 7). Not part of `dispatch_api`'s importable package surface;
   a standalone script.
5. **`app.include_router(imports.router)`** added to `create_app()` in `app.py` — the only touch to
   an existing file outside the four above, one line.

**No CORS middleware is added** — solved entirely on the frontend side via Next.js `rewrites()`
(section 7), which is same-origin from the browser's perspective and needs no backend
configuration. (Approval question Q10 names the alternative — adding `CORSMiddleware` to
`app.py` — for the record, but the rewrite-proxy approach is recommended precisely because it
requires zero backend change.)

**Explicitly not added**, per the instruction and BUILD_PLAN's own scope boundary: `GET` proposal
lookup/CRUD (section 17), mutable schedules, authentication, approval workflow, export, any other
connector API, analytics/telemetry.

## 17. Refresh/session behavior

**V1 frontend is session-local, not persisted/browsable across a fresh navigation.** (Approval
question Q7 — recommend this over adding a new GET endpoint.)

There is no `GET /v1/schedules/{proposal_id}` today, and this spec does not propose adding one —
`ScheduleProposalResponseDTO`'s **full body is already returned inline** by `/generate` and
`/simulate`, so the frontend already holds everything it needs the instant a call succeeds; a new
GET endpoint would only matter for recovering state the frontend itself already had and lost. That
narrow case — a mid-session accidental refresh — is handled without any backend change:
`lib/storage/sessionCache.ts` mirrors `WorkspaceState` (import result, held proposals, selection)
into `sessionStorage` on every change, and rehydrates from it on mount. This survives a refresh or
accidental tab reload within the same browser tab session; it does **not** survive closing the tab,
does not work across devices/browsers, and is explicitly not "proposal history" — there is no list
of past sessions, no way to reopen yesterday's import. This is an honest, minimal answer to "what
happens on refresh," not a persistence feature.

If a future stage's own scope genuinely requires reopening a specific past proposal by ID (e.g. a
shareable link, or multi-session review), that stage should add the minimal
`GET /v1/schedules/proposals/{proposal_id}` endpoint itself, with its own approval — not
pre-built here speculatively.

## 18. Testing strategy

**Stack: Vitest + React Testing Library** for unit/component tests (fast, native TypeScript/ESM,
standard pairing with Next.js/Vite-family tooling). **No Playwright/E2E browser automation this
stage** (Approval question Q9 — recommend deferring): the workflow's correctness is proven at the
component/integration level against a mocked API client, and the demo flow (section 20) serves as
the manual end-to-end proof for this stage; adding a real browser+backend+DB E2E harness is
disproportionate scope for a first frontend pass and can be added in a later hardening stage if
justified then.

Test list (mapped to the instruction's required coverage):

1. Import panel: required-file selection state (Import button disabled until all 5 required slots
   filled; enabled once filled; optional slot never required).
2. Import error rendering: given a mocked `success: false` response, every row/import error
   appears with file/row/source-ID/code/message.
3. Successful import state: given a mocked `success: true` response, summary renders and Step 3
   actions become enabled.
4. Generate happy path: mocked successful `/generate` response renders `ScheduleView` with the
   correct rows and a "Generated" badge.
5. Generate API error: mocked typed `ApiError` renders the code-specific `Alert`, not a generic
   toast.
6. Schedule table rendering: column values map correctly from a fixture `AssignmentDTO`.
7. Unscheduled reason rendering: fixture `UnscheduledTripReasonDTO` values map to the correct
   static label; empty list renders the empty state (not a blank table).
8. Generated vs. simulated visual distinction: `ProposalBadge` renders the two distinct badge
   states from `kind`.
9. Compare happy path: mocked `ProposalComparisonResponseDTO` renders compatibility, deltas,
   preference, and change tables correctly.
10. `NOT_COMPARABLE` rendering: mocked `preference: "not_comparable"` renders the explicit banner
    and reasons, with metric deltas still shown, and no "better" language anywhere in the DOM.
11. Proposal identity rendering: `proposal_id`/fingerprints/timestamp render from a fixture DTO,
    never a locally generated ID.
12. Loading/empty/error states: each row of section 14's table gets at least one test.
13. Typed API error handling: `client.ts`'s `apiRequest` throws a well-formed `ApiError` for a
    mocked non-2xx envelope response, and a distinct generic error for a non-JSON/network failure.
14. **Static check — no direct optimizer/business logic in frontend**: a small script/test asserts
    no source file under `apps/web/src` contains scheduling-domain vocabulary that would indicate
    reimplemented logic (e.g. no local IV/HC constant tables, no local CSV column-parsing code) —
    a documentation-and-review check more than an automated one, backed by the fact that
    `lib/api/` is the only place data crosses the wire and nothing else computes schedule facts.
15. **Static check — no Google provider calls from browser**: a grep-based test asserts no
    occurrence of `googleapis`, `maps.googleapis.com`, or a Google API key pattern anywhere under
    `apps/web/src`.
16. **Static check — no `fetch`/network call outside `lib/api/`**: a grep-based test asserts every
    `fetch(` call in `apps/web/src` lives inside `lib/api/client.ts`.
17. **Static check — no `dangerouslySetInnerHTML`**: a grep-based test asserts zero occurrences
    anywhere under `apps/web/src` (section 8/security: CSV-derived and backend-derived strings are
    always rendered as plain React text, never raw HTML).
18. Accessibility basics: `jest-axe` (or equivalent, run under Vitest) against the rendered
    Workspace in each major state (empty, import error, schedule view, comparison view) asserting
    zero critical violations. New, small dev dependency — listed in section 22 for approval.

## 19. File-by-file implementation plan

Not built this turn — listed for the eventual approved implementation pass:

```text
apps/web/
  package.json
  tsconfig.json
  next.config.ts                     (rewrites() -> backend, section 7/16)
  tailwind.config.ts
  postcss.config.mjs
  vitest.config.ts
  .env.example                       (BACKEND_URL, server-side only, never NEXT_PUBLIC_)
  public/
    demo-data/                       synthetic demo CSV bundle (section 20)
      metadata.csv
      trips.csv
      vehicles.csv
      drivers.csv
      pairings.csv
  src/
    app/layout.tsx
    app/page.tsx
    app/globals.css
    components/workspace/Workspace.tsx
    components/workspace/ImportPanel.tsx
    components/workspace/ImportSummary.tsx
    components/workspace/ImportErrorTable.tsx
    components/workspace/ProposalActions.tsx
    components/workspace/ProposalBadge.tsx
    components/workspace/ScheduleView.tsx
    components/workspace/UnscheduledView.tsx
    components/workspace/ProposalTabs.tsx
    components/workspace/ComparisonPicker.tsx
    components/workspace/ComparisonView.tsx
    components/ui/{Button,Badge,Alert,Card,Table,Tabs,FileDropzone,Spinner}.tsx
    lib/api/{client,imports,schedules,health,errors,types}.ts
    lib/state/WorkspaceContext.tsx
    lib/state/useWorkspace.ts
    lib/storage/sessionCache.ts
    lib/labels/unscheduledReasons.ts    (section 10's static code->text lookup)
    lib/labels/comparabilityReasons.ts  (section 12's static code->text lookup)
    types/workspace.ts
  tests/
    (one file per component/module listed above, plus the four static-check tests from section 18)

apps/api/
  scripts/export_openapi.py                     (new)
  src/dispatch_api/api/routers/imports.py         (new)
  src/dispatch_api/api/dto/csv_import.py           (new)
  src/dispatch_api/api/dto/scheduling_request.py    (add scheduling_request_dto(), nothing removed)
  src/dispatch_api/api/app.py                        (add one include_router line)
  tests/api/test_imports_router.py                     (new)
```

## 20. Realistic synthetic demo flow

`apps/web/public/demo-data/*.csv` — a small, explicitly synthetic bundle modeled on the existing
`sample_data.tiny` dataset's values (not copied byte-for-byte, since CSV needs its own file
shapes — same approach already taken for the backend's own CSV test fixtures), downloadable/
selectable directly from the running app so the whole workflow (import → generate → inspect →
re-import a modified copy → simulate → compare) is demonstrable end-to-end without any real
operator or customer data. No PII, no real addresses beyond plausible-looking synthetic
coordinates, matching the existing sample-datasets stage's own labelling discipline.

## 21. Allowed paths

- New: everything under `apps/web/` listed in section 19.
- New: `apps/api/scripts/export_openapi.py`.
- New: `apps/api/src/dispatch_api/api/routers/imports.py`,
  `apps/api/src/dispatch_api/api/dto/csv_import.py`,
  `apps/api/tests/api/test_imports_router.py`.
- Edited (additive only): `apps/api/src/dispatch_api/api/dto/scheduling_request.py` (new function
  only), `apps/api/src/dispatch_api/api/app.py` (one new `include_router` line).
- New: root-level frontend tooling files only if genuinely workspace-wide (e.g. a root
  `pnpm-workspace.yaml` if `packages/shared` is ever used) — not assumed needed by this spec; if
  implementation finds it unnecessary, `apps/web` can be a self-contained pnpm project instead.
- This file: `docs/specs/frontend.md`.
- **No changes** to `dispatch_api/models.py`, `validation.py`, `optimizer.py`, `constraints.py`,
  `independent_validator.py`, `explanations.py`, `services/*`, `connectors/csv/*`, any existing
  route/DTO beyond the one additive function named above, any migration, or `sample_data/*`.

## 22. Verification commands

Backend (unchanged plus the one new router/test file):

```bash
cd apps/api && uv run ruff format --check .
cd apps/api && uv run ruff check .
cd apps/api && uv run mypy
cd apps/api && uv run pytest
```

Frontend (new):

```bash
cd apps/web && pnpm install
cd apps/web && pnpm lint
cd apps/web && pnpm typecheck   # tsc --noEmit
cd apps/web && pnpm test        # vitest run
cd apps/web && pnpm build       # next build, proves the app actually compiles
```

## 23. Every dependency / public-contract / backend change requiring approval

**Q1 — Frontend framework.** Recommend **Next.js 15, App Router**. Alternative: React + Vite.
**Q2 — Package manager.** Recommend **pnpm**. Alternative: npm or yarn.
**Q3 — Styling/component approach.** Recommend **Tailwind CSS + Radix UI primitives** (local
"shadcn"-style copied components, not a runtime UI-framework dependency) for the few components
needing real accessibility behavior (tabs). Alternative: a full component library (e.g. MUI), which
this spec recommends against as heavier than this stage needs.
**Q4 — Data-fetching/state.** Recommend **TanStack Query** for server-state (generate/simulate/
compare/import call lifecycles) + plain React Context for workspace state. Alternative: Redux or
Zustand — recommended against, not justified by this scope.
**Q5 — Type strategy.** Recommend **`openapi-typescript`** (types only) + a hand-written thin
client, generated from a new `apps/api/scripts/export_openapi.py` static export. Alternative:
full client/hook codegen (`orval`), or fully manual DTOs — both recommended against (section 7).
**Q6 — New backend endpoint, `POST /v1/imports/csv`.** Required for the frontend to use the
existing CSV connector at all, per the explicit "do not duplicate the connector in TypeScript"
constraint. This is the one change to the already-closed API boundary this spec proposes; see
section 8 for its exact, minimal shape (one route, one new DTO file, one additive function on an
existing DTO file, one `include_router` line).
**Q7 — Refresh/session behavior.** Recommend **session-local only** (sessionStorage rehydration,
no new backend endpoint). Alternative: add a minimal `GET /v1/schedules/proposals/{proposal_id}`
endpoint now instead — recommended against for V1 (section 17).
**Q8 — Simulation input-editing.** Recommend **re-import modified CSV only**, no in-app field
editing, no new editing API. Alternative: a narrow set of client-side-editable fields mapped back
into a full request — recommended against as premature scope (section 11).
**Q9 — E2E testing.** Recommend **deferring Playwright/browser E2E** this stage; Vitest +
component tests + the manual synthetic demo flow are the proof for this stage. Alternative: one
critical-path Playwright test now.
**Q10 — CORS.** Recommend **Next.js `rewrites()` proxy** (zero backend change). Alternative:
add `CORSMiddleware` to `app.py` — a small, low-risk backend change, but unnecessary if Q10's
recommendation is accepted.

New runtime/dev dependencies this spec would introduce (all requiring explicit approval before
`pnpm add`, per CLAUDE.md): `next`, `react`, `react-dom`, `typescript`, `tailwindcss`,
`@radix-ui/react-tabs` (and any other single-primitive Radix package actually used),
`class-variance-authority` or `clsx` (small variant-class helpers), `@tanstack/react-query`,
`openapi-typescript` (dev), `vitest`, `@testing-library/react`, `@testing-library/jest-dom`,
`jest-axe` (or equivalent accessibility-testing dev dependency), `eslint`/`eslint-config-next`
(dev). No dependency beyond this list is proposed.

## 24. What would over-engineer this stage (explicitly not built)

A `/schedules/[proposalId]` route or any GET-by-ID persistence; in-app field editing for
simulation; a drag/drop dispatch board; a timeline/gantt schedule view; XLSX/ZIP import; a design-
system package; Redux/Zustand or any heavy state library; a full generated API client/hooks
platform; Playwright/E2E automation; CI wiring to auto-check generated-types freshness;
authentication, roles, or approval-workflow UI/language; export; vendor connectors; agent/MCP;
analytics/telemetry; mobile-first redesign; CORS middleware (solved via proxy instead); any change
to `/generate`, `/simulate`, `/compare`, `/healthz`, or any deterministic-core/service/connector
module.
