# Frontend Stage — First Operator Web UI

## Status

**Approved for implementation**, with the modifications recorded in section 23 (Q1-Q10, all
resolved) — most consequentially Q6's request-size correction (section 8) and Q7's reversal from
sessionStorage rehydration to a fully ephemeral, no-persistence workspace (section 17). Written for
the `frontend` build-plan stage per its BUILD_PLAN scope: "Build the operator UI on the same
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

**Approved: Next.js (App Router), TypeScript, pnpm.** (Q1/Q2.) "Next.js" is the architectural
choice recorded here — the specific release is explicitly **not** part of that decision. At
implementation time, select a current stable Next.js release compatible with the rest of the
approved toolchain, pin the resolved version in `package.json`/the pnpm lockfile, and report the
exact installed version (see the implementation report). No unrelated repository tooling
(Python/backend dependency versions, `uv`, `ruff`, `mypy` versions) is touched by this stage.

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
      WorkspaceContext.tsx        — React Context provider (section 6); in-memory only, no
                                    persistence layer (section 17)
      useWorkspace.ts              — the one hook components use to read/mutate workspace state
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

**`WorkspaceState` lives in memory only (React Context state), with no localStorage/sessionStorage
mirror of any kind (Q7, section 17).** TanStack Query owns only the request lifecycle
(loading/success/error, retry/cancellation bookkeeping) for each mutation — it is never treated as
a second source of business truth; the moment a mutation succeeds, its result is copied into
`WorkspaceState` and TanStack Query's own cache is not separately consulted for rendering.

## 7. API client / type strategy

**Approved (Q5): generate TypeScript types (not a runtime client) from FastAPI's own OpenAPI
schema via `openapi-typescript`** (a single zero-runtime-dependency dev tool that emits one `.d.ts`
file; no server needs to be running at generation time). Every request/response shape the frontend
uses is imported from this generated file — **no DTO interface is ever hand-duplicated** anywhere
else in `apps/web` (a component that needs `ScheduleProposalResponseDTO`'s shape imports the
generated type, it does not redeclare it).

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

**Approved (Q6): the connector cannot be reached from a browser today, and must not be duplicated
in TypeScript.** The only viable smallest-correct option is a new, thin backend multipart endpoint
— the one backend/public-contract change this spec makes, flagged precisely because it touches the
already-closed API boundary.

**`POST /v1/imports/csv`**, `operation_id="importCsvV1"` (new router,
`dispatch_api/api/routers/imports.py`), matching the existing `generateScheduleV1`/
`simulateScheduleV1`/`compareSchedulesV1`/`healthCheck` operation-ID convention exactly:

- Accepts `multipart/form-data` with up to six optional parts, keyed by the connector's own fixed
  filenames: `metadata.csv`, `trips.csv`, `vehicles.csv`, `drivers.csv`, `pairings.csv`,
  `vehicle_type_compatibility.csv`. Every part is `UploadFile | None` at the FastAPI parameter
  level — **the endpoint does not decide what's "required"**; it reads whichever parts are present
  into `dict[str, bytes]` and hands that straight to
  `dispatch_api.connectors.csv.import_csv_bundle`, which already has its own correct
  `MISSING_REQUIRED_FILE` logic and its own row-level validation. **No CSV validation is
  reproduced in the controller** — the handler's own code never inspects file contents, only reads
  bytes and forwards them.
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
- **No import history, no `GET` endpoint, no persisted import record, no background job.** Every
  call is stateless: read the uploaded bytes, run the connector, return the result. Nothing is
  written to any table.

### Exact status-code contract (defined here, before implementation, per Q6)

| Outcome | HTTP status | Body |
|---|---|---|
| Connector ran, bundle fully valid | `200 OK` | `CsvImportResponseDTO` with `success: true`, populated `scheduling_request`/`provenance`, empty error lists |
| Connector ran, bundle invalid (missing file, malformed row, canonical IV failure, anything `CsvImportResult` itself would report) | `200 OK` | `CsvImportResponseDTO` with `success: false`, `scheduling_request: null`, populated `row_errors`/`import_errors` |
| Multipart request itself is malformed (wrong content-type, undecodable body) | `422` | Existing `ErrorResponseDTO` envelope, `REQUEST_SCHEMA_INVALID`, via FastAPI's existing `RequestValidationError` handler — unchanged, reused as-is |
| Request body exceeds this route's size limit (below) | `413` | Existing `ErrorResponseDTO` envelope, `REQUEST_TOO_LARGE` |
| A genuinely unexpected internal failure (not a connector-reported outcome) | `500` | Existing `ErrorResponseDTO` envelope, `INTERNAL_ERROR` |

