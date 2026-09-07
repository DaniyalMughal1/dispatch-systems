# Scheduling API — First Versioned HTTP Contract

## Status

**Approved.** Architecture, endpoints, DTOs, error contract, correlation-ID mechanism, persistence
schema, idempotency design (including race-safety), audit/transaction semantics, canonical
serialization refactor, migration strategy, and dependency choices were approved with the
modifications recorded inline below. This revision supersedes the original proposal.

This is the `docs/BUILD_PLAN.md` `api` stage: "Expose the approved services through versioned typed
HTTP contracts; controllers contain no business logic." It exposes the already-approved
`dispatch_api.services` capabilities (`generate_schedule`, `simulate_schedule`, `compare_proposals`)
through a thin typed HTTP layer. It does not change HC1-HC13, SO1/SO2, IV1-IV9, the optimizer, the
independent validator, the explanations layer, or any existing `dispatch_api.services` public
contract. No frontend, CSV import, authentication/authorization, agent/MCP tools, vendor
connectors, approval execution, export, billing, live GPS, dynamic re-optimization, or new
optimizer objective.

## Goal

```text
HTTP request -> boundary parsing/validation -> application service -> typed HTTP response
```

Controllers are thin: parse and structurally validate a request, call exactly one
`dispatch_api.services` function, map its typed result or typed error to an HTTP response, and
durably persist what that call's own semantics require. Controllers never call
`optimizer.schedule()`, `independent_validator.validate_schedule*`, or
`explanations.explain_result()` directly, and never duplicate IV1-IV9/HC1-HC13/SO1-SO2 logic.

## 1. Inventory of existing API/backend/database scaffolding

Confirmed by direct inspection: zero HTTP/persistence infrastructure exists anywhere in this
repository. `apps/api/pyproject.toml` had only `ortools`/`httpx` (runtime) and `mypy`/`pytest`/
`ruff` (dev) before this stage. `apps/web/` is empty. Root `docker-compose.yml` is a 0-byte file.
`packages/shared/` is empty. No `dispatch_api/api/` package, no `migrations/` directory, no
`tests/api/` directory existed before this stage. Every framework/ORM/migration-tool choice below
is therefore a genuinely new dependency decision (approved in section 18).

This stage builds on, and does not modify the public contract of: `dispatch_api.services`
(`generate_schedule`, `simulate_schedule`, `compare_proposals`, six typed errors, `ScheduleCommand`,
`GenerateScheduleResult`/`SimulationResult`, `ScheduleMetadata`, `comparison_types.*`),
`dispatch_api.models` (`SchedulingRequest` and its children), `dispatch_api.validation` (IV1-IV9 +
`ID_UNIQUENESS`), `dispatch_api.independent_validator` (`ValidationResult`, 21
`ValidationViolationCode` members), `dispatch_api.explanations` (`ScheduledFactCode`,
`UnscheduledReasonCode`), and `dispatch_api.travel.TravelTimeProvider` plus its existing test
doubles (`tests/fakes.FakeTravelTimeProvider`, `sample_data.*.SampleTravelTimeProvider`) and
production implementation (`dispatch_api.production_travel.GoogleRoutesTravelTimeProvider`). Full
field-by-field inventory is unchanged from this spec's original draft and is not repeated here.

## 2. Approved endpoint list

Exactly four endpoints — the original three plus one minimal operational health check (D7):

| Method | Path | Calls | Persists on success | Status |
|---|---|---|---|---|
| `POST` | `/v1/schedules/generate` | `generate_schedule` | request (dedup) + proposal + audit + idempotency | `201` |
| `POST` | `/v1/schedules/simulate` | `simulate_schedule` | same, `kind="simulated"` | `201` |
| `POST` | `/v1/schedules/compare` | `compare_proposals` | audit only | `200` |
| `GET` | `/healthz` | nothing | nothing | `200` |

`GET /healthz` returns `{"status": "ok"}` and nothing else — no scheduling work, no
`TravelTimeProvider`/Google call, no database read, no configuration/version dump, no business
logic. It exists purely for process/container liveness (local Docker checks, future deployment
probes). No readiness/deep-dependency probing is added — not demonstrated as needed this stage.

