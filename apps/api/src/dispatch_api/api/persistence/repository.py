"""Persistence primitives (docs/specs/scheduling-api.md sections 7-11).

Owns exactly the DB reads/writes the API stage needs: scheduling-request dedup, proposal
insert, idempotency claim/settle (the database constraint/transaction is the sole concurrency
authority -- never an in-memory check), and audit-event writes. No business/scheduling logic
lives here.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from dispatch_api.models import SchedulingRequest
from dispatch_api.services.canonical import canonicalize

from .models import AuditEventRow, IdempotencyRecordRow, ProposalRow, SchedulingRequestRow

IDEMPOTENCY_RETENTION = timedelta(hours=24)
"""24h, lazy expiry -- an explicit MVP operational choice, not a permanent retention policy
(docs/specs/scheduling-api.md section 9)."""


def now_utc() -> datetime:
    return datetime.now(UTC)


def _as_aware_utc(value: datetime) -> datetime:
    """SQLite's dialect does not round-trip tzinfo through DateTime(timezone=True) (a known,
    portable-types-relevant limitation) -- every value written here is already UTC, so a value
    read back naive is normalized back to aware-UTC before any comparison. PostgreSQL round-
    trips tzinfo correctly already; this is a no-op there."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


# --- scheduling_requests ------------------------------------------------------------------


def upsert_scheduling_request(
    session: Session,
    *,
    input_fingerprint: str,
    request: SchedulingRequest,
    fingerprint_schema_version: str,
) -> None:
    """Dedup-insert keyed by input_fingerprint (docs/specs/scheduling-api.md section 8). Race-
    safe: a concurrent insert of the same fingerprint is caught via a SAVEPOINT and ignored --
    the row already existing is the success case, not an error."""
    existing = session.get(SchedulingRequestRow, input_fingerprint)
    if existing is not None:
        return
    row = SchedulingRequestRow(
        input_fingerprint=input_fingerprint,
        operating_day=request.operating_day,
        fingerprint_schema_version=fingerprint_schema_version,
        canonical_request_json=canonicalize(request),
        first_seen_at=now_utc(),
    )
    try:
        with session.begin_nested():
            session.add(row)
            session.flush()
    except IntegrityError:
        # Another concurrent request already inserted this exact input_fingerprint first --
        # the row now exists, which is exactly the outcome this call wanted.
        pass


# --- proposals -----------------------------------------------------------------------------


def insert_proposal(
    session: Session,
    *,
    proposal_id: uuid.UUID,
    kind: str,
    input_fingerprint: str,
    proposal_fingerprint: str,
    objective_set: str,
    fingerprint_schema_version: str,
    api_version: str,
    correlation_id: str,
    canonical_schedule_json: object,
    canonical_explanation_json: object,
) -> ProposalRow:
    row = ProposalRow(
        proposal_id=proposal_id,
        proposal_version=1,
        kind=kind,
        input_fingerprint=input_fingerprint,
        proposal_fingerprint=proposal_fingerprint,
        objective_set=objective_set,
        fingerprint_schema_version=fingerprint_schema_version,
        api_version=api_version,
        correlation_id=correlation_id,
        canonical_schedule_json=canonical_schedule_json,
        canonical_explanation_json=canonical_explanation_json,
        created_at=now_utc(),
    )
    session.add(row)
    session.flush()
    return row


def get_proposal(session: Session, proposal_id: uuid.UUID) -> ProposalRow | None:
    return session.get(ProposalRow, proposal_id)


# --- audit_events --------------------------------------------------------------------------


def insert_audit_event(
    session: Session,
    *,
    event_type: str,
    correlation_id: str,
    api_version: str,
    outcome: str,
    input_fingerprint: str | None = None,
    proposal_id: uuid.UUID | None = None,
    proposal_version: int | None = None,
    proposal_fingerprint: str | None = None,
    error_code: str | None = None,
) -> AuditEventRow:
    row = AuditEventRow(
        event_id=uuid.uuid4(),
        event_type=event_type,
        occurred_at=now_utc(),
        correlation_id=correlation_id,
        caller_type="http_api",
        actor_id=None,
        api_version=api_version,
        input_fingerprint=input_fingerprint,
        proposal_id=proposal_id,
        proposal_version=proposal_version,
        proposal_fingerprint=proposal_fingerprint,
        outcome=outcome,
        error_code=error_code,
    )
    session.add(row)
    session.flush()
    return row


