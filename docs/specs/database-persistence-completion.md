# Database Stage — Persistence Correctness/Coverage Completion

## Status

**Proposed. Not approved for implementation until this document is approved.** Written after the
`database`-stage gap analysis found three concrete gaps in the already-shipped `api`-stage
persistence layer: a real correctness bug and two pieces of permanent regression coverage the
approved `docs/specs/scheduling-api.md` spec already promised but never got.

## Goal

Close the `database` stage's only independently actionable work — fixing and proving what the
`api` stage already committed to, not adding anything new. This is `database`-stage persistence
**correctness completion**, not a new API capability, per the approved D2 decision: the `api` stage
stays historically complete based on the verification available at its closeout; this spec finishes
the persistence work under the currently active `database` stage instead of reopening `api`.

Exactly three items, nothing else:

1. Fix the idempotency-expiry reclaim bug in `claim_idempotency_key`.
2. Add the permanent Alembic `upgrade → downgrade → upgrade` regression test the original spec's
   file plan already named but never got created (`apps/api/tests/api/test_migrations.py`).
3. Add a direct regression test proving the already-promised `scheduling_requests` dedup guarantee.

No table, column, retention duration, index (beyond what item 1 strictly requires), version-
increment concept, or new identity type is added. See "Non-goals."

## 1. Exact root cause of the idempotency-expiry bug

`claim_idempotency_key` (`apps/api/src/dispatch_api/api/persistence/repository.py`, current lines
~164-207):

```python
now = now_utc()
existing = session.get(IdempotencyRecordRow, (idempotency_key, endpoint))
if existing is not None and _as_aware_utc(existing.expires_at) > now:
    if existing.settled:
        ...  # replay or conflict
    return None  # unsettled, not expired -> proceed

row = IdempotencyRecordRow(idempotency_key=idempotency_key, endpoint=endpoint, ...)
try:
    with session.begin_nested():
        session.add(row)
        session.flush()
except IntegrityError:
    session.expire_all()
    return claim_idempotency_key(session, idempotency_key=..., endpoint=..., request_input_fingerprint=...)
```

When `existing is not None` **and expired** (`expires_at <= now`), the guard condition is `False`,
so execution falls through to the `INSERT` branch — attempting to `INSERT` a row whose primary key
`(idempotency_key, endpoint)` **already exists** (nothing ever deletes an expired row; "lazy
expiry" only ever meant "excluded from the replay check," never "removed"). The `INSERT` always
raises `IntegrityError`. The `except` branch recurses into the exact same state — the row is still
present, still expired — so the recursion repeats identically until Python's recursion limit is
hit, raising `RecursionError`. That propagates past every typed handler in `routers/schedules.py`
(the idempotency claim happens before the `try/except ApplicationServiceError` block) up to the
app's generic `@app.exception_handler(Exception)`, which returns `500 INTERNAL_ERROR` — roughly
1000 wasted DB round-trips per affected request, and a caller who should have gotten a normal
successful retry gets an opaque server error instead.

This violates `docs/specs/scheduling-api.md` section 9's own stated contract: *"After expiry, a
reused key is treated as brand new (new row, no replay)."* No test exercises this path today (no
time-mocking/`freezegun` usage anywhere in the suite), which is why it shipped uncaught.

## 2. Approved expired-row state machine

Replaces the fall-through-to-`INSERT` behavior with an explicit third branch. `claim_idempotency_key`
becomes:

```text
existing = SELECT (idempotency_key, endpoint)

if existing is None:
    try INSERT placeholder (settled=false, fresh fingerprint, fresh created_at/expires_at)
        -> success: return None (proceed, this call owns the claim)
        -> IntegrityError (another caller won the first-ever-claim race):
           re-read existing ONCE, non-recursively, fall through to the branches below

if existing.expires_at > now:                              # UNEXPIRED -- unchanged contract
    if existing.settled:
        if existing.request_input_fingerprint == request_input_fingerprint:
            -> REPLAY existing.response_status / response_body_json
        else:
            -> raise IdempotencyConflict (409)
    else:
        -> return None (unsettled, in flight; proceed without inserting -- existing behavior)

else:                                                        # EXPIRED -- new behavior
    try conditional UPDATE ... WHERE expires_at <= now       # atomic reclaim
        SET request_input_fingerprint = <new>, settled = false,
            response_status = NULL, response_body_json = NULL, proposal_id = NULL,
            created_at = now, expires_at = now + 24h
        -> rowcount == 1 (this call won the reclaim): return None (proceed, fresh claim)
        -> rowcount == 0 (another caller reclaimed it first):
           re-read existing ONCE, non-recursively, apply the UNEXPIRED branch's logic to
           whatever that caller's reclaim produced (it is now unexpired by construction --
           its expires_at was just set to now + 24h)
```