A malformed CSV row is **never** a 4xx/5xx — it is expected, data-shaped output the connector was
explicitly designed to return rather than raise (`docs/specs/csv-import.md` section 16: "never
raises for malformed user data"). Only a genuine HTTP/transport/schema/internal failure gets a
non-200 status. This mirrors `CsvImportResult.success` directly: the HTTP layer adds no new notion
of success/failure beyond what the connector already decided.

### Request-size limit (Q6's required correction)

The existing `PayloadSizeLimitMiddleware` enforces a single **5 MB** cap on every request body.
The CSV connector independently permits **up to 5 MB per file**, across up to 6 files — so a
connector-valid bundle (well within `docs/specs/csv-import.md`'s own approved per-file limits) can
legitimately exceed 5 MB in total, and would be incorrectly rejected at the transport layer before
ever reaching the connector.

**Fix: make `PayloadSizeLimitMiddleware` path-aware, with two explicit constants:**

```python
MAX_REQUEST_BODY_BYTES = 5 * 1024 * 1024          # unchanged -- /v1/schedules/*, unchanged contract
MAX_IMPORT_REQUEST_BODY_BYTES = 32 * 1024 * 1024  # new -- /v1/imports/csv only
```

- **`/v1/schedules/generate`, `/simulate`, `/compare`, `GET /healthz` keep the existing 5 MB
  limit, byte-for-byte unchanged** — this spec does not widen the already-closed scheduling API's
  contract.
- **`/v1/imports/csv` alone gets the new 32 MiB (33,554,432-byte) limit.** Derivation, documented
  in code where the constant is defined: 6 files × 5 MiB/file (the connector's own approved
  per-file ceiling, `docs/specs/csv-import.md` section 14) = 30 MiB: the connector-valid worst
  case. 32 MiB leaves ~2 MiB of headroom for multipart framing overhead (boundary delimiters and
  per-part headers, a few hundred bytes each × 6 parts — negligible, but the constant is chosen to
  comfortably exceed it rather than sit exactly on the theoretical minimum). This does **not**
  reduce the connector's own 5 MB-per-file limit — both limits remain independently true and
  compose correctly: a single file over 5 MB still fails inside the connector
  (`FILE_TOO_LARGE`, still returned as `200`/`success: false`, per the status table above); a
  request whose *total* multipart body exceeds 32 MiB fails at the middleware, before the connector
  ever runs, exactly like the existing 5 MB guard does for the JSON endpoints today.
- The middleware's path check dispatches on `scope["path"]` (or the matched route, if a cleaner
  mechanism is available at implementation time) — a small, explicit `if` on a known path prefix,
  not a generic per-route configuration framework. Global request-size protection is **not**
  removed for any route; every route still has *some* explicit cap.

### Verifying the reverse direction: can an imported `SchedulingRequest` exceed the existing 5 MB `/generate`/`/simulate` limit?

Required by Q6 before any implementation change to the existing scheduling API limit: **measure,
do not assume.** A JSON `SchedulingRequestDTO` body is verbose relative to its source CSV (every
object repeats its field names; CSV repeats only the header once) — so even though a
connector-valid CSV bundle can be as large as ~30 MB of CSV text, the resulting JSON could
plausibly be larger still per logical row, or smaller in total if row *counts* driving that 30 MB
were themselves the limiting factor rather than 2,000-character field payloads. This is a real
question with a concrete, measurable answer, not a judgment call — see the implementation report
for the actual measured figures (both a realistic-scale bundle and the connector's own
theoretical-maximum bundle). **If the measurement finds a connector-valid bundle whose resulting
`SchedulingRequestDTO` JSON exceeds 5 MB, `/generate`/`/simulate`'s existing 5 MB limit is
NOT widened by this stage** — that would be silently reopening the already-closed scheduling API
contract, which this spec does not have authorization to do. The finding is reported as a concrete,
named mismatch for a separate decision instead.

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

**Editable fields in V1: none (Q8 — approved as recommended: re-import only).** Exact approved
workflow:

```text
generated baseline
      |
operator changes CSV externally
      |
re-import
      |
valid new SchedulingRequest
      |
simulate
      |
compare baseline vs simulation
```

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
already makes it. No trip CRUD, no inline table editing, no drag/drop, no mutable-schedule resource
of any kind is added — re-import is the only mutation path this stage provides.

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
- `proposal_version` (currently always `1`, per the backend's own honest "no mutable schedule
  exists yet" framing) — shown alongside `proposal_id`, never hidden or assumed.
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
| Workspace reset after refresh | Page (re)load, always | The workspace always starts from the empty "no data imported" state — this is not an error, just V1's honest starting point (section 17); no "recovering your session..." message is shown because there is genuinely nothing to recover. |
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
5. **`app.include_router(imports.router)`** added to `create_app()` in `app.py`.
6. **`PayloadSizeLimitMiddleware` made path-aware** (still in `app.py`): the existing 5 MB limit is
   preserved byte-for-byte for every existing route; a new, separate 32 MiB limit applies only to
   `/v1/imports/csv` (section 8's request-size subsection has the exact constants and derivation).
   This is the only change to an existing behavior anywhere in `dispatch_api.api`.

**No CORS middleware is added** — solved entirely on the frontend side via Next.js `rewrites()`
(section 7), which is same-origin from the browser's perspective and needs no backend
configuration. (Approval question Q10 names the alternative — adding `CORSMiddleware` to
`app.py` — for the record, but the rewrite-proxy approach is recommended precisely because it
requires zero backend change.)

**Explicitly not added**, per the instruction and BUILD_PLAN's own scope boundary: `GET` proposal
lookup/CRUD (section 17), mutable schedules, authentication, approval workflow, export, any other
connector API, analytics/telemetry.

## 17. Refresh/session behavior

**Modified from the original proposal (Q7): V1 workspace state is fully ephemeral. No
`GET /v1/schedules/{proposal_id}` is added, and no raw operational/scheduling data (imported
`SchedulingRequest`, CSV-derived data, proposal payloads, explanations) is written to
`sessionStorage`/`localStorage` merely to survive a refresh.**

On a browser refresh, `WorkspaceState` is gone — the page reloads into the same empty "no data
imported" starting state described in section 14's "Workspace reset after refresh" row. The
operator re-imports and continues; nothing attempts to silently recover the prior state. This is
intentional, not an oversight: there is no authentication or history/retrieval semantics in this
product yet, and browser-side persistence of transportation operational data (trip pickup
locations, passenger counts, driver/vehicle identifiers) is not justified for an MVP stage that
has neither a security model for that storage nor a real need for it — `ScheduleProposalResponseDTO`
is already fully available the instant a call succeeds, and a lost-on-refresh in-memory value is
the honest cost of not building persistence speculatively.

**Purely cosmetic, non-operational UI state MAY be kept locally if genuinely useful** (e.g. which
panel/tab is expanded) — this is explicitly allowed by Q7, but nothing in this stage's approved
scope currently requires it, so none is built merely to exercise the allowance.

**Server-persisted proposal rows are untouched by this decision** — `/generate`/`/simulate` still
write to `proposals` exactly as they do today; this frontend simply does not yet provide any way to
browse or retrieve that history. A future, explicitly authenticated proposal-history/retrieval
stage can add `GET`-by-ID or a listing endpoint deliberately, with its own spec and approval — not
pre-built here speculatively. *(Historical note: the backend `GET` endpoints were added by the
later `proposal-history` stage — `docs/specs/proposal-history.md` — and its frontend follow-up
built the reopen slice recorded in that spec's section 12: `?proposal=<id>` in the URL, re-fetch
by id on refresh, a Previous proposals panel. Import state stays ephemeral as decided here; still
nothing is written to browser storage.)*

## 18. Testing strategy

**Stack: Vitest + React Testing Library** for unit/component/integration tests (fast, native
TypeScript/ESM, standard pairing with Next.js tooling). **No Playwright/E2E browser automation
this stage (Q9 — approved as recommended, not installed).** The critical workflow is proven through
component tests, mocked HTTP/API client behavior, and frontend integration tests; the demo flow
(section 20) is the manual end-to-end proof for this stage. A true browser E2E test can be added
later once deployment/auth/persistent navigation make it materially useful — not before.

Test list (the complete approved 32-item coverage; frontend items live under `apps/web/tests/`,
backend items under `apps/api/tests/api/`):

1. Empty workspace renders the "no data imported" starting state.
2. Required CSV file selection: Import button disabled until all 5 required slots filled; optional
   slot never required.
3. Missing-file state: a mocked `MISSING_REQUIRED_FILE` import error renders correctly.
4. CSV row-error rendering: file/row/source-ID/field/code/message all appear for a mocked
   `row_errors` entry.
5. Import-level error rendering: same, for a mocked `import_errors` entry.
6. Successful import renders the summary and enables Step 3's actions.
7. Provenance summary: import ID, filenames, accepted/rejected counts, and an abbreviated/copyable
   bundle fingerprint render — never a raw giant hash dump or the full provenance object.
8. Generate happy path: mocked successful `/generate` response renders `ScheduleView` correctly.
9. Generate typed API error: mocked `ApiError` renders its code-specific `Alert`, not a generic
   toast.
10. Schedule table rendering: column values map correctly from a fixture `AssignmentDTO`.
11. Unscheduled reasons/explanations: fixture `UnscheduledTripReasonDTO` values map to the correct
    static label; empty list renders the "All trips scheduled" empty state.
12. Generated badge renders for `kind: "generated"`.
13. Simulation badge explicitly indicates the non-executed state (the literal "Simulation — not
    executed" text/marker is present in the DOM, not just a color difference).
14. Re-import-modified-CSV → simulation flow: a second import (different fixture data) followed by
    "Simulate" appends a new held proposal without discarding the existing generated baseline.
15. Comparison comparable state: mocked `preference: "candidate_preferred"`/`"baseline_preferred"`/
    `"objective_tie"` render the exact backend result, no invented tie-breaker.
16. `NOT_COMPARABLE` state: mocked `preference: "not_comparable"` renders the explicit banner and
    reasons, no "better"/"worse" language anywhere in the DOM.
17. Factual deltas still rendered for `NOT_COMPARABLE`: the metrics table is present and populated
    even when preference is withheld.
18. Proposal identity rendering: `proposal_id`/`proposal_version`/fingerprints/timestamp render
    from a fixture DTO, never a locally generated ID.
19. Loading states: at least one test per in-progress state in section 14's table (import,
    generate, simulate, compare).
20. API-unavailable state: a network-failure mock renders the generic "Can't reach the server"
    alert, distinct from a typed `ApiError`.
21. Correlation-ID error rendering: a mocked `ApiError` with a `correlationId` renders it in the
    expandable/support-oriented error detail.
22. **Static check — no raw scheduling/business-rule implementation in the frontend**: asserts no
    source file under `apps/web/src` contains reimplemented IV/HC constant tables or CSV
    column-parsing logic.
23. **Static check — the API client is the only normal HTTP boundary used by UI components**: a
    grep-based test asserts every `fetch(` call in `apps/web/src` lives inside `lib/api/client.ts`.
24. **Static check — no Google/provider browser calls**: a grep-based test asserts no occurrence of
    `googleapis`, `maps.googleapis.com`, or a Google API key pattern anywhere under `apps/web/src`.
25. Basic keyboard/accessibility behavior: `jest-axe` (run under Vitest) against the rendered
    Workspace in each major state (empty, import error, schedule view, comparison view) asserts
    zero critical violations; a keyboard-navigation test tabs through the import panel's file
    controls and confirms focus order/visibility.
26. OpenAPI generated types compile: `pnpm typecheck` passing is itself the assertion — a dedicated
    test also imports one generated type and constructs a minimal literal of that shape, so a
    silently-empty/broken generation is caught even if nothing else references that type yet.
27. CSV endpoint, valid bundle (backend): `POST /v1/imports/csv` with a synthetic valid bundle
    returns `200`, `success: true`, and a `scheduling_request` that round-trips correctly.
28. CSV endpoint, malformed-data result (backend): a synthetic invalid bundle (e.g. missing file,
    bad row) returns `200`, `success: false`, with the expected error entries — proving bad data
    never becomes a 4xx/5xx.
29. CSV endpoint request-size behavior (backend): a multipart body between 5 MB and 32 MiB is
    accepted (proving the path-aware limit actually widened for this route); a body over 32 MiB is
    rejected `413`.
30. Existing scheduling endpoints retain their 5 MB limit (backend): a regression test posts a
    >5 MB JSON body to `/v1/schedules/generate` and confirms it still `413`s, unchanged.
31. Import endpoint uses its separately-approved aggregate multipart limit, confirmed distinct from
    (30) by the same test module — both constants asserted by value, not just by behavior, so a
    future accidental edit to either is caught immediately.
32. `/healthz`/frontend backend-connectivity state, if implemented: a header indicator reflects a
    mocked healthy/unhealthy `checkHealth()` result.

Also, from the original proposal, still required: a static check that zero
`dangerouslySetInnerHTML` occurrences exist anywhere under `apps/web/src` (CSV-derived and
backend-derived strings are always rendered as plain React text).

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
    lib/labels/unscheduledReasons.ts    (section 10's static code->text lookup)
    lib/labels/comparabilityReasons.ts  (section 12's static code->text lookup)
    types/workspace.ts
  tests/
    (one file per component/module listed above, plus the four static-check tests from section 18)

apps/api/
  scripts/export_openapi.py                     (new)
  openapi.json                                    (new, generated output -- committed; regenerated
                                                    by re-running the script, section 7)
  src/dispatch_api/api/routers/imports.py         (new)
  src/dispatch_api/api/dto/csv_import.py           (new)
  src/dispatch_api/api/dto/scheduling_request.py    (add scheduling_request_dto(), nothing removed)
  src/dispatch_api/api/app.py                        (add include_router line + path-aware
                                                        PayloadSizeLimitMiddleware, section 8/16)
  tests/api/test_imports_router.py                     (new -- covers test-list items 27-29)
  tests/api/test_request_size_limits.py                 (new -- covers test-list items 30-31)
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
  `apps/api/tests/api/test_imports_router.py`,
  `apps/api/tests/api/test_request_size_limits.py`, `apps/api/openapi.json` (generated).
- Edited (additive only): `apps/api/src/dispatch_api/api/dto/scheduling_request.py` (new function
  only), `apps/api/src/dispatch_api/api/app.py` (one new `include_router` line + the path-aware
  `PayloadSizeLimitMiddleware` change, section 8/16 — the one behavioral change to an existing
  file this stage makes).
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
cd apps/api && uv run --no-sync python scripts/export_openapi.py   # regenerate openapi.json
cd apps/web && pnpm install
cd apps/web && pnpm gen:api-types   # openapi-typescript ../api/openapi.json -o src/lib/api/types.ts
cd apps/web && pnpm lint
cd apps/web && pnpm typecheck   # tsc --noEmit
cd apps/web && pnpm test        # vitest run
cd apps/web && pnpm build       # next build, proves the app actually compiles
```

## 23. Every dependency / public-contract / backend change requiring approval

All ten resolved. Recorded here for the permanent record (mirrors
`docs/PROJECT_DECISIONS.md`'s eventual closeout entry):

- **Q1 — Frontend framework. APPROVED WITH VERSION CLARIFICATION.** Next.js, App Router,
  TypeScript. The specific Next.js release is an implementation-time choice (a current stable
  release compatible with the rest of the toolchain), not itself an architectural decision — pinned
  in `package.json`/lockfile and reported after implementation. Primarily client-rendered; no
  SSR/server-component complexity added merely because Next.js supports it.
- **Q2 — Package manager. APPROVED.** pnpm, scoped to `apps/web`. Only the minimum
  package/workspace configuration needed for `apps/web` is created — the Python/backend workspace
  is not restructured.
- **Q3 — Styling/components. APPROVED.** Tailwind CSS + Radix UI primitives where genuinely useful
  (tabs), small repository-owned components in the shadcn composition pattern. No MUI/Ant
  Design/Chakra/other full component framework. Only components actually used by the operator
  workspace are added — not the entire shadcn catalog.
- **Q4 — State/data-fetching. APPROVED.** TanStack Query for HTTP/server-mutation state only; no
  Redux/Zustand/MobX. Ordinary React local state (via `WorkspaceContext`) for selected proposal,
  workspace view state, file-selection state, and other purely local UI concerns. TanStack Query is
  never treated as a source of business truth (section 6).
- **Q5 — Type strategy. APPROVED.** `openapi-typescript` generates TypeScript types (not a runtime
  client) from the real FastAPI OpenAPI document; one small handwritten typed client around
  `fetch`. Generation is deterministic (static `openapi.json` export, no live server dependency),
  documented via a `pnpm gen:api-types` script, and the generated type file is committed so a fresh
  checkout builds without the backend running. No DTO interface is manually duplicated elsewhere.
  The handwritten client exposes exactly `importCsv`, `generateSchedule`, `simulateSchedule`,
  `compareSchedules`, `healthCheck` — nothing scattered across components.
- **Q6 — New backend endpoint, `POST /v1/imports/csv`. APPROVED WITH REQUIRED REQUEST-LIMIT
  CORRECTION.** A thin adapter over `import_csv_bundle`, reproducing no CSV validation itself
  (section 8). The request-size mismatch between the existing 5 MB whole-request limit and the
  connector's 5 MB-per-file × 6-file ceiling is fixed with a path-aware middleware: the existing
  `/v1/schedules/*` routes keep their 5 MB limit exactly as before; `/v1/imports/csv` alone gets an
  explicit, documented 32 MiB limit (derivation: 6 × 5 MiB = 30 MiB connector-valid worst case + a
  ~2 MiB multipart-overhead margin). Neither limit is removed or silently reduced — see section 8's
  full subsection and the implementation report for the measured question of whether a
  connector-valid `SchedulingRequest` can itself exceed the *existing, unwidened* 5 MB
  `/generate`/`/simulate` limit. All-or-nothing CSV semantics are preserved at the HTTP layer via
  the exact status-code contract in section 8 (malformed CSV data is always `200`, never a 4xx/5xx);
  `operation_id="importCsvV1"` matches the existing naming convention. No import history, GET
  endpoint, persisted import record, or background job is added.
- **Q7 — Refresh/session behavior. MODIFIED.** No `GET /v1/schedules/{proposal_id}` is added, and
  no raw operational/scheduling data is written to `sessionStorage`/`localStorage`. V1 workspace
  state is intentionally ephemeral — a refresh returns to the empty starting state (section 17).
  Purely cosmetic, non-operational local UI state is allowed if useful, but none is built this
  stage since nothing in scope currently needs it. Server-persisted proposal rows are unaffected;
  a future authenticated history/retrieval stage owns adding real lookup deliberately.
- **Q8 — Simulation input-editing. APPROVED.** Re-import a modified CSV bundle only — no in-app
  field editing, no trip CRUD, no inline table editing, no drag/drop, no mutable-schedule resource
  (section 11's exact workflow diagram).
- **Q9 — E2E testing. APPROVED.** No Playwright this stage. Vitest + React Testing Library
  component/integration tests against a mocked API client cover the critical workflow (section 18's
  32-item list); a true browser E2E test is deferred until deployment/auth/persistent navigation
  make it materially useful.
- **Q10 — CORS. APPROVED.** No `CORSMiddleware` added to FastAPI. Next.js `rewrites()` proxies
  same-origin `/api/...` browser calls to a server/config-only `BACKEND_URL` (never a
  `NEXT_PUBLIC_*` variable). Google Routes credentials and any database credentials stay
  backend-only and are never referenced by any frontend environment variable; the browser never
  calls Google Routes directly (unchanged — it already couldn't).

New runtime/dev dependencies this spec introduces (approved; exact resolved versions reported after
implementation): `next`, `react`, `react-dom`, `typescript`, `tailwindcss`, `@radix-ui/react-tabs`
(and any other single-primitive Radix package actually used), `class-variance-authority` or `clsx`
(small variant-class helpers), `@tanstack/react-query`, `openapi-typescript` (dev), `vitest`,
`@testing-library/react`, `@testing-library/jest-dom`, `jest-axe` (or equivalent
accessibility-testing dev dependency), `eslint`/`eslint-config-next` (dev). No dependency beyond
this list is approved; Playwright is explicitly **not** installed this stage (Q9).

## 24. What would over-engineer this stage (explicitly not built)

A `/schedules/[proposalId]` route or any GET-by-ID persistence; in-app field editing for
simulation; a drag/drop dispatch board; a timeline/gantt schedule view; XLSX/ZIP import; a design-
system package; Redux/Zustand or any heavy state library; a full generated API client/hooks
platform; Playwright/E2E automation; CI wiring to auto-check generated-types freshness;
authentication, roles, or approval-workflow UI/language; export; vendor connectors; agent/MCP;
analytics/telemetry; mobile-first redesign; CORS middleware (solved via proxy instead); any change
to `/generate`, `/simulate`, `/compare`, `/healthz`, or any deterministic-core/service/connector
module.
