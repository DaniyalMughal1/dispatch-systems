# Access Control — Minimum Organization Isolation + Actor Identity

## Status

**Implemented (2026-09-07). Approved the same day as the bounded `access-control` stage** — the
smallest stage that gives
organization-scoped data isolation, authenticated API caller identity, actor attribution on
operational actions, and organization-scoped idempotency. Written after the proposal-history
stages made persisted proposals reopenable across sessions, which turned anonymous, global data
access into the primary product-safety gap.

Explicitly **not** approved: SSO, OAuth login flows, SCIM, enterprise RBAC, permission matrices,
admin dashboards, password accounts, invitations, billing, user-management UI, MFA, roles beyond
the single current actor capability, organization settings, customer-facing credential
management.

## Goal

A caller from Organization A must never be able to read, modify, approve, export, simulate from,
or otherwise act on Organization B's operational data. Every meaningful write must have an
attributable actor.

## 1. Inventory (read from HEAD, not assumed)

### Persisted entities that hold or reach operational data

| Table | Holds | Reached through | Ownership decision |
|---|---|---|---|
| `scheduling_requests` | canonical trips/vehicles/drivers/pairings (locations, passengers, shifts) | `proposals.input_fingerprint`; read by `/exports`, `/overrides`, `GET` detail (operating day), replay | **Direct column** `organization_id`; primary key becomes `(organization_id, input_fingerprint)`. Content-identity dedup stays, per organization. Two organizations importing identical bytes get two rows; nothing is shared across the boundary. |
| `proposals` | assignments, exceptions, explanations | every proposal route | **Direct column** `organization_id NOT NULL`; the authoritative parent for everything below. FK to `scheduling_requests` becomes composite. |
| `routing_snapshots` | consumed travel legs | `proposal_id` (UNIQUE) | **Through proposal** (no column): every read joins `proposals` and filters by the caller's organization. |
| `approvals` | approval fact | `proposal_id` (UNIQUE) | **Through proposal**; `actor_id` (existing, was always NULL) now populated. |
| `exports` | export record | `proposal_id`, `approval_id` | **Through proposal**; new `actor_id` column (nullable, populated for new rows). |
| `manual_overrides` | override command JSON (trip windows etc.) | `resulting_simulation_proposal_id` | **Through proposal**; `actor_id` (existing) now populated. |
| `audit_events` | who/what/outcome per request | `proposal_id` (nullable) | **Direct column** `organization_id NOT NULL` (failure rows have no proposal to inherit from); `actor_id` (existing) now populated. |
| `idempotency_records` | stored response bodies (full proposal DTOs) | `(idempotency_key, endpoint)` | **Direct column** `organization_id`; primary key becomes `(organization_id, idempotency_key, endpoint)`. |
| `organizations` (new) | identity only | — | root. |
| `api_credentials` (new) | token hash + actor label | `organization_id` | bound to exactly one organization. |

### Endpoints that must become organization-scoped

| Route | Reads | Writes | Scoping required |
|---|---|---|---|
| `POST /v1/schedules/generate`, `/simulate` | idempotency record | request, proposal, snapshot, audit, idempotency | caller org stamped on every write; idempotency claim/settle by org |
| `POST /v1/schedules/compare` | two proposals | audit | both proposals must belong to the caller org, else `404 PROPOSAL_NOT_FOUND` |
| `POST /v1/schedules/{id}/overrides/simulate` | baseline proposal + request, idempotency | proposal, snapshot, override, audit, idempotency | baseline by org; actor on override |
| `POST /v1/schedules/{id}/approve` | proposal, approval, idempotency | approval, audit, idempotency | proposal by org; actor on approval |
| `POST /v1/schedules/{id}/exports` | proposal, approval, request, export, idempotency | export, audit, idempotency | proposal by org; actor on export |
| `GET /v1/schedules/{id}` | proposal, request, approval, override, snapshot, exports, audit | — | every lookup by org |
| `GET /v1/schedules` | proposals + request + approval + snapshot | — | list filtered by org |
| `POST /v1/imports/csv` | — | — | authenticated (operational data in transit), nothing persisted |
| `GET /healthz` | — | — | stays anonymous (liveness only) |
| replay loader / CLI (`dispatch_api.api.replay`, `scripts/replay_proposal.py`) | proposal, request, snapshot | — | loader requires an explicit `organization_id`; the CLI takes `--organization-id` |