**No replay and no conflict are ever raised against a stale, pre-expiry `request_input_fingerprint`
or a stale `response_status`/`response_body_json`.** Both are wiped by the reclaim `UPDATE` before
any caller can observe them again.

## 3. Concurrency/race semantics

The database remains the sole authority, exactly matching the existing, already-verified pattern
used by `settle_idempotency_key` — this reuses that same mechanism shape, not a new one:

- **First-ever claim race** (two callers, no row exists yet): guarded by the existing PK-uniqueness
  `INSERT`/`SAVEPOINT`/`IntegrityError` pattern (unchanged). The loser re-reads once,
  non-recursively.
- **Reclaim race** (two callers, an expired row exists): guarded by a **conditional `UPDATE ...
  WHERE idempotency_key = ? AND endpoint = ? AND expires_at <= ?`**, exactly mirroring
  `settle_idempotency_key`'s existing `WHERE settled = false` conditional-update-plus-rowcount
  pattern. Only one concurrent `UPDATE` can affect the row (standard row-level-lock,
  re-evaluate-after-commit semantics — the same behavior already measured and verified for
  settlement, on both SQLite and real PostgreSQL). The loser's `UPDATE` affects zero rows and is
  detected via `rowcount == 0`.
- **No in-memory lock, no recursion, anywhere.** Every retry in the redesigned function is a single,
  bounded, non-recursive re-read of authoritative DB state (`session.expire_all()` +
  `session.get(...)`), never a second attempt at the same conditional write. A losing caller never
  performs a second write attempt of its own — it always defers to reading what the winner
  committed, then applies the ordinary unexpired-row logic (replay/conflict/proceed) to that.
- **If the reclaim race's loser's re-read finds the winner has, in the meantime, gone all the way to
  settled:** that is just the ordinary unexpired-settled branch — replay if the fingerprints match
  (they won't, in general, since the loser's own request is different from whatever the winner is
  processing, unless both calls were literally identical, in which case replay is exactly correct),
  conflict otherwise. No new logic is needed for this — it falls out of the existing unexpired-row
  branch.

## 4. Stale fields cleared/replaced on reclaim

The reclaim `UPDATE`'s `SET` clause, and why each field is touched:

| Field | New value | Why |
|---|---|---|
| `request_input_fingerprint` | the new request's fingerprint | The new operation's identity becomes authoritative — the old one must never gate a conflict/replay decision again. |
| `settled` | `false` | This is a fresh, unsettled claim — nothing has completed yet. |
| `response_status` | `NULL` | The prior response must never be replayable after reclaim. |
| `response_body_json` | `NULL` | Same — prior response body must not survive. |
| `proposal_id` | `NULL` | The prior operation's proposal reference must not leak into the new claim's record. |
| `created_at` | `now` | This is a new logical claim; its creation time is now, not the original row's. |
| `expires_at` | `now + 24h` | Fresh retention window for the new claim — the approved 24h duration, unchanged. |

`idempotency_key` and `endpoint` (the primary key) are never touched — the same physical row is
reused, matching "atomically reclaim/reset that existing row," not delete-then-insert.

## 5. Tests — settled-expired and unsettled-expired reuse (D3)

New test module (or an addition to the existing `apps/api/tests/api/test_idempotency.py` —
implementation-time choice, not an approval question): both cases below use `datetime` injection
(a small `now_fn`-style seam or direct row manipulation via the test's own DB session to set
`expires_at` into the past — an implementation detail, not a design decision requiring approval)
rather than waiting 24 real hours.