# --- idempotency (docs/specs/scheduling-api.md section 9 -- database-authoritative race safety) -


@dataclass(frozen=True)
class IdempotencyReplay:
    response_status: int
    response_body_json: object


class IdempotencyConflict(Exception):
    """Same (key, endpoint) already settled with a different request_input_fingerprint."""


def claim_idempotency_key(
    session: Session, *, idempotency_key: str, endpoint: str, request_input_fingerprint: str
) -> IdempotencyReplay | None:
    """Returns an IdempotencyReplay if a settled, matching prior response should be replayed
    verbatim (no service call). Returns None if the caller should proceed to execute the
    operation (either no record exists, or a prior attempt claimed the key but never settled).
    Raises IdempotencyConflict if a settled record exists with a different request fingerprint.

    The unique (idempotency_key, endpoint) primary key -- not any in-memory check -- is what
    makes the "claim" step race-safe across concurrent requests/processes.
    """
    now = now_utc()
    existing = session.get(IdempotencyRecordRow, (idempotency_key, endpoint))
    if existing is not None and _as_aware_utc(existing.expires_at) > now:
        if existing.settled:
            if existing.request_input_fingerprint != request_input_fingerprint:
                raise IdempotencyConflict()
            assert existing.response_status is not None
            return IdempotencyReplay(
                response_status=existing.response_status,
                response_body_json=existing.response_body_json,
            )
        # Found but not settled: another attempt (possibly still in flight, possibly
        # previously failed) claimed this key. Proceed without a fresh INSERT.
        return None

    row = IdempotencyRecordRow(
        idempotency_key=idempotency_key,
        endpoint=endpoint,
        request_input_fingerprint=request_input_fingerprint,
        settled=False,
        created_at=now,
        expires_at=now + IDEMPOTENCY_RETENTION,
    )
    try:
        with session.begin_nested():
            session.add(row)
            session.flush()
    except IntegrityError:
        # A concurrent request claimed this key first between our lookup and our insert --
        # re-run the lookup and follow the same branches above.
        session.expire_all()
        return claim_idempotency_key(
            session,
            idempotency_key=idempotency_key,
            endpoint=endpoint,
            request_input_fingerprint=request_input_fingerprint,
        )
    return None


def settle_idempotency_key(
    session: Session,
    *,
    idempotency_key: str,
    endpoint: str,
    response_status: int,
    response_body_json: object,
    proposal_id: uuid.UUID | None,
) -> bool:
    """Conditional UPDATE ... WHERE settled = false is the settlement-race authority: exactly
    one concurrent caller's UPDATE affects a row (returns True, "won" the race); every other
    concurrent caller's UPDATE affects zero rows (returns False, "lost") and must roll back its
    own transaction and replay the winner's now-settled response instead
    (docs/specs/scheduling-api.md section 9 step 4)."""
    result = session.execute(
        update(IdempotencyRecordRow)
        .where(
            IdempotencyRecordRow.idempotency_key == idempotency_key,
            IdempotencyRecordRow.endpoint == endpoint,
            ~IdempotencyRecordRow.settled,
        )
        .values(
            settled=True,
            response_status=response_status,
            response_body_json=response_body_json,
            proposal_id=proposal_id,
        )
    )
    rowcount: int = cast(CursorResult[Any], result).rowcount
    return rowcount == 1


def get_settled_idempotency_record(
    session: Session, *, idempotency_key: str, endpoint: str
) -> IdempotencyRecordRow | None:
    return session.execute(
        select(IdempotencyRecordRow).where(
            IdempotencyRecordRow.idempotency_key == idempotency_key,
            IdempotencyRecordRow.endpoint == endpoint,
        )
    ).scalar_one_or_none()