**No `GET /v1/schedules/proposals/{proposal_id}` this stage** (unchanged from the original
proposal, D7 confirms this half). **Controller boundary rule**: every route handler calls exactly
one `dispatch_api.services.*` function (or, for `/healthz`, nothing) and never imports
`dispatch_api.optimizer`, and never calls `independent_validator.validate_schedule`/
`validate_schedule_or_raise` or `explanations.explain_result` — the deterministic core's own
orchestration entry points — enforced by a static architecture test (section 14). This
deliberately does not forbid importing plain typed data shapes (`ValidationResult`,
`SchedulingExplanation`, `ScheduledFactCode`, etc.) from those two modules to reconstruct or
serialize an already-approved `GenerateScheduleResult`/`SimulationResult` — `dispatch_api.
services.types` itself imports exactly those same types for its own field annotations, so the
persistence/DTO layer doing the same to round-trip that same public contract is not a boundary
violation; the violation this rule actually guards against is invoking the core's orchestration
functions from a controller, bypassing `dispatch_api.services`.

## 3. Exact request/response DTOs

Unchanged in shape from the original proposal (Pydantic v2 `BaseModel`s, `model_config =
{"extra": "forbid"}` on every request DTO, every enum field serialized via `.value`), with these
approved refinements:

- `POST /v1/schedules/compare` body is `{"baseline_proposal_id": <uuid>, "candidate_proposal_id":
  <uuid>}` (`CompareRequestDTO`) — **the server loads both canonical persisted proposals, never
  accepts a client-submitted `SchedulingResult`/`SchedulingExplanation` as trusted comparison
  input** (D1). If either ID does not resolve to a persisted proposal: `404 PROPOSAL_NOT_FOUND`.
- `ScheduleProposalResponseDTO` (the `/generate`/`/simulate` response body) includes
  `proposal_id: UUID` and `proposal_version: int` (see section 8 for exactly what
  `proposal_version` means this stage) alongside `kind`, `metadata`, `schedule`, `explanation`.
  **No `validation` field is persisted or returned as a separate payload** — every persisted
  proposal is, by construction, always `ValidationResult(valid=True, violations=())` (nothing else
  can ever reach the persistence step; `_run_pipeline`'s unconditional
  `validate_schedule_or_raise` gate guarantees this). Carrying a `validation` block that can only
  ever say "valid, no violations" would be a constant, zero-information field — dropped as an
  explicit simplification, not an oversight. A client that needs to see this fact can rely on the
  documented invariant: **every returned/persisted proposal is valid**.
- `GET /healthz` response DTO: `HealthResponseDTO(status: Literal["ok"])`.

## 4. Error contract

One stable envelope, unchanged:

```python
class ErrorDetailDTO(BaseModel):
    code: str
    message: str
    correlation_id: str
    details: dict[str, object] | None = None

class ErrorResponseDTO(BaseModel):
    error: ErrorDetailDTO
```

| Failure | HTTP status | `code` |
|---|---|---|
| Request body fails DTO parsing / structural domain construction error | `422` | `REQUEST_SCHEMA_INVALID` |
| `InvalidScheduleCommandError` (IV1-IV9) | `422` | `SCHEDULE_COMMAND_INVALID` |
| `baseline_proposal_id`/`candidate_proposal_id` not found | `404` | `PROPOSAL_NOT_FOUND` |
| `Idempotency-Key` reused with a materially different request | `409` | `IDEMPOTENCY_KEY_CONFLICT` |
| Request body exceeds 5MB | `413` | `REQUEST_TOO_LARGE` |
| `ScheduleGenerationFailedError` | `500` | `SCHEDULE_GENERATION_FAILED` |
| `ScheduleValidationFailedError` | `500` | `SCHEDULE_VALIDATION_FAILED` |
| `ExplanationGenerationFailedError` | `500` | `EXPLANATION_GENERATION_FAILED` |
| `InvalidProposalForComparisonError`, raised while comparing two *canonically reloaded* proposals | `500` | `COMPARISON_INVALID_PROPOSAL_STATE` |
| The post-success persistence transaction fails | `500` | `PERSISTENCE_FAILED` |
| Any other unhandled exception | `500` | `INTERNAL_ERROR` |