**Case 1 — settled + expired**: a claim is made, the operation succeeds, the record settles
(`settled=true`, real `response_status`/`response_body_json`/`proposal_id`); its `expires_at` is
then set into the past (directly, at the DB level, simulating elapsed time). Assert:
- a new request with the **same** key and a **different** `request_input_fingerprint` does **not**
  raise `IdempotencyConflict` (the stale fingerprint must not gate it).
- the new operation completes and settles normally; the resulting response is the **new**
  operation's own result, never the old settled response.
- a follow-up call with the same key and the **same new** fingerprint replays the **new** settled
  response (not the original pre-expiry one).
- a follow-up call with the same key and yet another different fingerprint, while the reclaimed
  record is still unexpired, returns `409 IDEMPOTENCY_KEY_CONFLICT`.

**Case 2 — unsettled + expired**: a claim is made (placeholder row inserted, `settled=false`) and
never settled (simulating an attempt that crashed mid-flight); its `expires_at` is set into the
past. Assert:
- a new request with the same key and any `request_input_fingerprint` proceeds (no replay, no
  conflict against the abandoned unsettled claim).
- the new operation completes and settles normally.
- the same same-fingerprint-replays / different-fingerprint-conflicts-while-unexpired assertions as
  Case 1, applied to the reclaimed record.

**Race test**: extend the existing deterministic two-session interleaving pattern (already used by
`test_concurrent_settlement_race_yields_exactly_one_durable_proposal`) with an expired-row variant:
two sessions both attempt to reclaim the same expired key; assert exactly one `UPDATE` wins
(`rowcount == 1` for the winner, `0` for the loser), the loser's re-read correctly observes the
winner's fresh claim, and — carried through to completion — exactly one proposal is ever durably
visible, exactly like the existing non-expired race test proves.

## 6. Migration regression test design

New file: `apps/api/tests/api/test_migrations.py`. Mirrors `conftest.py`'s existing
`migrated_session_factory` fixture setup (throwaway per-test SQLite file, real `alembic.Config`
pointed at `apps/api/migrations`), but drives Alembic's `command` module directly rather than going
through the fixture:

- `command.upgrade(config, "head")` on an empty throwaway SQLite DB succeeds.
- `command.downgrade(config, "-1")` succeeds and removes all four tables (`scheduling_requests`,
  `proposals`, `idempotency_records`, `audit_events`) — asserted directly against
  `sqlite_master`/`information_schema`-equivalent, not just "no exception raised."
  `alembic_version` itself is expected to remain (Alembic's own bookkeeping table).
- `command.upgrade(config, "head")` again succeeds and recreates all four tables.

This is a **default-tier, SQLite-only** test — no PostgreSQL requirement, keeping it in the fast
default suite. The existing opt-in `apps/api/tests/api/live_db/test_postgres_integration.py`
already covers the same up/down/up cycle against real PostgreSQL
(`test_migration_applies_cleanly_to_a_clean_postgres_database`) and is **unchanged** by this spec —
this item adds the SQLite-tier permanent coverage that was missing, it does not touch or duplicate
the PostgreSQL-tier coverage that already exists.

## 7. Scheduling-request dedup test design

New test(s) in `apps/api/tests/api/test_persistence_transaction.py` or a new
`test_scheduling_request_dedup.py` (implementation-time choice):

- **HTTP-level**: two `POST /v1/schedules/generate` calls with byte-identical request bodies (no
  `Idempotency-Key` — dedup here is about `scheduling_requests`, not idempotency) produce **two**
  distinct `proposals` rows (confirmed via `proposal_id` inequality, already proven by the existing
  `test_no_idempotency_key_always_creates_a_new_proposal`) **and exactly one** `scheduling_requests`
  row (the new assertion) — both `proposals` rows reference that same `input_fingerprint`.
- **Repository-level race test**: reuses the same deterministic two-session interleaving pattern
  already established for idempotency settlement — two sessions both call
  `upsert_scheduling_request` with identical `SchedulingRequest` content; assert exactly one
  `scheduling_requests` row exists afterward, and neither session's call raises an unhandled
  exception (the existing `SAVEPOINT`/`IntegrityError`-catch design already handles this; the test
  proves it, it does not change it).

No new dedup mechanism — the existing `SAVEPOINT` + primary-key-uniqueness design in
`upsert_scheduling_request` is confirmed correct by this analysis and is reused exactly as-is.

## 8. Allowed paths

- Edit: `apps/api/src/dispatch_api/api/persistence/repository.py` (`claim_idempotency_key` only —
  no other function in this file changes).
- New: `apps/api/tests/api/test_migrations.py`.
- New: `apps/api/tests/api/test_idempotency_expiry.py` (or an addition to the existing
  `test_idempotency.py` — implementation-time choice).
- New or edited: a scheduling-request dedup test (new file or an addition to
  `test_persistence_transaction.py` — implementation-time choice).
- This file: `docs/specs/database-persistence-completion.md`.
- No changes to `apps/api/src/dispatch_api/api/persistence/models.py`,
  `apps/api/src/dispatch_api/api/persistence/session.py`, any router, any DTO, any migration file
  under `apps/api/migrations/versions/`, `dispatch_api.services.*`, or any other existing test file.

## 9. Verification commands

```bash
cd apps/api && uv run ruff format --check .
cd apps/api && uv run ruff check .
cd apps/api && uv run mypy
cd apps/api && uv run pytest
cd apps/api && uv run alembic upgrade head && uv run alembic downgrade -1 && uv run alembic upgrade head
```

The opt-in `live_db`-marked PostgreSQL suite is re-run manually against a temporary local
PostgreSQL instance (mirroring the verification already performed at `api`-stage closeout), the
same way, but is not required to pass in default CI — unchanged from the current policy.

## 10. Non-goals

Explicitly not touched by this spec, per the approved instructions:

- No new table, column (beyond none — item 1 adds zero columns), index (beyond none required — the
  reclaim `UPDATE`'s `WHERE` clause uses the existing primary key, no new index needed), or
  retention-duration change. `IDEMPOTENCY_RETENTION = timedelta(hours=24)` is unchanged.
- No cleanup job, background worker, or cron for expired rows — reclaim-on-next-use remains the only
  mechanism, exactly as already approved.
- No mutable-schedule/version-increment logic; `proposal_version` stays a constant `1`.
- No approval ID, execution ID, actor/auth identity, or connector/source identity.
- No comparison persistence, routing-snapshot persistence, or user/company/fleet CRUD.
- No change to `scheduling_requests`/`proposals`/`audit_events` schemas, retention, or semantics —
  only `idempotency_records`' claim logic changes, and only for the expired-row case.
- No change to the existing opt-in PostgreSQL `live_db` suite's scope or requirements.

## 11. Remaining approval questions

- **D4 — Test-file placement.** Whether the two new idempotency-expiry test cases live in a new
  `test_idempotency_expiry.py` or as additions to the existing `test_idempotency.py`, and whether
  the scheduling-request dedup test lives in a new file or inside
  `test_persistence_transaction.py`. Purely organizational; recommend new files for both (keeps each
  test file's existing scope/docstring accurate) but this is a low-stakes implementation-time
  choice, not a product/architecture decision — flagged only because you asked for every remaining
  decision to be named explicitly.
- **D5 — Time injection for expiry tests.** The spec assumes a test can set `expires_at` into the
  past directly at the DB-row level (via the test's own session, bypassing the repository functions)
  rather than adding a `now_fn`-style injectable clock parameter to `claim_idempotency_key`/
  `now_utc()`. Recommend the direct-DB-row approach — it requires zero production-code changes
  beyond the bug fix itself, whereas threading a clock parameter through would touch
  `now_utc()`'s call sites more broadly for a testing-only need. Confirm, or prefer a proper
  injectable-clock seam instead (more invasive, more consistent with how other time-sensitive
  behavior in this codebase — e.g. `TravelEstimateCache`'s `now_fn` — has been made testable
  before).

No other decision in this spec is open — the reclaim algorithm (section 2), its concurrency
semantics (section 3), and the exact fields it resets (section 4) are fully specified per your
D1/D3 instructions and require no further judgment calls to implement.