### Current caller context

`Correlation-ID` (per-request trace id) and `Idempotency-Key` are the only caller-supplied
identity-like inputs. No authentication, no organization, `actor_id` always NULL,
`caller_type` always `"http_api"`. Correlation id stays a separate concept (section 11).

## 2. Organization model

```sql
organizations (
  organization_id  uuid PRIMARY KEY,
  name             text NOT NULL UNIQUE,   -- stable operator label, e.g. 'legacy-development'
  created_at       timestamp NOT NULL
)
```

No settings, plans, addresses, branding, or configuration.

## 3. API credential model

```sql
api_credentials (
  credential_id    uuid PRIMARY KEY,
  organization_id  uuid NOT NULL REFERENCES organizations(organization_id),
  token_hash       text NOT NULL UNIQUE,   -- sha256 hex of the bearer secret; raw token never stored
  actor_id         text NOT NULL,          -- attributable actor label, e.g. 'pilot-operator-ui'
  created_at       timestamp NOT NULL,
  disabled_at      timestamp NULL          -- set = revoked; a disabled credential fails exactly like an unknown one
)
```

- **Token format**: `dsk_` + `secrets.token_urlsafe(32)` (256 bits of entropy from the standard
  library CSPRNG). **Hash**: SHA-256 hex of the full token (`hashlib`). A random 256-bit secret
  does not need a salted password KDF (no dictionary to attack); SHA-256 keeps the lookup an
  indexed equality on `token_hash`, followed by `hmac.compare_digest` on the stored hash. No new
  dependency.
- The raw token is produced only by `scripts/bootstrap_api_credential.py`, printed once to
  stdout, never logged, never persisted, never returned by any API. The CLI documents this.
- No password authentication of any kind.

## 4. Caller context

`dispatch_api/api/auth.py`:

```python
@dataclass(frozen=True)
class CallerContext:
    organization_id: uuid.UUID
    actor_id: str
    credential_id: uuid.UUID

def get_caller_context(...) -> CallerContext   # FastAPI dependency
```

Resolves `Authorization: Bearer <token>` via FastAPI's own `HTTPBearer(auto_error=False)`, hashes
the token, looks up `api_credentials.token_hash`, rejects a disabled row. **Every** failure —
missing header, wrong scheme, empty token, unknown token, disabled token — returns the identical
`401 UNAUTHENTICATED` envelope (`"authentication required"`) with `WWW-Authenticate: Bearer`, so
nothing reveals whether a token or organization exists. The token is never logged; failure
responses carry only the correlation id. No audit row is written for an unauthenticated request
(there is no organization to attribute it to). Every `/v1/*` route depends on it; `/healthz` does
not.

## 5–6. Ownership and new writes

- Organization comes from `CallerContext` only. No request DTO has an `organization_id` or
  `actor_id` field; no route takes one as a path/query parameter (tripwire, section 14).
- Every repository read that touches an owned table takes `organization_id` as a keyword
  argument and filters on it (directly, or by joining `proposals`). A row of another
  organization is indistinguishable from a nonexistent row: the same `None` → the same public
  `404 PROPOSAL_NOT_FOUND` / `BASELINE_PROPOSAL_NOT_FOUND`.
- Every write of an owned row takes the caller's `organization_id`/`actor_id`; columns are
  `NOT NULL`, so `NULL` cannot be produced by new code.

## 7. Legacy data migration (`0006_add_organizations_and_credentials`)

Upgrade, in one migration:

1. Create `organizations` and `api_credentials`.
2. Insert the designated legacy organization: `organization_id =
   11111111-1111-4111-8111-111111111111`, `name = 'legacy-development'` (a fixed, documented
   constant — `dispatch_api.api.persistence.legacy.LEGACY_ORGANIZATION_ID`). One tenant for all
   pre-access-control history; never several.
3. Add `organization_id` to `scheduling_requests`, `proposals`, `idempotency_records`,
   `audit_events`; backfill every existing row with the legacy id; make the columns `NOT NULL`.
4. Re-key `scheduling_requests` to `(organization_id, input_fingerprint)` and
   `idempotency_records` to `(organization_id, idempotency_key, endpoint)`; re-point
   `proposals`' request FK to the composite key. (Alembic batch mode: table recreation on
   SQLite, `ALTER` on PostgreSQL.)
