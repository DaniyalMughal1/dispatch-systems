# Dispatch Systems CodeRouter memory

`AGENTS.md` is the compact context index. The cited source documents remain authoritative and
must be read when relevant. Never copy their contents here or create a competing policy layer.

- Phase 3D, optimization-quality, explanations, sample-datasets, independent-validator,
  travel-provider, and application-services are all complete and closed: SO1 and SO2 are the
  accepted objective set for the current MVP (no SO3), benchmarked, both invariant-failure paths
  are runtime-tested, `dispatch_api.explanations.explain_result` produces typed facts strictly
  downstream of `schedule()` (no rendering/API/persistence/agent layer), five explicitly SYNTHETIC
  representative datasets exist under `sample-data/`/`apps/api/sample_data/` with internally
  reviewed, measured expected outcomes -- not operator-reviewed; no external operator/dispatcher has
  evaluated them yet -- `dispatch_api.independent_validator` independently verifies HC1-HC13
  compliance and result-integrity invariants against a produced `SchedulingResult`, never importing
  `optimizer.py` or OR-Tools -- `dispatch_api.production_travel.GoogleRoutesTravelTimeProvider`
  implements the existing, unmodified `TravelTimeProvider` against Google Routes API with additive
  batching (measured 66 matrix requests for `normal`, 132 for `stress`), covered by mocked-transport
  and optimizer-regression tests only -- **not yet live-verified** against the real API (no key was
  configured locally; that verification is a new, unchecked MVP-pilot-gate requirement, not a
  completed one) -- and `dispatch_api.services.generate_schedule`/`simulate_schedule` are now the
  required product-facing orchestration boundary (input validation -> optimizer ->
  `validate_schedule_or_raise` -> explanations -> typed result; independent validation is wired in
  at this boundary, no successful result exists after a validation failure) --
  `dispatch_api.services.compare_proposals(baseline, candidate) -> ProposalComparison` is also now
  complete: pure, deterministic, side-effect-free proposal comparison, independent of
  `generate_schedule`/`simulate_schedule`, returning factual metric deltas and typed assignment/
  exception change facts even for non-equivalent proposals while withholding SO1/SO2 objective
  preference (`NOT_COMPARABLE`) unless input fingerprint, objective set, operating day, and
  fingerprint-schema semantics all match -- no SO3, no LLM/natural-language summary, no combined
  `simulate_and_compare` service -- and `dispatch_api.api` is also now complete: `POST
  /v1/schedules/generate`/`simulate`/`compare` and `GET /healthz`, thin transport-only controllers
  over `dispatch_api.services` (a static tripwire test blocks any controller from importing
  `optimizer.py` or calling `independent_validator.validate_schedule*`/`explanations.explain_result`
  directly), backed by minimum PostgreSQL/SQLAlchemy 2.x/Alembic persistence (`scheduling_requests`,
  `proposals`, `idempotency_records`, `audit_events`) with database-constraint-authoritative
  idempotency and strict success-path transaction atomicity -- `/compare` accepts only persisted
  proposal IDs, never client-submitted schedule/explanation payloads; no authenticated caller
  identity exists yet (`actor_id` is always `NULL`) -- the `database` stage is also complete: a
  stage-gap analysis found the api stage had already delivered this stage's independently actionable
  core persistence, then fixed a recursive-retry bug in expired-`Idempotency-Key` reclaim
  (INSERT-against-still-existing-primary-key -> `RecursionError` -> `500`, replaced with a
  non-recursive, database-authoritative conditional `UPDATE`) and added permanent Alembic migration
  and `scheduling_requests`-dedup regression coverage -- and the `csv-import` stage is also now
  complete: `dispatch_api.connectors.csv.import_csv_bundle` is the first inbound connector, a pure
  adapter (never calling `optimizer.py` or `dispatch_api.services`) mapping a fixed-schema CSV
  bundle (`metadata.csv`/`trips.csv`/`vehicles.csv`/`drivers.csv`/`pairings.csv`, optional
  `vehicle_type_compatibility.csv`) into the existing, unmodified `SchedulingRequest` via a two-pass
  structural-then-canonical design (canonical pass calls the existing, unmodified
  `validate_scheduling_request()`, never duplicating IV1-IV9); all-or-nothing, no
  `SchedulingRequest` on any error; CSV source IDs are used directly as canonical
  `TripId`/`VehicleId`/`DriverId`, scoped to the imported bundle only, never claimed globally
  unique; every result carries typed `ImportProvenance`/`RowProvenance` (source filenames, row
  numbers, source entity IDs, content hashes, import identity/timestamp) -- **not** durably
  persisted anywhere yet -- and the `frontend` stage is also now complete: `apps/web` (Next.js/App
  Router, client-rendered) is a single-page (`/`) operator workspace over the existing, unmodified
  `dispatch_api.api` -- import CSV, review validity, generate/simulate, inspect schedule/
  unscheduled explanations, re-import modified data, simulate, compare -- no route-per-step
  navigation, no proposal history/retrieval UI, fully ephemeral workspace state (no browser storage
  of scheduling data). Adds `POST /v1/imports/csv` (thin adapter over `import_csv_bundle`,
  connector-decided outcomes always `200`) and a path-aware `PayloadSizeLimitMiddleware` (existing
  `/v1/schedules/*` unchanged at 5MB; `/v1/imports/csv` alone at ~32 MiB). A measured, narrow
  mismatch is recorded, not resolved: the connector's own theoretical maximum can produce a
  `SchedulingRequest` JSON marginally over the unwidened 5MB `/generate`/`/simulate` limit; every
  realistic tested scale has no mismatch, and neither limit was widened. No approval, execution, or
  actor-identity persistence exists; those remain owned by later stages -- and the `manual-overrides`
  stage is also now complete: `dispatch_api.overrides.apply_manual_overrides` is a pure, no-I/O
  function applying one of nine approved typed override changes (trip pickup window, dropoff window,
  appointment time, required vehicle type, passenger count, wheelchair passenger count, trip
  exclusion, vehicle availability window, driver shift) to a baseline's reconstructed
  `SchedulingRequest`, never mutating the baseline or any `SchedulingResult`. `POST
  /v1/schedules/{proposal_id}/overrides/simulate` reconstructs the trusted baseline from persisted
  canonical JSON, applies the override, and re-simulates via the existing, unmodified
  `simulate_schedule()` (never `generate_schedule()`); a successful override atomically persists the
  new simulation proposal, a `manual_overrides` trace row, and an audit event -- a rejected attempt
  gets only a best-effort audit row, never a `manual_overrides` row. `Idempotency-Key` is required on
  this endpoint. Comparison against the baseline stays the existing, separate `/compare` call the
  frontend makes itself. Forced assignment, locked pairings, exact-pickup-time locks, and new-trip
  creation remain explicitly unsupported. Verified against a real local PostgreSQL instance (migration
  cycle, foreign-key enforcement, atomic persistence, idempotency replay/conflict, rollback-orphan
  behavior). The `approval-workflow` stage is also now complete: a new `approvals` table
  (`approval_id`, `proposal_id` `UNIQUE`, `proposal_version`, `proposal_fingerprint`,
  `input_fingerprint`, `approved_at`, `correlation_id`, `actor_id` always `NULL`, `note`) backs
  `POST /v1/schedules/{proposal_id}/approve`. `approve_proposal()`/`check_proposal_approval()`/
  `require_exact_proposal_approval()` (deliberately not named `require_valid_approval`, to avoid
  implying execution authorization) require BOTH `proposal_fingerprint` and `input_fingerprint` to
  match before approving. This proves only that a human approved this exact persisted proposal --
  it does not prove operational/execution readiness; routing/external-data freshness is still
  unbound (`TravelEstimate`/provider identity are still never persisted). Both generated and
  simulated proposals are approvable; one approval per proposal, enforced by a `UNIQUE(proposal_id)`
  constraint, with no revoke/history endpoint. `Idempotency-Key` is required. Verified against a
  real local PostgreSQL instance (migration cycle, FK/UNIQUE enforcement, atomic persistence,
  idempotency replay/conflict, rollback-orphan behavior; 20/20 `live_db` tests). The `exports`
  stage is also now complete: `dispatch_api.services.exports` (pure builders) plus
  `exports_csv`/`exports_zip` produce one deterministic ZIP (`schedule.csv`, `exceptions.csv`,
  `manifest.json`, fixed order) from an exact, already-approved proposal. `POST
  /v1/schedules/{proposal_id}/exports` requires both `expected_proposal_fingerprint` and
  `expected_input_fingerprint` to match the canonical persisted proposal, then calls
  `require_exact_proposal_approval()` before building anything -- an unapproved proposal cannot
  export. `Idempotency-Key` is required; same key regenerates byte-identical bytes from the
  persisted `exports` row's own `generated_at` (never wall-clock on replay). The manifest carries
  `routing_snapshot_bound: false`/`operational_readiness: false` plus a factual caveat -- this
  proves only that an exact, human-approved proposal was exported, never execution/dispatch/
  write-back/routing readiness. A contract-only `ApprovedScheduleWritebackPort` Protocol
  (`dispatch_api/connectors/outbound.py`) satisfies the "define, but do not yet connect" outbound
  port requirement -- zero implementations, zero callers, proven by a static tripwire. Verified
  against a real local PostgreSQL instance (migration cycle, both FKs enforced, atomic
  persistence, exact content-hash match, idempotency replay/conflict, rollback-orphan behavior,
  approved-only gate; 28/28 `live_db` tests). Active stage is now `pilot`; no work on it or any
  later stage is authorized without a new approved spec.
- Existing scheduling foundation: typed models, IV1-IV9 validation, travel abstraction,
  HC1-HC13, `evaluate_pairing_sequence`, the deterministic CP-SAT optimizer, and the explanations
  layer.
- Agent-ready architecture: later UI/API/connectors/future MCP tools call shared typed application
  services; simulation is side-effect-free; consequential actions require proposal-bound human
  approval and audit; connectors stay outside the deterministic core; external-agent access is
  post-MVP.
- Low-risk docs, tests, and mechanical work may use Qwen through OpenRouter.
- Planning, review, high-risk implementation, and protected decisions use Claude.
- OpenAI is reserved for supervisory or approval reasoning when explicitly forced and supported.
- Stop for every condition listed in `AGENTS.md` and `docs/DEVELOPMENT_WORKFLOW.md`.
