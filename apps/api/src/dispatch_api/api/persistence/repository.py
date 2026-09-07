"""Persistence primitives (docs/specs/scheduling-api.md sections 7-11; docs/specs/
access-control.md sections 5-13).

Owns exactly the DB reads/writes the API needs: scheduling-request dedup, proposal insert,
idempotency claim/settle (the database constraint/transaction is the sole concurrency authority
-- never an in-memory check), audit-event writes, and the organization-scoped lookups. No
business/scheduling logic lives here.

Organization isolation is enforced HERE, not in routers: every read of an owned table takes the
caller's `organization_id` (keyword-only) and filters on it, directly or by joining `proposals`.
A row owned by another organization returns None exactly like a nonexistent row. Every write of
an owned row takes the caller's organization/actor. The only lookups without an organization
are the two that constitute the authentication boundary itself (credential by token hash,
organization by name). Static tripwires in tests/api/test_access_control_tripwires.py pin this.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from dispatch_api.models import SchedulingRequest
from dispatch_api.services.canonical import canonicalize
from dispatch_api.services.routing_snapshot import (
    RoutingSnapshot,
    compute_routing_snapshot_fingerprint,
    routing_legs_to_canonical_json,
)

from .models import (
    ApiCredentialRow,
    ApprovalRow,
    AuditEventRow,
    ExportRow,
    IdempotencyRecordRow,
    ManualOverrideRow,
    OrganizationRow,
    ProposalRow,
    RoutingSnapshotRow,
    SchedulingRequestRow,
)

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
    organization_id: uuid.UUID,
    input_fingerprint: str,
    request: SchedulingRequest,
    fingerprint_schema_version: str,
) -> None:
    """Dedup-insert keyed by (organization_id, input_fingerprint) (docs/specs/scheduling-api.md
    section 8; access-control section 1). Race-safe: a concurrent insert of the same key is
    caught via a SAVEPOINT and ignored -- the row already existing is the success case, not an
    error."""
    existing = session.get(SchedulingRequestRow, (organization_id, input_fingerprint))
    if existing is not None:
        return
    row = SchedulingRequestRow(
        organization_id=organization_id,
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
    organization_id: uuid.UUID,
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
        organization_id=organization_id,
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


def get_proposal(
    session: Session, *, organization_id: uuid.UUID, proposal_id: uuid.UUID
) -> ProposalRow | None:
    """None for a nonexistent proposal AND for another organization's proposal -- the two are
    deliberately indistinguishable to the caller (docs/specs/access-control.md section 8)."""
    return session.execute(
        select(ProposalRow).where(
            ProposalRow.proposal_id == proposal_id,
            ProposalRow.organization_id == organization_id,
        )
    ).scalar_one_or_none()


def get_scheduling_request(
    session: Session, *, organization_id: uuid.UUID, input_fingerprint: str
) -> SchedulingRequestRow | None:
    return session.get(SchedulingRequestRow, (organization_id, input_fingerprint))


def _owned_by(organization_id: uuid.UUID) -> Any:
    """Join clause proving a child row belongs to the caller's organization through its
    proposal (routing_snapshots, approvals, exports, manual_overrides, audit linkage)."""
    return ProposalRow.organization_id == organization_id


@dataclass(frozen=True)
class ProposalSummaryRecord:
    """One bounded-history row (docs/specs/proposal-history.md section 7.2): the proposal, its
    operating day (from scheduling_requests), its approval if any, and its snapshot if any --
    read together, never recomputed."""

    proposal: ProposalRow
    operating_day: date
    approval: ApprovalRow | None
    routing_snapshot: RoutingSnapshotRow | None


MAX_PROPOSAL_LIST_LIMIT = 200
"""Bound on GET /v1/schedules?limit= (docs/specs/proposal-history.md decision D10)."""


def list_proposals(
    session: Session, *, organization_id: uuid.UUID, operating_day: date | None, limit: int
) -> tuple[list[ProposalSummaryRecord], bool]:
    """Newest first, bounded. Returns (rows, truncated) where truncated is True iff more rows
    matched than `limit`. No cursor, no free-text search, no sort options -- by design."""
    if limit < 1 or limit > MAX_PROPOSAL_LIST_LIMIT:
        raise ValueError(f"limit must be between 1 and {MAX_PROPOSAL_LIST_LIMIT}")
    statement = (
        select(ProposalRow, SchedulingRequestRow.operating_day, ApprovalRow, RoutingSnapshotRow)
        .join(
            SchedulingRequestRow,
            (SchedulingRequestRow.input_fingerprint == ProposalRow.input_fingerprint)
            & (SchedulingRequestRow.organization_id == ProposalRow.organization_id),
        )
        .outerjoin(ApprovalRow, ApprovalRow.proposal_id == ProposalRow.proposal_id)
        .outerjoin(RoutingSnapshotRow, RoutingSnapshotRow.proposal_id == ProposalRow.proposal_id)
        .where(ProposalRow.organization_id == organization_id)
        .order_by(ProposalRow.created_at.desc(), ProposalRow.proposal_id.desc())
        .limit(limit + 1)
    )
    if operating_day is not None:
        statement = statement.where(SchedulingRequestRow.operating_day == operating_day)
    rows = session.execute(statement).all()
    truncated = len(rows) > limit
    records = [
        ProposalSummaryRecord(
            proposal=proposal, operating_day=day, approval=approval, routing_snapshot=snapshot
        )
        for proposal, day, approval, snapshot in rows[:limit]
    ]
    return records, truncated


# --- routing_snapshots (docs/specs/proposal-history.md section 5) ---------------------------


def insert_routing_snapshot(
    session: Session,
    *,
    routing_snapshot_id: uuid.UUID,
    proposal_id: uuid.UUID,
    snapshot: RoutingSnapshot,
    resolved_at: datetime,
) -> RoutingSnapshotRow:
    """One immutable snapshot per proposal; the UNIQUE(proposal_id) constraint is the authority.
    Must be called inside the same transaction as insert_proposal for that proposal_id -- a
    proposal is never durably visible without its snapshot (decision D6)."""
    row = RoutingSnapshotRow(
        routing_snapshot_id=routing_snapshot_id,
        proposal_id=proposal_id,
        routing_snapshot_fingerprint=compute_routing_snapshot_fingerprint(snapshot),
        routing_snapshot_schema_version=snapshot.routing_snapshot_schema_version,
        provider_name=snapshot.provider.provider_name,
        provider_version=snapshot.provider.provider_version,
        routing_mode=snapshot.provider.routing_mode,
        leg_count=snapshot.leg_count,
        unavailable_leg_count=snapshot.unavailable_leg_count,
        canonical_legs_json=routing_legs_to_canonical_json(snapshot),
        resolved_at=resolved_at,
    )
    session.add(row)
    session.flush()
    return row


def get_routing_snapshot_by_proposal_id(
    session: Session, *, organization_id: uuid.UUID, proposal_id: uuid.UUID
) -> RoutingSnapshotRow | None:
    """Ownership proven through the proposal (docs/specs/access-control.md section 13)."""
    return session.execute(
        select(RoutingSnapshotRow)
        .join(ProposalRow, ProposalRow.proposal_id == RoutingSnapshotRow.proposal_id)
        .where(RoutingSnapshotRow.proposal_id == proposal_id, _owned_by(organization_id))
    ).scalar_one_or_none()


# --- manual_overrides (docs/specs/manual-overrides.md section 10) --------------------------


def insert_manual_override(
    session: Session,
    *,
    override_id: uuid.UUID,
    baseline_proposal_id: uuid.UUID,
    baseline_proposal_fingerprint: str,
    resulting_simulation_proposal_id: uuid.UUID,
    correlation_id: str,
    actor_id: str,
    reason: str | None,
    override_command_json: object,
    outcome: str,
    error_code: str | None,
) -> ManualOverrideRow:
    row = ManualOverrideRow(
        override_id=override_id,
        baseline_proposal_id=baseline_proposal_id,
        baseline_proposal_fingerprint=baseline_proposal_fingerprint,
        resulting_simulation_proposal_id=resulting_simulation_proposal_id,
        submitted_at=now_utc(),
        correlation_id=correlation_id,
        actor_id=actor_id,
        reason=reason,
        override_command_json=override_command_json,
        outcome=outcome,
        error_code=error_code,
    )
    session.add(row)
    session.flush()
    return row


# --- approvals (docs/specs/approval-workflow.md section 12) --------------------------------


def insert_approval(
    session: Session,
    *,
    approval_id: uuid.UUID,
    proposal_id: uuid.UUID,
    proposal_version: int,
    proposal_fingerprint: str,
    input_fingerprint: str,
    approved_at: datetime,
    correlation_id: str,
    actor_id: str | None,
    note: str | None,
) -> ApprovalRow:
    row = ApprovalRow(
        approval_id=approval_id,
        proposal_id=proposal_id,
        proposal_version=proposal_version,
        proposal_fingerprint=proposal_fingerprint,
        input_fingerprint=input_fingerprint,
        approved_at=approved_at,
        correlation_id=correlation_id,
        actor_id=actor_id,
        note=note,
    )
    session.add(row)
    session.flush()
    return row


def get_approval_by_proposal_id(
    session: Session, *, organization_id: uuid.UUID, proposal_id: uuid.UUID
) -> ApprovalRow | None:
    return session.execute(
        select(ApprovalRow)
        .join(ProposalRow, ProposalRow.proposal_id == ApprovalRow.proposal_id)
        .where(ApprovalRow.proposal_id == proposal_id, _owned_by(organization_id))
    ).scalar_one_or_none()


def get_manual_override_by_result_proposal_id(
    session: Session, *, organization_id: uuid.UUID, proposal_id: uuid.UUID
) -> ManualOverrideRow | None:
    """The override that produced `proposal_id` as its resulting simulation, if any
    (proposal lineage for GET retrieval). Ownership proven through the resulting proposal."""
    return session.execute(
        select(ManualOverrideRow)
        .join(
            ProposalRow,
            ProposalRow.proposal_id == ManualOverrideRow.resulting_simulation_proposal_id,
        )
        .where(
            ManualOverrideRow.resulting_simulation_proposal_id == proposal_id,
            _owned_by(organization_id),
        )
    ).scalar_one_or_none()


# --- exports (docs/specs/exports.md section 10) --------------------------------------------


def insert_export(
    session: Session,
    *,
    export_id: uuid.UUID,
    proposal_id: uuid.UUID,
    approval_id: uuid.UUID,
    export_type: str,
    export_schema_version: str,
    generated_at: datetime,
    correlation_id: str,
    actor_id: str,
    content_sha256: str,
    outcome: str,
) -> ExportRow:
    row = ExportRow(
        export_id=export_id,
        proposal_id=proposal_id,
        approval_id=approval_id,
        export_type=export_type,
        export_schema_version=export_schema_version,
        generated_at=generated_at,
        correlation_id=correlation_id,
        content_sha256=content_sha256,
        outcome=outcome,
        actor_id=actor_id,
    )
    session.add(row)
    session.flush()
    return row


def get_export(
    session: Session, *, organization_id: uuid.UUID, export_id: uuid.UUID
) -> ExportRow | None:
    return session.execute(
        select(ExportRow)
        .join(ProposalRow, ProposalRow.proposal_id == ExportRow.proposal_id)
        .where(ExportRow.export_id == export_id, _owned_by(organization_id))
    ).scalar_one_or_none()


def list_exports_by_proposal_id(
    session: Session, *, organization_id: uuid.UUID, proposal_id: uuid.UUID
) -> list[ExportRow]:
    return list(
        session.execute(
            select(ExportRow)
            .join(ProposalRow, ProposalRow.proposal_id == ExportRow.proposal_id)
            .where(ExportRow.proposal_id == proposal_id, _owned_by(organization_id))
            .order_by(ExportRow.generated_at.asc(), ExportRow.export_id.asc())
        ).scalars()
    )


# --- audit_events --------------------------------------------------------------------------


def insert_audit_event(
    session: Session,
    *,
    organization_id: uuid.UUID,
    actor_id: str,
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
        organization_id=organization_id,
        event_type=event_type,
        occurred_at=now_utc(),
        correlation_id=correlation_id,
        caller_type="http_api",
        actor_id=actor_id,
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
    session: Session,
    *,
    organization_id: uuid.UUID,
    idempotency_key: str,
    endpoint: str,
    request_input_fingerprint: str,
) -> IdempotencyReplay | None:
    """Returns an IdempotencyReplay if a settled, matching prior response should be replayed
    verbatim (no service call). Returns None if the caller should proceed to execute the
    operation (either no record exists, a prior attempt claimed the key but never settled, or
    this call just atomically reclaimed an expired record). Raises IdempotencyConflict if an
    unexpired, settled record exists with a different request fingerprint.

    The unique (idempotency_key, endpoint) primary key, plus a conditional UPDATE for the
    expired-reclaim case (docs/specs/database-persistence-completion.md), are the sole
    concurrency authority -- never an in-memory check. Every retry below is a single, bounded,
    non-recursive re-read of authoritative DB state; this function never calls itself.
    """
    now = now_utc()
    key = (organization_id, idempotency_key, endpoint)
    existing = session.get(IdempotencyRecordRow, key)

    if existing is None:
        if _try_insert_new_claim(
            session, organization_id, idempotency_key, endpoint, request_input_fingerprint, now
        ):
            return None
        # Lost the first-ever-claim race -- another caller inserted first. Re-read once,
        # non-recursively, and fall through to the branches below.
        session.expire_all()
        existing = session.get(IdempotencyRecordRow, key)
        assert existing is not None

    if _as_aware_utc(existing.expires_at) > now:
        return _resolve_unexpired(existing, request_input_fingerprint)

    # Expired: reclaim atomically in place rather than INSERTing against the still-existing
    # primary key (docs/specs/database-persistence-completion.md section 1's root-cause fix).
    if _try_reclaim_expired_row(
        session, organization_id, idempotency_key, endpoint, request_input_fingerprint, now
    ):
        return None
    # Lost the reclaim race -- another caller reclaimed it first. Re-read once, non-recursively;
    # its expires_at was just refreshed by the winner, so the unexpired-row branch applies.
    session.expire_all()
    existing = session.get(IdempotencyRecordRow, key)
    assert existing is not None
    return _resolve_unexpired(existing, request_input_fingerprint)


def _resolve_unexpired(
    existing: IdempotencyRecordRow, request_input_fingerprint: str
) -> IdempotencyReplay | None:
    """Unexpired-row semantics, unchanged from the original approved contract: settled +
    matching fingerprint replays; settled + different fingerprint conflicts; unsettled
    proceeds without a fresh write (another attempt, possibly still in flight, owns the claim)."""
    if existing.settled:
        if existing.request_input_fingerprint != request_input_fingerprint:
            raise IdempotencyConflict()
        assert existing.response_status is not None
        return IdempotencyReplay(
            response_status=existing.response_status,
            response_body_json=existing.response_body_json,
        )
    return None


def _try_insert_new_claim(
    session: Session,
    organization_id: uuid.UUID,
    idempotency_key: str,
    endpoint: str,
    request_input_fingerprint: str,
    now: datetime,
) -> bool:
    """True if this call won the first-ever-claim race (no row existed for this key before)."""
    row = IdempotencyRecordRow(
        organization_id=organization_id,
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
        return False
    return True


def _try_reclaim_expired_row(
    session: Session,
    organization_id: uuid.UUID,
    idempotency_key: str,
    endpoint: str,
    request_input_fingerprint: str,
    now: datetime,
) -> bool:
    """Atomically resets an expired (idempotency_key, endpoint) row into a fresh, unsettled
    claim for a new request -- same physical row (idempotency_key/endpoint preserved), every
    stale field wiped so nothing from the prior operation can be replayed or gate a conflict
    (docs/specs/database-persistence-completion.md sections 2/4). Mirrors
    settle_idempotency_key's own conditional-UPDATE-plus-rowcount pattern exactly: True means
    this call won the reclaim race; False means another caller reclaimed it first."""
    result = session.execute(
        update(IdempotencyRecordRow)
        .where(
            IdempotencyRecordRow.organization_id == organization_id,
            IdempotencyRecordRow.idempotency_key == idempotency_key,
            IdempotencyRecordRow.endpoint == endpoint,
            IdempotencyRecordRow.expires_at <= now,
        )
        .values(
            request_input_fingerprint=request_input_fingerprint,
            settled=False,
            response_status=None,
            response_body_json=None,
            proposal_id=None,
            created_at=now,
            expires_at=now + IDEMPOTENCY_RETENTION,
        ),
        # The WHERE clause compares a datetime column; SQLAlchemy's default "evaluate"
        # session-sync strategy re-checks that comparison in Python against any already-loaded
        # ORM object, which breaks on SQLite's read-back-naive tzinfo quirk (the actual SQL-level
        # comparison, executed by the database engine on the real column values, is unaffected --
        # both sides go through the same dialect serialization and compare correctly). Disabling
        # session sync here is safe: every caller re-reads fresh state via session.get()/
        # expire_all() immediately after, never relies on in-session attribute sync from this
        # statement.
        execution_options={"synchronize_session": False},
    )
    rowcount: int = cast(CursorResult[Any], result).rowcount
    return rowcount == 1


def settle_idempotency_key(
    session: Session,
    *,
    organization_id: uuid.UUID,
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
            IdempotencyRecordRow.organization_id == organization_id,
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


def list_audit_events_by_proposal_id(
    session: Session, *, organization_id: uuid.UUID, proposal_id: uuid.UUID
) -> list[AuditEventRow]:
    return list(
        session.execute(
            select(AuditEventRow)
            .where(
                AuditEventRow.proposal_id == proposal_id,
                AuditEventRow.organization_id == organization_id,
            )
            .order_by(AuditEventRow.occurred_at.asc(), AuditEventRow.event_id.asc())
        ).scalars()
    )


def get_settled_idempotency_record(
    session: Session, *, organization_id: uuid.UUID, idempotency_key: str, endpoint: str
) -> IdempotencyRecordRow | None:
    return session.execute(
        select(IdempotencyRecordRow).where(
            IdempotencyRecordRow.organization_id == organization_id,
            IdempotencyRecordRow.idempotency_key == idempotency_key,
            IdempotencyRecordRow.endpoint == endpoint,
        )
    ).scalar_one_or_none()


# --- organizations / api_credentials (docs/specs/access-control.md sections 2-4) ---------------


def insert_organization(
    session: Session, *, organization_id: uuid.UUID, name: str
) -> OrganizationRow:
    row = OrganizationRow(organization_id=organization_id, name=name, created_at=now_utc())
    session.add(row)
    session.flush()
    return row


def get_organization_by_name(session: Session, name: str) -> OrganizationRow | None:
    """Authentication-boundary lookup (no organization scope by definition): used only by the
    credential bootstrap CLI, never by a request handler."""
    return session.execute(
        select(OrganizationRow).where(OrganizationRow.name == name)
    ).scalar_one_or_none()


def insert_api_credential(
    session: Session,
    *,
    credential_id: uuid.UUID,
    organization_id: uuid.UUID,
    token_hash: str,
    actor_id: str,
) -> ApiCredentialRow:
    """Stores the hash only. The caller (the bootstrap CLI) holds the raw token exactly once."""
    row = ApiCredentialRow(
        credential_id=credential_id,
        organization_id=organization_id,
        token_hash=token_hash,
        actor_id=actor_id,
        created_at=now_utc(),
        disabled_at=None,
    )
    session.add(row)
    session.flush()
    return row


def find_api_credential_by_token_hash(session: Session, token_hash: str) -> ApiCredentialRow | None:
    """Authentication-boundary lookup (no organization scope by definition): this is the one
    read that turns a presented secret into an organization. Returns the row whether or not it
    is disabled -- the caller decides, so a disabled credential fails identically to an unknown
    one without a second query shape."""
    return session.execute(
        select(ApiCredentialRow).where(ApiCredentialRow.token_hash == token_hash)
    ).scalar_one_or_none()