5. Add `exports.actor_id` (nullable; legacy rows stay NULL — an unknown actor is never
   fabricated).

Relational consistency is preserved because every child row inherits ownership through its
proposal, and every proposal, request, idempotency and audit row receives the same single legacy
id. **No credential is created by the migration**: legacy history is readable only after an
operator explicitly bootstraps a credential for `legacy-development` (section 3). Downgrade
reverses every step (drops the columns/tables, restores the original keys); data survives.

## 8–9. Read and write isolation

Enforced in the repository (`persistence/repository.py`), never in routers: routers call
`get_proposal(session, organization_id=caller.organization_id, proposal_id=...)` and receive
`None` for a foreign row. Compare, override baseline, approve, export, GET detail, list,
snapshot lookup, export regeneration, audit linkage, and the replay loader all go through
organization-scoped lookups. Routers never touch `session.get`/`session.query`/`select`
(tripwire).

## 10. Idempotency

`idempotency_records` is keyed by `(organization_id, idempotency_key, endpoint)`. Claim,
settle, and re-read all take the caller's organization, so the same key used by two
organizations creates two independent records and two independent operations; a retry inside one
organization resolves only to that organization's record. The existing race-safety design
(database constraint as the sole authority) is unchanged, now per organization.

## 11–12. Actor attribution and audit events

- `audit_events` rows gain `organization_id` and a populated `actor_id` for every event written
  by an authenticated request (generation, simulation, override, approval, export, comparison,
  and their failures). `correlation_id` stays the per-request trace; actor identity is the
  credential's `actor_id`, never a correlation id.
- `approvals.actor_id`, `manual_overrides.actor_id`, `exports.actor_id` record the acting
  credential's actor label. `approve_proposal()` gains an additive keyword `actor_id` (was
  hard-coded `None` awaiting this stage). Proposal and approval fingerprint semantics are
  unchanged.

## 13. Routing snapshots

No column; ownership is proven through the proposal on every read
(`get_routing_snapshot_by_proposal_id(session, organization_id=..., proposal_id=...)` joins
`proposals`). The replay loader takes the organization explicitly. Routing fingerprint semantics
are unchanged.

## 14. Static tripwires (`tests/api/test_access_control_tripwires.py`)

1. Every route function under `dispatch_api/api/routers/` except `/healthz` declares a
   `CallerContext` dependency.
2. No router module calls `session.get`/`session.query`/`session.execute`/`select(` — all
   database access goes through the repository.
3. Every repository read (`get_*`, `list_*`, `claim_*`, `settle_*`) takes `organization_id`,
   except the two credential/organization lookups that *are* the authentication boundary.
4. No DTO declares `organization_id`/`actor_id`; no route parameter is named either.
5. Every router call to `insert_proposal`, `insert_audit_event`, `upsert_scheduling_request`,
   `claim_idempotency_key`, `settle_idempotency_key` passes `organization_id=caller.organization_id`
   literally — never a value derived from the request.

## 15–17. Test matrix

`tests/api/test_cross_tenant_isolation.py` (two organizations, two credentials): history, GET by
id, generate inherits org, override baseline, compare, approve, export, idempotency independence,
audit org/actor, routing snapshot, replay loader. `tests/api/test_authentication.py`: no header,
malformed scheme, empty token, unknown token, disabled token, valid A, valid B, identical 401
bodies, `/healthz` open, no hash/lookup detail in responses. `tests/api/test_secret_handling.py`:
the raw token appears in no database row, audit payload, API response, exception message, log
record, or export artifact. `tests/api/test_migrations.py`: legacy-data upgrade assigns every
pre-existing row to the legacy organization and keeps it readable through a bootstrapped
credential; downgrade keeps the data.

## 18. Frontend