**`InvalidProposalForComparisonError` stays `500`, deliberately reviewed and confirmed, not
`409`/`422`.** Only a proposal that already passed independent validation is ever persisted (the
transactional write path in section 11 makes this structurally true), so encountering
`validation.valid is False` on a proposal reloaded from canonical storage cannot be a caller
mistake — it can only mean the persisted/reconstructed state is corrupted, which is an internal
integrity defect, not a 4xx-class client error. Downgrading it to 409/422 would incorrectly imply
the caller did something wrong.

Never leaked: stack traces, SQL statements, `httpx`/Google Routes internals, credentials, or a raw
`str(exc)`/`repr(exc)` of an untyped exception. `correlation_id` is always populated, including on
pre-service-layer failures (correlation-id resolution happens before DTO parsing).

## 5. API versioning

`/v1/...` path versioning. `v1` means **the HTTP request/response contract shape only** —
independent of, and never conflated with, `FINGERPRINT_SCHEMA_VERSION`, `COMPARISON_SCHEMA_VERSION`,
`OBJECTIVE_SET_IDENTIFIER`, or an Alembic migration revision id. All four/five currently differ or
coincide by accident, never by coupling; each changes for its own independent reason.

## 6. Correlation ID

**Canonical mechanism: the `Correlation-ID` request header** (approved name — not `X-Correlation-ID`
on the request side). If supplied and non-blank, its value is validated (non-blank; the service
layer's own `InvalidScheduleCommandError` still rejects a blank/whitespace value passed through —
not duplicated at the HTTP layer) and passed into `ScheduleCommand.correlation_id` for
`/generate`/`/simulate`. If absent, `None` is passed through and the service layer's own UUID4
default applies — the HTTP layer never mints its own competing ID for these two endpoints.

`/compare` has no `correlation_id` parameter on `compare_proposals` by design and this stage does
not add one; the HTTP layer still resolves one **request-level** correlation id for every request
(the `Correlation-ID` header value, or a middleware-generated UUID4 if absent) purely for its own
audit-event row and response header — this value is never passed into `compare_proposals()` itself.

Every response (success or error) returns the resolved value under the **same** header name,
`Correlation-ID`, in both the response header and the body (`metadata.correlation_id` on success,
`error.correlation_id` on failure) — one header name in both directions, not a second
`X-Correlation-ID` name introduced only for responses, since that would be a second competing
mechanism for the same concept. No request body field carries it.

`Idempotency-Key` is a separate header for a separate concept (section 9) — never conflated.

## 7. Persistence

Four tables only, minimum canonical scope. No users/companies/drivers/vehicles/trips-CRUD,
`comparisons`, `approval`, or connector tables.

```sql
scheduling_requests (
  input_fingerprint           text PRIMARY KEY,
  operating_day                date NOT NULL,
  fingerprint_schema_version  text NOT NULL,
  canonical_request_json      json NOT NULL,   -- portable JSON type, not Postgres-only JSONB
  first_seen_at                 timestamp NOT NULL
)

proposals (
  proposal_id                  uuid PRIMARY KEY,
  proposal_version              integer NOT NULL DEFAULT 1,
  kind                           text NOT NULL,           -- 'generated' | 'simulated'
  input_fingerprint              text NOT NULL REFERENCES scheduling_requests(input_fingerprint),
  proposal_fingerprint           text NOT NULL,
  objective_set                   text NOT NULL,
  fingerprint_schema_version    text NOT NULL,
  api_version                     text NOT NULL,            -- 'v1', section 5
  correlation_id                  text NOT NULL,
  canonical_schedule_json       json NOT NULL,
  canonical_explanation_json    json NOT NULL,
  created_at                      timestamp NOT NULL
)

idempotency_records (
  idempotency_key           text NOT NULL,
  endpoint                    text NOT NULL,          -- e.g. '/v1/schedules/generate'
  request_input_fingerprint text NOT NULL,             -- reuses compute_input_fingerprint -- no
                                                          -- second hash/canonicalization invented
  settled                     boolean NOT NULL DEFAULT false,
  response_status            integer,
  response_body_json         json,
  proposal_id                 uuid REFERENCES proposals(proposal_id),
  created_at                   timestamp NOT NULL,
  expires_at                    timestamp NOT NULL,       -- 24h MVP retention, section 9
  PRIMARY KEY (idempotency_key, endpoint)
)

audit_events (
  event_id             uuid PRIMARY KEY,
  event_type           text NOT NULL,
  occurred_at            timestamp NOT NULL,
  correlation_id         text NOT NULL,
  caller_type             text NOT NULL,      -- always 'http_api' this stage
  actor_id                 text,                 -- always NULL this stage -- no auth exists
  api_version              text NOT NULL,
  input_fingerprint       text,
  proposal_id              uuid,
  proposal_version        integer,
  proposal_fingerprint    text,
  outcome                   text NOT NULL,      -- 'success' | 'failure'
  error_code                text
)
```

