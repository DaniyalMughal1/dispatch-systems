"""Typed application-service orchestration layer (docs/specs/application-services.md).

The one supported product-facing entry point for consequential scheduling workflows. Future
HTTP/API, CLI, vendor-connector, and agent/tool-adapter callers should call
generate_schedule()/simulate_schedule() here rather than dispatch_api.optimizer.schedule()
directly -- see the spec's section 12 for the exact policy and its test-suite exemptions.
"""

from .comparison import compare_proposals, compute_proposal_metrics
from .comparison_types import (
    COMPARISON_SCHEMA_VERSION,
    AssignmentChange,
    AssignmentChangeCode,
    ComparisonCompatibilityCode,
    ExceptionChange,
    ExceptionReasonChangeCode,
    ObjectivePreferenceResult,
    ProposalComparison,
    ProposalCompatibility,
    ProposalLike,
    ProposalMetrics,
    ProposalMetricsDelta,
    ProposalPreference,
)
from .errors import (
    ApplicationServiceError,
    ExplanationGenerationFailedError,
    InvalidProposalForComparisonError,
    InvalidScheduleCommandError,
    ScheduleGenerationFailedError,
    ScheduleValidationFailedError,
    UnexpectedApplicationServiceError,
)
from .fingerprint import (
    FINGERPRINT_SCHEMA_VERSION,
    OBJECTIVE_SET_IDENTIFIER,
    compute_input_fingerprint,
    compute_proposal_fingerprint,
)
from .replay import (
    PersistedRecordInconsistentError,
    ReplayOutcome,
    ReplayRecord,
    ReplayStatus,
    replay_proposal,
)
from .routing_snapshot import (
    ROUTING_SNAPSHOT_SCHEMA_VERSION,
    RecordingTravelTimeProvider,
    RoutingLegSnapshot,
    RoutingSnapshot,
    RoutingSnapshotCorruptError,
    RoutingSnapshotInconsistentError,
    SnapshotTravelTimeProvider,
    TravelProviderUnidentifiedError,
    build_routing_snapshot,
    compute_routing_snapshot_fingerprint,
    record_travel,
    routing_legs_to_canonical_json,
    routing_snapshot_from_canonical_json,
)
from .scheduling import generate_schedule, simulate_schedule
from .types import (
    CorrelationId,
    GenerateScheduleResult,
    ScheduleCommand,
    ScheduleMetadata,
    SimulationResult,
)

__all__ = [
    "COMPARISON_SCHEMA_VERSION",
    "FINGERPRINT_SCHEMA_VERSION",
    "OBJECTIVE_SET_IDENTIFIER",
    "ROUTING_SNAPSHOT_SCHEMA_VERSION",
    "ApplicationServiceError",
    "AssignmentChange",
    "AssignmentChangeCode",
    "ComparisonCompatibilityCode",
    "CorrelationId",
    "ExceptionChange",
    "ExceptionReasonChangeCode",
    "ExplanationGenerationFailedError",
    "GenerateScheduleResult",
    "InvalidProposalForComparisonError",
    "InvalidScheduleCommandError",
    "ObjectivePreferenceResult",
    "PersistedRecordInconsistentError",
    "ProposalCompatibility",
    "ProposalComparison",
    "ProposalLike",
    "ProposalMetrics",
    "ProposalMetricsDelta",
    "ProposalPreference",
    "RecordingTravelTimeProvider",
    "ReplayOutcome",
    "ReplayRecord",
    "ReplayStatus",
    "RoutingLegSnapshot",
    "RoutingSnapshot",
    "RoutingSnapshotCorruptError",
    "RoutingSnapshotInconsistentError",
    "ScheduleCommand",
    "ScheduleGenerationFailedError",
    "ScheduleMetadata",
    "ScheduleValidationFailedError",
    "SimulationResult",
    "SnapshotTravelTimeProvider",
    "TravelProviderUnidentifiedError",
    "UnexpectedApplicationServiceError",
    "build_routing_snapshot",
    "compare_proposals",
    "compute_input_fingerprint",
    "compute_proposal_fingerprint",
    "compute_proposal_metrics",
    "compute_routing_snapshot_fingerprint",
    "generate_schedule",
    "record_travel",
    "replay_proposal",
    "routing_legs_to_canonical_json",
    "routing_snapshot_from_canonical_json",
    "simulate_schedule",
]
