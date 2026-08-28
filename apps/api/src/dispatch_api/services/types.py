"""Typed command/result contracts for dispatch_api.services
(docs/specs/application-services.md).

This module defines shape only -- no orchestration logic lives here, mirroring
dispatch_api.models' own "shape only" convention.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import NewType

from dispatch_api.explanations import SchedulingExplanation
from dispatch_api.independent_validator import ValidationResult
from dispatch_api.models import SchedulingRequest, SchedulingResult

CorrelationId = NewType("CorrelationId", str)


@dataclass(frozen=True)
class ScheduleCommand:
    """The one shared input envelope for both generate_schedule and simulate_schedule --
    their input data is identical; only caller intent (which function is called) differs.

    travel_time_provider is deliberately NOT part of this envelope -- it is an
    infrastructure dependency, passed as a separate function argument, matching
    schedule()/validate_schedule_or_raise()/explain_result()'s own existing convention.
    """

    request: SchedulingRequest
    correlation_id: CorrelationId | None = None


@dataclass(frozen=True)
class ScheduleMetadata:
    """Envelope-level facts about one service call. Every field here is sourced truthfully
    from this layer alone -- no provider provenance, cache-hit status, routing-snapshot ID,
    external data version, user/approval/agent identity. Those require infrastructure that
    does not exist yet (persistence, auth, a bootstrap/composition layer) and must not be
    fabricated here."""

    correlation_id: CorrelationId
    generated_at: datetime
    objective_set: str
    input_fingerprint: str
    proposal_fingerprint: str


@dataclass(frozen=True)
class _SchedulingOutcome:
    """Private base shared by GenerateScheduleResult/SimulationResult to avoid literal field
    duplication -- never instantiated or exposed directly."""

    metadata: ScheduleMetadata
    schedule: SchedulingResult
    validation: ValidationResult
    explanation: SchedulingExplanation


@dataclass(frozen=True)
class GenerateScheduleResult(_SchedulingOutcome):
    """A candidate operational proposal. Later stages (approval-workflow) may bind an
    approval to metadata.proposal_fingerprint. Never persisted by this stage."""


@dataclass(frozen=True)
class SimulationResult(_SchedulingOutcome):
    """Side-effect-free, safe to call repeatedly, never operationally binding. Distinct at
    the type level from GenerateScheduleResult so no future code can mistake a simulation for
    a real proposal by construction, not convention."""