**Portable types, no Postgres-only feature.** Columns use `json` (not `jsonb`) and standard
`text`/`uuid`/`timestamp`/`boolean`/`integer` types so the same schema and the same SQLAlchemy
models work unmodified against both SQLite (default fast tests) and PostgreSQL (production, opt-in
integration test) — matches D9's explicit "do not rely on PostgreSQL-only JSONB behavior" rule.

**`input_fingerprint` does not capture Google route-response/cache provenance** — this known,
already-documented limitation (`app-services-input-fingerprint-semantics`) is unchanged and not
newly claimed to be solved by persistence; no routing-snapshot table is added. *(Historical note:
the later, separately approved `proposal-history` stage — `docs/specs/proposal-history.md` —
added a `routing_snapshots` table in migration `0005`. This section is preserved as the `api`
stage's own boundary and is not edited to pretend otherwise.)*

No `comparisons` table (D2 confirmed): comparison stays computed on demand; only its
`audit_events` row is durable. No `validation` payload column (section 3): trivially reconstructable
as always-valid for anything ever persisted.

## 8. Proposal/input version semantics

- `input_fingerprint` **is** the input version — the `scheduling_requests` table is keyed by it
  directly. Identical input content deduplicates to one row (race-safe upsert, section 11); the raw
  request is never overwritten in place.
- `proposal_id` (server `UUID4`) is one persisted proposal's storage identity, independent of
  `proposal_fingerprint` (its content identity) — two different `proposal_id`s may legitimately
  share one `proposal_fingerprint` (two calls on identical input/state), and that is expected, not
  deduplicated.
- `proposal_version` is present on every proposal row and is **always `1`** this stage. No mutable
  "schedule" aggregate exists yet (D3): a new generate/simulate call always creates a brand-new
  proposal record, never overwrites or increments an existing one. The column exists now,
  constant-valued, specifically so a future revision/versioning system (the later
  `manual-overrides` stage) can start incrementing it without a schema migration introducing the
  concept from scratch.
- `kind` (`"generated"` | `"simulated"`) is a named discriminator column — never a boolean flag,
  preserving `GenerateScheduleResult`/`SimulationResult`'s existing type distinction.
- Proposals are immutable and permanent once written: no `UPDATE`/`DELETE` on `proposals` anywhere
  in this stage's code. Future approval-binding work must reference an exact `proposal_id` +
  `proposal_fingerprint` pair.

## 9. Idempotency design (including race handling)

Applies only to `/generate` and `/simulate`. `Idempotency-Key` is a **separate header**, optional.

**Race-safe design — the database constraint/transaction is the authority, never an in-memory
check**:

1. If `Idempotency-Key` is present, look up `idempotency_records` for `(key, endpoint)`.
   - **Found, `settled=true`**: if `request_input_fingerprint` matches this request's own
     `compute_input_fingerprint` result, replay the stored `response_status`/`response_body_json`
     verbatim — no service call, no new writes. If it does not match: `409
     IDEMPOTENCY_KEY_CONFLICT`.
   - **Found, `settled=false`**: another attempt (possibly still in flight, possibly previously
     failed) claimed this key but never completed successfully. Proceed to step 2 without a fresh
     `INSERT` (reuse the existing claim row).
   - **Not found**: attempt `INSERT` of a placeholder row (`settled=false`,
     `request_input_fingerprint`, `created_at`, `expires_at = created_at + 24h`), guarded by the
     `(idempotency_key, endpoint)` primary key. If the `INSERT` hits a unique-constraint violation
     (a concurrent request claimed it first between the lookup and the insert), re-run the lookup
     and follow the "found" branches above — this is the concurrency guard, enforced by the unique
     constraint itself, not application logic.
2. Call `generate_schedule`/`simulate_schedule` (pure, in-memory; no DB access inside
   `dispatch_api.services`).
3. On a typed `ApplicationServiceError`: write a best-effort audit failure row (section 10); leave
   the idempotency placeholder `settled=false` (a retry with the same key is allowed to re-attempt
   — matches D4's "same key + same fingerprint -> replay the original **successful** response,"
   which never requires replaying a failure).
4. On success, open **one** transaction: dedup-upsert `scheduling_requests`, insert `proposals`,
   insert `audit_events` (`outcome="success"`), and — if an idempotency key was claimed — a
   **conditional** `UPDATE idempotency_records SET settled=true, response_status=201,
   response_body_json=..., proposal_id=... WHERE idempotency_key=? AND endpoint=? AND
   settled=false`.
   - If that `UPDATE` affects exactly one row: this request "won" the settlement race; commit the
     whole transaction (its own new `proposals` row becomes the durable, client-visible one).
   - If that `UPDATE` affects zero rows: a concurrent request already settled this key first
     (`settled` flipped to `true` between this request's read and its write). This request's own
     transaction — including its own `proposals`/`audit_events` inserts — is **rolled back
     entirely**, and the now-settled row is re-read and its stored response replayed instead. This
     guarantees **exactly one proposal is ever durably visible** for one settled idempotency key,
     with the database's own row-level locking/atomicity as the sole authority — never a
     process-local/in-memory guard, which would not hold across multiple workers/processes.
5. If the transaction fails outright (persistence error, not a settlement race): `500
   PERSISTENCE_FAILED`; the placeholder stays `settled=false`, so a retry re-attempts the full
   operation from scratch (section 11 link).

**Retention: 24 hours, lazy expiry** (`WHERE expires_at > now()` filtered into every lookup; no
cron/background worker/cleanup daemon). **This is an explicit MVP operational choice, not a
permanent retention policy** — stated here so it is not mistaken for a considered long-term SLA;
revisiting it does not require an architecture change, only a different constant.

`Idempotency-Key` and `Correlation-ID` remain fully independent: the same retried logical operation
may carry a different `Correlation-ID` on each HTTP attempt while sharing one `Idempotency-Key`.

## 10. Audit-event design

One `audit_events` row per request **outcome**, fields exactly as listed in section 7's schema.
`caller_type` is always `"http_api"` (the only caller type that exists). `actor_id` is always
`NULL` — no authenticated identity is fabricated; the column exists, nullable, so a future
`access-control` stage can populate it without a migration adding the concept from scratch.
*(Historical note: the later `access-control` stage — `docs/specs/access-control.md` — populates
`actor_id` from the authenticated credential and adds `organization_id`; rows from before it keep
`NULL`. This section stands as the `api` stage's own decision.)*

## 11. Transaction/failure semantics

**Successful operational writes have strict audit atomicity. Failure-observation auditing is
best-effort.** These are two different rules, stated explicitly so they are never conflated:

**Success path** (`/generate`, `/simulate`): proposal persistence + audit row + idempotency
settlement (when a key was claimed) commit **atomically, in one transaction**, exactly as in
section 9 step 4. If any required write in that transaction fails, the **entire transaction is
rolled back**: no `proposals` row survives, no audit row survives, the response is `500
PERSISTENCE_FAILED` — never `201`. The client is never told "proposal created" when the canonical
proposal/audit state did not durably commit. The already-computed `GenerateScheduleResult`/
`SimulationResult` is discarded (pure, in-memory; nothing else to roll back).

**Failure path** (a typed `ApplicationServiceError` from IV1-IV9, the optimizer, independent
validation, or explanations): the primary operation has already definitively failed with its own
safe, typed error (section 4). The system attempts, **separately and best-effort**, to record one
`audit_events` failure row. If *that* write itself fails:

- the client still receives the original, safe, already-determined application error (its status
  code and `code` are never changed by an audit-write failure);
- no raw SQL/driver detail is ever exposed in the response;
- the audit-persistence failure itself is logged server-side (structured log, correlation-id
  keyed), never surfaced to the caller;
- a valid client `422` is never turned into a misleading `500` merely because best-effort failure
  auditing itself failed.

`/compare`'s success path is the lighter, single-statement version of the same strict rule: the
only durable write on success is its `audit_events` row; if that write fails, the response is `500
PERSISTENCE_FAILED`, never a `200` with unaudited comparison data.

## 12. Travel-provider composition

Unchanged from the original proposal: one `GoogleRoutesTravelTimeProvider` instance constructed
once at application startup (composition root), injected into every request handler via FastAPI's
`Depends`, never constructed per-request. Tests inject `FakeTravelTimeProvider`/`sample_data.*`
providers through FastAPI's dependency-override mechanism; the default suite makes no real network
call, matching the existing `live_provider` opt-in-only precedent.

## 13. Canonical serialization (refactored scope)

**Not** a public export of `fingerprint.py`'s canonicalizer from `dispatch_api.services.__init__`
(the original proposal's D10 draft). Instead: the smallest necessary refactor — extract the
existing `_canonicalize`/`_sha256_hex` logic verbatim into a new internal module,
`dispatch_api.services.canonical`, exposing:

```python
def canonicalize(value: object) -> object: ...       # unchanged recursive logic, moved verbatim
def canonical_json(value: object) -> str: ...          # json.dumps(canonicalize(value), sort_keys=True, separators=(",", ":"))
```

`fingerprint.py` is refactored to import and use `canonical.canonicalize`/`canonical_json` instead
of defining its own `_canonicalize`/preimage-serialization logic — **one canonical serialization
definition**, not two. `persistence/repository.py` imports the same module for
`canonical_request_json`/`canonical_schedule_json`/`canonical_explanation_json`. **Not** exported
from `dispatch_api.services.__init__` — no genuine external caller needs it yet; importing
`dispatch_api.services.canonical` directly (an internal module, not part of the package's public
`__all__`) is sufficient for `dispatch_api.api.persistence`, which already lives inside this
project and does not need the public-API ceremony.

**Regression requirement**: this refactor must not change any existing fingerprint value. A new
test asserts `compute_input_fingerprint`/`compute_proposal_fingerprint` produce byte-identical
output, on fixed sample inputs, before and after the refactor (section 14).

## 14. Migration strategy

Alembic. No `create_all()` as a production strategy anywhere. One explicit initial migration
creates all four section 7 tables. Default fast tests may create an isolated SQLite schema directly
(portable-type schema, dialect-agnostic) for speed; **migration compatibility itself is verified by
a required, opt-in PostgreSQL integration path** (section 15), not skipped entirely — the two are
complementary, not substitutes for each other.

## 15. Testing strategy

`apps/api/tests/api/` (SQLite-backed, default tier) plus one opt-in, `live_db`-marked integration
module (mirrors the existing `live_provider` marker precedent exactly: skips cleanly with no
configured Postgres URL, never blocks default CI).

- `test_generate_endpoint.py` / `test_simulate_endpoint.py`: happy path, `201`, correct `kind`,
  `proposal_id`/`proposal_version=1` present, persisted row matches.
- `test_compare_endpoint.py`: happy path by proposal id; `404 PROPOSAL_NOT_FOUND` for an unknown
  id; `NOT_COMPARABLE` end-to-end for two proposals from different input content (never a
  `candidate_preferred`/`baseline_preferred` value in that case).
- `test_healthz.py`: `200`, exact `{"status": "ok"}` body, no DB/provider call made (asserted via a
  spy that fails the test if either is touched).
- `test_request_validation.py`: unknown field, malformed datetime/enum, malformed timezone id — all
  `422 REQUEST_SCHEMA_INVALID`. Payload over 5MB — `413 REQUEST_TOO_LARGE`, and asserted to be
  rejected **before** the service layer or DB is touched (a spy on `generate_schedule` and on the
  DB session asserts zero calls).
- `test_error_mapping.py`: one case per section 4 row; asserts no stack trace/SQL/vendor detail in
  any body; `InvalidProposalForComparisonError` mapped to `500` specifically (not `409`/`422`).
- `test_correlation_id.py`: `Correlation-ID` header propagates into `ScheduleCommand` and into
  both the response header and body under the same name; absent header lets the service default
  apply; `/compare`'s resolved value appears only in its audit event and response header, never
  passed to `compare_proposals`.
- `test_idempotency.py`: same key + same input -> replay, zero additional `generate_schedule`
  calls (call-count spy); same key + different input -> `409`; a simulated persistence failure
  leaves the record unsettled and a retry re-runs the operation; **a concurrency test** issuing two
  same-key requests via two threads/connections against the shared test DB asserts exactly one
  `proposals` row exists afterward and both callers receive the identical response body — the
  literal race-safety requirement, tested, not just designed.
- `test_persistence_transaction.py`: a forced persistence-layer failure yields `500
  PERSISTENCE_FAILED` and leaves **no** `proposals` row (queried directly).
- `test_audit_events.py`: one row per outcome; `actor_id` always `NULL`; a forced audit-write
  failure on a definitive `422` still returns the original `422` unchanged (the failure-path
  best-effort rule, section 11).
- `test_canonical_fingerprint_regression.py`: `compute_input_fingerprint`/
  `compute_proposal_fingerprint` produce the exact same output on fixed sample inputs as recorded
  before the `canonical.py` refactor (section 13).
- `test_controller_boundary_tripwire.py`: static test — no file under `dispatch_api/api/` imports
  `dispatch_api.optimizer`, or calls `independent_validator.validate_schedule`/
  `validate_schedule_or_raise`/`explanations.explain_result` (plain type imports from those two
  modules remain allowed; see the section 2 note).
- `test_openapi_schema.py`: `operation_id`s are exactly `generateScheduleV1`, `simulateScheduleV1`,
  `compareSchedulesV1`, `healthCheck`; every documented non-2xx response has a registered schema.
- `apps/api/tests/api/live_db/test_postgres_integration.py` (`live_db` marker, opt-in, skips
  cleanly with no `DISPATCH_TEST_POSTGRES_URL`): (1) `alembic upgrade head` applies cleanly to an
  empty Postgres database; (2) a full `/generate` persistence transaction succeeds; (3) a full
  `/simulate` persistence transaction succeeds; (4) idempotency uniqueness/conflict/replay behavior
  (including the concurrent-race case) holds against real Postgres; (5) audit + proposal
  transaction atomicity holds (a forced mid-transaction failure leaves zero rows).

Fake providers only, everywhere in this suite (no real network call, including in the `live_db`
tier — that marker is about the database, not the travel provider).

## 16. File-by-file implementation plan

```
apps/api/src/dispatch_api/services/canonical.py       # NEW -- canonicalize()/canonical_json()
apps/api/src/dispatch_api/services/fingerprint.py       # EDIT -- use canonical.py, no own _canonicalize

apps/api/src/dispatch_api/api/
  __init__.py
  app.py                    # FastAPI app factory, exception handlers, router registration
  dependencies.py            # DI: TravelTimeProvider singleton, DB session, resolved correlation id
  correlation.py             # Correlation-ID header resolution
  errors.py                  # ApplicationServiceError -> ErrorResponseDTO mapping
  dto/
    __init__.py
    common.py
    scheduling_request.py
    schedule_result.py
    comparison.py
    health.py
  routers/
    __init__.py
    schedules.py
    health.py
  persistence/
    __init__.py
    models.py                 # SQLAlchemy ORM models, portable types
    session.py
    repository.py              # idempotency claim/settle, atomic proposal+audit write, lookups

apps/api/migrations/
  env.py
  versions/0001_initial_schema.py

apps/api/tests/api/
  test_generate_endpoint.py
  test_simulate_endpoint.py
  test_compare_endpoint.py
  test_healthz.py
  test_request_validation.py
  test_error_mapping.py
  test_correlation_id.py
  test_idempotency.py
  test_persistence_transaction.py
  test_audit_events.py
  test_controller_boundary_tripwire.py
  test_openapi_schema.py
  live_db/test_postgres_integration.py

apps/api/tests/test_canonical_fingerprint_regression.py
```

## 17. Allowed paths

- New: every path in section 16.
- Edit: `apps/api/pyproject.toml` (new dependencies), `apps/api/src/dispatch_api/services/fingerprint.py` (refactor to use `canonical.py`, no behavior change).
- This file: `docs/specs/scheduling-api.md`.
- No changes to `dispatch_api/models.py`, `validation.py`, `constraints.py`, `optimizer.py`,
  `independent_validator.py`, `explanations.py`, `travel.py`, `production_travel/`,
  `services/types.py`, `services/errors.py`, `services/scheduling.py`, `services/comparison.py`,
  `services/comparison_types.py`, `services/__init__.py` (no new export), `sample_data/`, or any
  existing test file.

## 18. Verification commands

```bash
cd apps/api && uv run ruff format --check .
cd apps/api && uv run ruff check .
cd apps/api && uv run mypy
cd apps/api && uv run pytest
cd apps/api && uv run alembic upgrade head && uv run alembic downgrade -1 && uv run alembic upgrade head
```

## Approved decisions (record)

- **D1**: `/compare` takes persisted `proposal_id`s only; server reconstructs trusted comparison
  inputs from canonical storage; `404 PROPOSAL_NOT_FOUND` if either is missing.
- **D2**: no `comparisons` table; comparison stays computed-on-demand, audited as an operation.
- **D3**: no mutable "schedule" aggregate; every generate/simulate call creates a new immutable
  proposal; `proposal_version` exists (constant `1` this stage) for future use.
- **D4**: `Idempotency-Key` optional; same key + same input fingerprint replays the original
  successful response; same key + different input -> `409`; correlation id and idempotency key
  stay fully separate concepts.
- **D5**: 24h idempotency retention, lazy expiry, explicitly an MVP operational choice — no
  cron/worker/daemon.
- **D6**: 5MB request-body cap, enforced before scheduling/DB work begins, `413
  REQUEST_TOO_LARGE`; kept as a named constant, no settings system built for it.
- **D7**: no GET-by-id endpoint; add `GET /healthz` (liveness only, no dependency probing).
  *(Historical note: `GET /v1/schedules/{proposal_id}` and `GET /v1/schedules` were added later by
  the separately approved `proposal-history` stage; D7 stands as the `api` stage's own decision.)*
- **D8**: FastAPI + Pydantic v2 + uvicorn, HTTP transport/controller layer only; HTTP DTOs stay
  separate from domain models, service dataclasses, and persistence ORM models.
- **D9**: PostgreSQL (production) + SQLAlchemy 2.x + Alembic; no SQLModel; SQLite for default fast
  tests (portable types only); required opt-in `live_db`-marked PostgreSQL integration test,
  skips cleanly with no configured URL, never blocks default CI.
- **D10**: new internal `dispatch_api.services.canonical` module (`canonicalize`/`canonical_json`),
  not a public export from `dispatch_api.services.__init__`; `fingerprint.py` and persistence both
  use it; regression test proves existing fingerprints are unchanged by the refactor.
- **API versioning**: `/v1/...` path versioning; `v1` means HTTP contract shape only, independent of
  fingerprint/comparison schema versions, the objective-set identifier, and migration revisions.
- **Status codes**: `201` for `/generate`/`/simulate` (a new immutable resource is created; no
  `Location` header since no GET-by-id exists yet); `200` for `/compare` (no resource created);
  `200` for `/healthz`.
- **Correlation ID**: `Correlation-ID` request header (not `X-`-prefixed); same header name echoed
  on every response; no competing body field.
- **`InvalidProposalForComparisonError` stays `500`** (section 4) — reviewed and confirmed, since
  it can only mean corrupted persisted state, never a caller mistake, once `/compare` only ever
  operates on canonically reloaded proposals.

## Out of scope

- Frontend, CSV import, full authentication/authorization/roles, external agent access, MCP tools,
  vendor connectors, approval execution, export, billing, live GPS, dynamic re-optimization, ride
  pooling, driver-vehicle pairing optimization, or any new optimizer objective.
- Any change to HC1-HC13, SO1/SO2, IV1-IV9, the optimizer, the independent validator, the
  explanations layer, or any existing `dispatch_api.services`/`dispatch_api.models` contract.
- A `GET` read-back endpoint for a persisted proposal; a `comparisons` table; a mutable
  "schedule"/version-increment resource; a cron/background worker for idempotency cleanup; a
  settings system for the payload-size constant; readiness/deep-dependency health probing.

## Human-stop conditions

Stop before implementation if the plan requires changing HC1-HC13, SO1/SO2, IV1-IV9, any existing
`dispatch_api.services`/`dispatch_api.models` public contract; adding a dependency not listed in
section D8/D9; introducing authenticated-user identity; or expanding scope beyond the four
endpoints and the section 7 schema.