No login screen. The Next.js server proxies `/api/*` to the backend through a route handler
(`src/app/api/[...path]/route.ts`) that adds `Authorization: Bearer` from a **server-only**
environment variable (`DISPATCH_API_BEARER_TOKEN`), replacing the previous header-less
`rewrites()`. The credential never reaches browser JavaScript, localStorage, or sessionStorage;
the browser keeps calling same-origin `/api/...` exactly as before. This makes the UI deployment
one authenticated caller (its credential's `actor_id`, e.g. `pilot-operator-ui`) — truthfully a
pilot/development mechanism, not per-user identity. A missing token is a server configuration
error surfaced as a typed envelope, never a silent anonymous call.

## 19. Security boundary

```text
browser  --same-origin /api/...-->  Next.js route handler (adds Bearer from server env; never from the request)
         --Authorization: Bearer-->  FastAPI get_caller_context (HTTPBearer -> sha256 -> api_credentials -> CallerContext)
         --CallerContext.organization_id / actor_id-->  router (never reads org/actor from body, path, or query)
         -->  application service (pure; receives actor_id for approval only)
         -->  repository (every read filtered by organization_id; every write stamped with it)
         -->  organization-owned row
```

There is no code path in which an organization identifier originates from an untrusted input:
DTOs cannot carry one (tripwire 4), routes cannot accept one (tripwire 4), repository reads
cannot omit one (tripwire 3), and router writes must pass the caller's (tripwire 5).

## 20. Migration safety

`test_migrations.py`: `upgrade head → downgrade base → upgrade head` (schema) plus a data test:
upgrade to `0005`, insert a complete legacy graph (request, proposal, snapshot, approval, export,
override, audit, idempotency), upgrade to `0006`, assert every row carries the legacy
organization and is readable through the API with a legacy credential, downgrade to `0005`,
assert the rows survive. PostgreSQL: the opt-in `live_db` suite runs the same migration chain.

## Out of scope / not built

Everything in the Status section's "not approved" list; per-user identity in the UI; audit of
reads; rate limits; credential rotation UI; organization deletion; changes to fingerprint,
approval, snapshot, or solver semantics.

## Implementation record (2026-09-07)

- Built exactly as specified. Files: `dispatch_api/api/auth.py` (CallerContext, token
  generation/hashing, the dependency), `persistence/legacy.py`, `persistence/models.py`
  (`OrganizationRow`, `ApiCredentialRow`, ownership columns), `persistence/repository.py`
  (organization-scoped reads/writes, credential/organization lookups), migration
  `0006_add_organizations_and_credentials`, every router, `api/replay.py`,
  `services/approval.py` (additive `actor_id`), `scripts/bootstrap_api_credential.py`,
  `scripts/replay_proposal.py` (`--organization-id`), `shadow_pilot/runner.py` (in-memory
  credential), `apps/web/src/app/api/[...path]/route.ts` (server-side proxy replacing
  `rewrites()`), `apps/web/.env.example`.
- **Verification**: backend default suite 1256 passed, 1 skipped, 124 deselected (up from 1209);
  opt-in `live_db` suite 29/29 against a temporary local PostgreSQL 17 (`initdb`/`pg_ctl`, torn
  down afterwards), including the `0005 -> 0006` upgrade, a `head -> 0003 -> head` cycle, and
  every persistence/idempotency/approval/export/override test under authentication; `ruff
  format --check`, `ruff check`, `mypy --strict` clean; frontend 83/83 Vitest, `tsc --noEmit`,
  ESLint clean; OpenAPI export regenerated (security scheme only; no type change).
- **Manual two-organization flow** (real HTTP servers, synthetic provider, SQLite database that
  already held two pre-access-control proposals): starting the server ran `0005 -> 0006` live
  and assigned both to `legacy-development`; three credentials were bootstrapped (`org-a`,
  `org-b`, `legacy-development`; tokens kept in scratch files, never printed). A generated
  (30/0), B generated (30/0); history: A sees only A, B only B, legacy only the two legacy
  proposals; A -> GET/approve/export/compare against B's proposal: 404 each; B -> GET A: 404;
  B approved its own proposal (201); the same `Idempotency-Key` in A and B produced two
  distinct proposals; audit rows carry `(org-a, org-a-operator)` / `(org-b, org-b-operator)`
  while legacy rows keep `NULL` actors; a full database dump contained none of the three raw
  tokens. In the browser (Next.js proxy authenticated as `org-a`): Previous proposals listed
  only A's two proposals; a direct link to B's proposal showed "Proposal not found"; A's own
  proposal reopened with its stored facts; the page's HTML, browser storage, and network log
  contained no `dsk_` token; all browser requests were same-origin `/api/...`.
- Remaining security gaps and the recommended next stage are recorded in
  `docs/PROJECT_DECISIONS.md`'s "Access control" section.
