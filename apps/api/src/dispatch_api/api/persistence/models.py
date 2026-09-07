"""SQLAlchemy ORM models for the persisted tables (docs/specs/scheduling-api.md section 7 for
the original four; manual-overrides, approval-workflow, exports, and proposal-history specs for
the later ones).

Deliberately independent of HTTP DTOs (dispatch_api.api.dto), domain models
(dispatch_api.models), and application-service types (dispatch_api.services.types) -- storage
shape is not fused with any of those layers. Portable column types only (json/text/uuid/
timestamp/boolean/integer) so this schema and these models work unmodified against both SQLite
(default fast tests) and PostgreSQL (production, opt-in live_db integration test) -- no
Postgres-only JSONB or other dialect-specific type.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    PrimaryKeyConstraint,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import Uuid


class Base(DeclarativeBase):
    pass


class OrganizationRow(Base):
    """The tenant boundary (docs/specs/access-control.md section 2). Identity only -- no
    settings, plans, or configuration. Every operational row belongs to exactly one organization,
    directly (scheduling_requests, proposals, idempotency_records, audit_events) or through its
    proposal (routing_snapshots, approvals, exports, manual_overrides)."""

    __tablename__ = "organizations"

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ApiCredentialRow(Base):
    """One bearer credential bound to exactly one organization and one actor label
    (docs/specs/access-control.md section 3). Only the SHA-256 hex of the token is stored; the
    raw token exists once, at creation, on the bootstrapping operator's terminal. `disabled_at`
    set means revoked: it fails authentication exactly like an unknown token."""

    __tablename__ = "api_credentials"

    credential_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.organization_id"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    actor_id: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SchedulingRequestRow(Base):
    """An immutable canonical input version, keyed by content-identity input_fingerprint
    within one organization (docs/specs/access-control.md section 1: the key is
    (organization_id, input_fingerprint), so identical content deduplicates per organization and
    nothing is shared across the tenant boundary).

    Identical request content deduplicates to one row (docs/specs/scheduling-api.md section 8);
    a row is never updated in place once written.
    """

    __tablename__ = "scheduling_requests"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.organization_id"), primary_key=True
    )
    input_fingerprint: Mapped[str] = mapped_column(Text, primary_key=True)
    operating_day: Mapped[date] = mapped_column(Date, nullable=False)
    fingerprint_schema_version: Mapped[str] = mapped_column(Text, nullable=False)
    canonical_request_json: Mapped[object] = mapped_column(JSON, nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ProposalRow(Base):
    """One immutable, permanent proposal record. Never updated or deleted once written
    (docs/specs/scheduling-api.md section 8) -- proposal_version is always 1 this stage (no
    mutable "schedule" aggregate exists yet); the column exists now so a future revision system
    does not require a schema migration to introduce it."""

    __tablename__ = "proposals"

    proposal_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.organization_id"), nullable=False
    )
    proposal_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    kind: Mapped[str] = mapped_column(Text, nullable=False)  # "generated" | "simulated"
    input_fingerprint: Mapped[str] = mapped_column(Text, nullable=False)
    proposal_fingerprint: Mapped[str] = mapped_column(Text, nullable=False)
    objective_set: Mapped[str] = mapped_column(Text, nullable=False)
    fingerprint_schema_version: Mapped[str] = mapped_column(Text, nullable=False)
    api_version: Mapped[str] = mapped_column(Text, nullable=False)
    correlation_id: Mapped[str] = mapped_column(Text, nullable=False)
    canonical_schedule_json: Mapped[object] = mapped_column(JSON, nullable=False)
    canonical_explanation_json: Mapped[object] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "input_fingerprint"],
            ["scheduling_requests.organization_id", "scheduling_requests.input_fingerprint"],
            name="fk_proposals_organization_request",
        ),
    )


class IdempotencyRecordRow(Base):
    """Race-safety design: docs/specs/scheduling-api.md section 9. The (idempotency_key,
    endpoint) primary key is the concurrency authority -- a concurrent INSERT that violates it,
    or a conditional UPDATE ... WHERE settled = false that affects zero rows, is how a
    settlement race is detected and resolved, never an in-memory check.

    24h retention (created_at + 24h = expires_at) with lazy expiry is an explicit MVP
    operational choice, not a permanent retention policy. Keyed by organization first
    (docs/specs/access-control.md section 10): the same key in two organizations is two
    independent records."""

    __tablename__ = "idempotency_records"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.organization_id"), nullable=False
    )
    idempotency_key: Mapped[str] = mapped_column(Text, nullable=False)
    endpoint: Mapped[str] = mapped_column(Text, nullable=False)
    request_input_fingerprint: Mapped[str] = mapped_column(Text, nullable=False)
    settled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    response_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    response_body_json: Mapped[object | None] = mapped_column(JSON, nullable=True)
    proposal_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("proposals.proposal_id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        PrimaryKeyConstraint(
            "organization_id", "idempotency_key", "endpoint", name="pk_idempotency_records"
        ),
    )


class ManualOverrideRow(Base):
    """One durable trace per *successful* manual override (docs/specs/manual-overrides.md
    section 10). Only written when the override structurally applies and simulate_schedule()
    succeeds -- a rejected attempt (structural error, stale baseline, IV1-IV9 rejection,
    optimizer/validation/explanation failure) is recorded only via a best-effort audit_events
    row, never a manual_overrides row (the "smallest truthful model" decision). outcome is
    therefore always "success" and error_code always NULL today; both columns exist, nullable,
    for forward compatibility only -- not fabricated data.
    """

    __tablename__ = "manual_overrides"

    override_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    baseline_proposal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("proposals.proposal_id"), nullable=False
    )
    baseline_proposal_fingerprint: Mapped[str] = mapped_column(Text, nullable=False)
    resulting_simulation_proposal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("proposals.proposal_id"), nullable=False
    )
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    correlation_id: Mapped[str] = mapped_column(Text, nullable=False)
    actor_id: Mapped[str | None] = mapped_column(Text, nullable=True)  # NULL only on legacy rows
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    override_command_json: Mapped[object] = mapped_column(JSON, nullable=False)
    outcome: Mapped[str] = mapped_column(Text, nullable=False)
    error_code: Mapped[str | None] = mapped_column(Text, nullable=True)


class ApprovalRow(Base):
    """One immutable historical fact per approved proposal (docs/specs/approval-workflow.md
    section 12). Proves only that a human explicitly approved this exact, already-computed
    proposal -- never that it is currently safe/authorized to execute (no routing/data-freshness
    snapshot is bound here; see the module docstring on dispatch_api.services.approval).
    `proposal_id` is UNIQUE: a proposal may have at most one approval (V1 rule, no revoke).
    """

    __tablename__ = "approvals"

    approval_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    proposal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("proposals.proposal_id"), nullable=False, unique=True
    )
    proposal_version: Mapped[int] = mapped_column(Integer, nullable=False)
    proposal_fingerprint: Mapped[str] = mapped_column(Text, nullable=False)
    input_fingerprint: Mapped[str] = mapped_column(Text, nullable=False)
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    correlation_id: Mapped[str] = mapped_column(Text, nullable=False)
    actor_id: Mapped[str | None] = mapped_column(Text, nullable=True)  # NULL only on legacy rows
    note: Mapped[str | None] = mapped_column(Text, nullable=True)


class ExportRow(Base):
    """One record per generated export (docs/specs/exports.md section 10). No file bytes are
    persisted here or anywhere -- the bundle is regenerated deterministically on demand from
    generated_at plus already-immutable persisted proposal/approval data (an idempotent replay
    reuses THIS row's own generated_at, never datetime.now(UTC) again, so regeneration is
    byte-identical). No UNIQUE(proposal_id) -- an operator may export the same approved proposal
    more than once, each with its own export_id/Idempotency-Key.
    """

    __tablename__ = "exports"

    export_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    proposal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("proposals.proposal_id"), nullable=False
    )
    approval_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("approvals.approval_id"), nullable=False
    )
    export_type: Mapped[str] = mapped_column(Text, nullable=False)
    export_schema_version: Mapped[str] = mapped_column(Text, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    correlation_id: Mapped[str] = mapped_column(Text, nullable=False)
    content_sha256: Mapped[str] = mapped_column(Text, nullable=False)
    outcome: Mapped[str] = mapped_column(Text, nullable=False)  # "success" | "failure"
    actor_id: Mapped[str | None] = mapped_column(Text, nullable=True)  # NULL only on legacy rows


class RoutingSnapshotRow(Base):
    """Exactly one immutable routing snapshot per proposal (docs/specs/proposal-history.md
    section 5, decision D2): the canonical resolved travel facts the deterministic core consumed
    to produce that proposal, plus truthful provider identity. `proposal_id` is UNIQUE and the
    FK points from the snapshot to its proposal (the same direction as approvals/exports), so a
    proposal persisted before this table existed simply has no row here -- never a fabricated
    or backfilled one (decision D5). Never updated or deleted once written.

    Persists only normalized scheduling facts: canonical coordinates, availability, duration,
    distance, provider name/version/routing mode, resolution time, schema version. Never an API
    key, auth header, raw vendor payload, or Location.label."""

    __tablename__ = "routing_snapshots"

    routing_snapshot_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    proposal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("proposals.proposal_id"), nullable=False, unique=True
    )
    routing_snapshot_fingerprint: Mapped[str] = mapped_column(Text, nullable=False)
    routing_snapshot_schema_version: Mapped[str] = mapped_column(Text, nullable=False)
    provider_name: Mapped[str] = mapped_column(Text, nullable=False)
    provider_version: Mapped[str] = mapped_column(Text, nullable=False)
    routing_mode: Mapped[str] = mapped_column(Text, nullable=False)
    leg_count: Mapped[int] = mapped_column(Integer, nullable=False)
    unavailable_leg_count: Mapped[int] = mapped_column(Integer, nullable=False)
    canonical_legs_json: Mapped[object] = mapped_column(JSON, nullable=False)
    resolved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AuditEventRow(Base):
    """One row per request outcome (docs/specs/scheduling-api.md section 10). caller_type is
    always "http_api". organization_id and actor_id come from the authenticated CallerContext
    (docs/specs/access-control.md section 12): who did what, for which organization, to which
    proposal. actor_id is NULL only on rows persisted before access control existed."""

    __tablename__ = "audit_events"

    event_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.organization_id"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    correlation_id: Mapped[str] = mapped_column(Text, nullable=False)
    caller_type: Mapped[str] = mapped_column(Text, nullable=False)
    actor_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    api_version: Mapped[str] = mapped_column(Text, nullable=False)
    input_fingerprint: Mapped[str | None] = mapped_column(Text, nullable=True)
    proposal_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    proposal_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    proposal_fingerprint: Mapped[str | None] = mapped_column(Text, nullable=True)
    outcome: Mapped[str] = mapped_column(Text, nullable=False)  # "success" | "failure"
    error_code: Mapped[str | None] = mapped_column(Text, nullable=True)
