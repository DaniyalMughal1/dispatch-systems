"""Tests for deterministic proposal comparison (dispatch_api.services.comparison).

Covers docs/specs/simulation-comparison.md section 14's 23 required test items. Builder-
function convention mirrors every other test file in this project (local, file-private, not
imported elsewhere). Most fixtures construct GenerateScheduleResult/SimulationResult directly
(not through generate_schedule/simulate_schedule) for exact control over the exact assignment/
exception scenario each item requires; a few integration tests run the real pipeline to prove
fingerprint propagation and realistic explanation content end-to-end.
"""

import inspect
from datetime import UTC, date, datetime

import pytest

import sample_data
from dispatch_api.explanations import (
    AssignmentExplanation,
    ExceptionExplanation,
    ScheduledFactCode,
    ScheduledTripFact,
    SchedulingExplanation,
    UnscheduledReasonCode,
    UnscheduledTripReason,
)
from dispatch_api.independent_validator import (
    ValidationResult,
    ValidationViolation,
    ValidationViolationCode,
)
from dispatch_api.models import (
    Assignment,
    ConstraintType,
    ConstraintViolation,
    DriverId,
    SchedulingException,
    SchedulingResult,
    TripId,
    VehicleId,
)
from dispatch_api.services import comparison_types
from dispatch_api.services.comparison import compare_proposals
from dispatch_api.services.comparison_types import (
    AssignmentChangeCode,
    ComparisonCompatibilityCode,
    ExceptionReasonChangeCode,
    ProposalLike,
    ProposalPreference,
)
from dispatch_api.services.errors import InvalidProposalForComparisonError
from dispatch_api.services.fingerprint import OBJECTIVE_SET_IDENTIFIER
from dispatch_api.services.scheduling import generate_schedule
from dispatch_api.services.types import (
    CorrelationId,
    GenerateScheduleResult,
    ScheduleCommand,
    ScheduleMetadata,
    SimulationResult,
)

_OPERATING_DAY = date(2026, 5, 1)


def _instant(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 5, 1, hour, minute, tzinfo=UTC)


def _assignment(
    trip_id: str,
    *,
    driver_id: str = "driver-1",
    vehicle_id: str = "vehicle-1",
    pickup: datetime | None = None,
    dropoff: datetime | None = None,
) -> Assignment:
    return Assignment(
        trip_id=TripId(trip_id),
        driver_id=DriverId(driver_id),
        vehicle_id=VehicleId(vehicle_id),
        scheduled_pickup_time=pickup if pickup is not None else _instant(8, 0),
        scheduled_dropoff_time=dropoff if dropoff is not None else _instant(8, 30),
    )


def _assignment_explanation(
    trip_id: str, *, lateness_seconds: int | None = None
) -> AssignmentExplanation:
    facts = []
    if lateness_seconds is not None:
        facts.append(
            ScheduledTripFact(
                code=ScheduledFactCode.APPOINTMENT_LATENESS,
                trip_id=TripId(trip_id),
                candidate_driver_id=None,
                candidate_vehicle_id=None,
                lateness_seconds=lateness_seconds,
            )
        )
    return AssignmentExplanation(trip_id=TripId(trip_id), facts=facts)


def _exception(trip_id: str) -> SchedulingException:
    return SchedulingException(
        trip_id=TripId(trip_id),
        violated_constraints=[
            ConstraintViolation(
                constraint_type=ConstraintType.NO_STATICALLY_ELIGIBLE_PAIRING,
                trip_id=TripId(trip_id),
                message="no eligible pairing",
            )
        ],
    )


def _exception_explanation(
    trip_id: str, *, codes: frozenset[UnscheduledReasonCode]
) -> ExceptionExplanation:
    return ExceptionExplanation(
        trip_id=TripId(trip_id),
        reasons=[
            UnscheduledTripReason(
                code=code,
                trip_id=TripId(trip_id),
                candidate_driver_id=None,
                candidate_vehicle_id=None,
                source_violation=None,
            )
            for code in codes
        ],
    )


def _metadata(
    *,
    correlation_id: str = "c-1",
    objective_set: str = OBJECTIVE_SET_IDENTIFIER,
    input_fingerprint: str = "fp-input-1",
    proposal_fingerprint: str = "fp-proposal-1",
) -> ScheduleMetadata:
    return ScheduleMetadata(
        correlation_id=CorrelationId(correlation_id),
        generated_at=datetime(2026, 5, 1, 7, 0, tzinfo=UTC),
        objective_set=objective_set,
        input_fingerprint=input_fingerprint,
        proposal_fingerprint=proposal_fingerprint,
    )


def _proposal(
    *,
    assignments: list[Assignment] | None = None,
    exceptions: list[SchedulingException] | None = None,
    assignment_explanations: list[AssignmentExplanation] | None = None,
    exception_explanations: list[ExceptionExplanation] | None = None,
    operating_day: date = _OPERATING_DAY,
    metadata: ScheduleMetadata | None = None,
    valid: bool = True,
    result_type: type[ProposalLike] = GenerateScheduleResult,
) -> ProposalLike:
    assignments = assignments if assignments is not None else []
    exceptions = exceptions if exceptions is not None else []
    resolved_assignment_explanations = (
        assignment_explanations
        if assignment_explanations is not None
        else [_assignment_explanation(str(a.trip_id)) for a in assignments]
    )
    resolved_exception_explanations = (
        exception_explanations
        if exception_explanations is not None
        else [_exception_explanation(str(e.trip_id), codes=frozenset()) for e in exceptions]
    )
    violations = (
        () if valid else (ValidationViolation(code=ValidationViolationCode.UNKNOWN_TRIP_ID),)
    )
    return result_type(
        metadata=metadata if metadata is not None else _metadata(),
        schedule=SchedulingResult(
            operating_day=operating_day, assignments=assignments, exceptions=exceptions
        ),
        validation=ValidationResult(valid=valid, violations=violations),
        explanation=SchedulingExplanation(
            operating_day=operating_day,
            assignment_explanations=resolved_assignment_explanations,
            exception_explanations=resolved_exception_explanations,
        ),
    )


# --- 1. Identical proposals -----------------------------------------------------------------


def test_identical_proposals_all_deltas_zero_and_tie() -> None:
    proposal = _proposal(
        assignments=[_assignment("trip-1"), _assignment("trip-2", vehicle_id="vehicle-2")],
        exceptions=[_exception("trip-3")],
    )

    comparison = compare_proposals(proposal, proposal)

    assert comparison.metrics.scheduled_count_delta == 0
    assert comparison.metrics.unscheduled_count_delta == 0
    assert comparison.metrics.coverage_percent_delta == 0
    assert comparison.metrics.total_appointment_lateness_seconds_delta == 0
    assert comparison.preference.preference == ProposalPreference.OBJECTIVE_TIE
    assert comparison.preference.decided_by is None
    assert all(
        change.codes
        in ((AssignmentChangeCode.UNCHANGED,), (AssignmentChangeCode.STILL_UNSCHEDULED,))
        for change in comparison.assignment_changes
    )
    assert all(
        change.code == ExceptionReasonChangeCode.UNCHANGED_REASON
        for change in comparison.exception_changes
    )


# --- 2-6. Lexicographic preference -----------------------------------------------------------


def test_so1_candidate_win() -> None:
    baseline = _proposal(assignments=[_assignment("trip-1")])
    candidate = _proposal(
        assignments=[_assignment("trip-1"), _assignment("trip-2", vehicle_id="vehicle-2")]
    )

    comparison = compare_proposals(baseline, candidate)

    assert comparison.preference.preference == ProposalPreference.CANDIDATE_PREFERRED
    assert comparison.preference.decided_by == "SO1"


def test_so1_baseline_win() -> None:
    baseline = _proposal(
        assignments=[_assignment("trip-1"), _assignment("trip-2", vehicle_id="vehicle-2")]
    )
    candidate = _proposal(assignments=[_assignment("trip-1")])

    comparison = compare_proposals(baseline, candidate)

    assert comparison.preference.preference == ProposalPreference.BASELINE_PREFERRED
    assert comparison.preference.decided_by == "SO1"


def test_equal_so1_so2_candidate_win() -> None:
    baseline = _proposal(
        assignments=[_assignment("trip-1")],
        assignment_explanations=[_assignment_explanation("trip-1", lateness_seconds=300)],
    )
    candidate = _proposal(
        assignments=[_assignment("trip-1")],
        assignment_explanations=[_assignment_explanation("trip-1", lateness_seconds=60)],
    )

    comparison = compare_proposals(baseline, candidate)

    assert comparison.preference.preference == ProposalPreference.CANDIDATE_PREFERRED
    assert comparison.preference.decided_by == "SO2"


def test_equal_so1_so2_baseline_win() -> None:
    baseline = _proposal(
        assignments=[_assignment("trip-1")],
        assignment_explanations=[_assignment_explanation("trip-1", lateness_seconds=60)],
    )
    candidate = _proposal(
        assignments=[_assignment("trip-1")],
        assignment_explanations=[_assignment_explanation("trip-1", lateness_seconds=300)],
    )

    comparison = compare_proposals(baseline, candidate)

    assert comparison.preference.preference == ProposalPreference.BASELINE_PREFERRED
    assert comparison.preference.decided_by == "SO2"


def test_true_objective_tie_ignores_other_metrics() -> None:
    baseline = _proposal(
        assignments=[_assignment("trip-1", vehicle_id="vehicle-1", driver_id="driver-1")]
    )
    candidate = _proposal(
        assignments=[
            _assignment(
                "trip-1",
                vehicle_id="vehicle-2",
                driver_id="driver-2",
                pickup=_instant(8, 0),
                dropoff=_instant(9, 0),
            )
        ]
    )

    comparison = compare_proposals(baseline, candidate)

    assert comparison.metrics.total_assignment_elapsed_seconds_delta != 0
    assert comparison.assignment_changes[0].codes == (
        AssignmentChangeCode.VEHICLE_CHANGED,
        AssignmentChangeCode.DRIVER_CHANGED,
        AssignmentChangeCode.DROPOFF_TIME_CHANGED,
    )
    assert comparison.preference.preference == ProposalPreference.OBJECTIVE_TIE
    assert comparison.preference.decided_by is None


# --- 7-9. Comparability gate -----------------------------------------------------------------


def test_different_input_fingerprint_withholds_preference_but_keeps_metrics() -> None:
    baseline = _proposal(
        assignments=[_assignment("trip-1")], metadata=_metadata(input_fingerprint="fp-a")
    )
    candidate = _proposal(
        assignments=[_assignment("trip-1"), _assignment("trip-2", vehicle_id="vehicle-2")],
        metadata=_metadata(input_fingerprint="fp-b"),
    )

    comparison = compare_proposals(baseline, candidate)

    assert comparison.compatibility.same_input_fingerprint is False
    assert ComparisonCompatibilityCode.INPUT_FINGERPRINT_DIFFERS in comparison.compatibility.reasons
    assert comparison.metrics.scheduled_count_delta == 1
    assert comparison.preference.preference == ProposalPreference.NOT_COMPARABLE
    assert comparison.preference.reasons == comparison.compatibility.reasons


def test_different_objective_set_withholds_preference() -> None:
    baseline = _proposal(metadata=_metadata(objective_set="dispatch-scheduling-so1-so2-v1"))
    candidate = _proposal(metadata=_metadata(objective_set="dispatch-scheduling-so1-only-v0"))

    comparison = compare_proposals(baseline, candidate)

    assert comparison.compatibility.same_objective_set is False
    assert ComparisonCompatibilityCode.OBJECTIVE_SET_DIFFERS in comparison.compatibility.reasons
    assert comparison.preference.preference == ProposalPreference.NOT_COMPARABLE


def test_different_operating_day_withholds_preference() -> None:
    baseline = _proposal(operating_day=date(2026, 5, 1))
    candidate = _proposal(operating_day=date(2026, 5, 2))

    comparison = compare_proposals(baseline, candidate)

    assert comparison.compatibility.same_operating_day is False
    assert ComparisonCompatibilityCode.OPERATING_DAY_DIFFERS in comparison.compatibility.reasons
    assert comparison.preference.preference == ProposalPreference.NOT_COMPARABLE
    assert comparison.preference.decided_by is None


# --- 10-16. Assignment changes ----------------------------------------------------------------


def test_vehicle_changed() -> None:
    baseline = _proposal(assignments=[_assignment("trip-1", vehicle_id="vehicle-1")])
    candidate = _proposal(assignments=[_assignment("trip-1", vehicle_id="vehicle-2")])

    comparison = compare_proposals(baseline, candidate)

    assert comparison.assignment_changes[0].codes == (AssignmentChangeCode.VEHICLE_CHANGED,)


def test_driver_changed() -> None:
    baseline = _proposal(assignments=[_assignment("trip-1", driver_id="driver-1")])
    candidate = _proposal(assignments=[_assignment("trip-1", driver_id="driver-2")])

    comparison = compare_proposals(baseline, candidate)

    assert comparison.assignment_changes[0].codes == (AssignmentChangeCode.DRIVER_CHANGED,)


def test_pickup_time_changed() -> None:
    baseline = _proposal(assignments=[_assignment("trip-1", pickup=_instant(8, 0))])
    candidate = _proposal(assignments=[_assignment("trip-1", pickup=_instant(8, 15))])

    comparison = compare_proposals(baseline, candidate)

    assert comparison.assignment_changes[0].codes == (AssignmentChangeCode.PICKUP_TIME_CHANGED,)


def test_dropoff_time_changed() -> None:
    baseline = _proposal(assignments=[_assignment("trip-1", dropoff=_instant(8, 30))])
    candidate = _proposal(assignments=[_assignment("trip-1", dropoff=_instant(8, 45))])

    comparison = compare_proposals(baseline, candidate)

    assert comparison.assignment_changes[0].codes == (AssignmentChangeCode.DROPOFF_TIME_CHANGED,)


def test_scheduled_to_unscheduled() -> None:
    baseline = _proposal(assignments=[_assignment("trip-1")])
    candidate = _proposal(exceptions=[_exception("trip-1")])

    comparison = compare_proposals(baseline, candidate)

    change = comparison.assignment_changes[0]
    assert change.codes == (AssignmentChangeCode.SCHEDULED_TO_UNSCHEDULED,)
    assert change.baseline_assignment is not None
    assert change.candidate_assignment is None


def test_unscheduled_to_scheduled() -> None:
    baseline = _proposal(exceptions=[_exception("trip-1")])
    candidate = _proposal(assignments=[_assignment("trip-1")])

    comparison = compare_proposals(baseline, candidate)

    change = comparison.assignment_changes[0]
    assert change.codes == (AssignmentChangeCode.UNSCHEDULED_TO_SCHEDULED,)
    assert change.baseline_assignment is None
    assert change.candidate_assignment is not None


def test_multiple_simultaneous_assignment_change_codes_in_declaration_order() -> None:
    baseline = _proposal(
        assignments=[_assignment("trip-1", vehicle_id="vehicle-1", pickup=_instant(8, 0))]
    )
    candidate = _proposal(
        assignments=[_assignment("trip-1", vehicle_id="vehicle-2", pickup=_instant(8, 15))]
    )

    comparison = compare_proposals(baseline, candidate)

    assert comparison.assignment_changes[0].codes == (
        AssignmentChangeCode.VEHICLE_CHANGED,
        AssignmentChangeCode.PICKUP_TIME_CHANGED,
    )


# --- 17-18. Exception changes ------------------------------------------------------------------


def test_exception_reason_unchanged() -> None:
    codes = frozenset({UnscheduledReasonCode.NO_FEASIBLE_PAIRING})
    baseline = _proposal(
        exceptions=[_exception("trip-1")],
        exception_explanations=[_exception_explanation("trip-1", codes=codes)],
    )
    candidate = _proposal(
        exceptions=[_exception("trip-1")],
        exception_explanations=[_exception_explanation("trip-1", codes=codes)],
    )

    comparison = compare_proposals(baseline, candidate)

    assert comparison.exception_changes[0].code == ExceptionReasonChangeCode.UNCHANGED_REASON


def test_exception_reason_added() -> None:
    baseline_codes = frozenset({UnscheduledReasonCode.NO_FEASIBLE_PAIRING})
    candidate_codes = frozenset(
        {
            UnscheduledReasonCode.NO_FEASIBLE_PAIRING,
            UnscheduledReasonCode.GLOBAL_SCHEDULING_CONTENTION,
        }
    )
    baseline = _proposal(
        exceptions=[_exception("trip-1")],
        exception_explanations=[_exception_explanation("trip-1", codes=baseline_codes)],
    )
    candidate = _proposal(
        exceptions=[_exception("trip-1")],
        exception_explanations=[_exception_explanation("trip-1", codes=candidate_codes)],
    )

    comparison = compare_proposals(baseline, candidate)

    assert comparison.exception_changes[0].code == ExceptionReasonChangeCode.REASON_ADDED


def test_exception_reason_removed() -> None:
    baseline_codes = frozenset(
        {
            UnscheduledReasonCode.NO_FEASIBLE_PAIRING,
            UnscheduledReasonCode.GLOBAL_SCHEDULING_CONTENTION,
        }
    )
    candidate_codes = frozenset({UnscheduledReasonCode.NO_FEASIBLE_PAIRING})
    baseline = _proposal(
        exceptions=[_exception("trip-1")],
        exception_explanations=[_exception_explanation("trip-1", codes=baseline_codes)],
    )
    candidate = _proposal(
        exceptions=[_exception("trip-1")],
        exception_explanations=[_exception_explanation("trip-1", codes=candidate_codes)],
    )

    comparison = compare_proposals(baseline, candidate)

    assert comparison.exception_changes[0].code == ExceptionReasonChangeCode.REASON_REMOVED


def test_exception_reason_set_changed() -> None:
    baseline_codes = frozenset({UnscheduledReasonCode.NO_FEASIBLE_PAIRING})
    candidate_codes = frozenset({UnscheduledReasonCode.GLOBAL_SCHEDULING_CONTENTION})
    baseline = _proposal(
        exceptions=[_exception("trip-1")],
        exception_explanations=[_exception_explanation("trip-1", codes=baseline_codes)],
    )
    candidate = _proposal(
        exceptions=[_exception("trip-1")],
        exception_explanations=[_exception_explanation("trip-1", codes=candidate_codes)],
    )

    comparison = compare_proposals(baseline, candidate)

    assert comparison.exception_changes[0].code == ExceptionReasonChangeCode.REASON_SET_CHANGED


# --- 19. Deterministic ordering ----------------------------------------------------------------


def test_deterministic_ordering_across_repeated_calls() -> None:
    baseline = _proposal(
        assignments=[
            _assignment("trip-c", vehicle_id="vehicle-2"),
            _assignment("trip-a"),
            _assignment("trip-b", vehicle_id="vehicle-3"),
        ],
        exceptions=[_exception("trip-z"), _exception("trip-x")],
    )
    candidate = _proposal(
        assignments=[
            _assignment("trip-a", vehicle_id="vehicle-9"),
            _assignment("trip-b"),
            _assignment("trip-c"),
        ],
        exceptions=[_exception("trip-x"), _exception("trip-z")],
    )

    first = compare_proposals(baseline, candidate)
    second = compare_proposals(baseline, candidate)

    assert first == second
    assert [c.trip_id for c in first.assignment_changes] == sorted(
        c.trip_id for c in first.assignment_changes
    )
    assert [c.trip_id for c in first.exception_changes] == sorted(
        c.trip_id for c in first.exception_changes
    )


# --- 20. Fingerprint/objective-set/correlation-id propagation ---------------------------------


def test_fingerprints_and_identifiers_copied_verbatim_never_recomputed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import dispatch_api.services.fingerprint as fingerprint_module

    def _boom(*args: object, **kwargs: object) -> str:
        raise AssertionError("compare_proposals must never recompute a fingerprint")

    monkeypatch.setattr(fingerprint_module, "compute_input_fingerprint", _boom)
    monkeypatch.setattr(fingerprint_module, "compute_proposal_fingerprint", _boom)

    baseline = _proposal(
        metadata=_metadata(
            correlation_id="c-baseline",
            input_fingerprint="fp-in-baseline",
            proposal_fingerprint="fp-prop-baseline",
            objective_set="objective-set-baseline",
        )
    )
    candidate = _proposal(
        metadata=_metadata(
            correlation_id="c-candidate",
            input_fingerprint="fp-in-candidate",
            proposal_fingerprint="fp-prop-candidate",
            objective_set="objective-set-candidate",
        )
    )

    comparison = compare_proposals(baseline, candidate)

    assert comparison.baseline_input_fingerprint == "fp-in-baseline"
    assert comparison.candidate_input_fingerprint == "fp-in-candidate"
    assert comparison.baseline_proposal_fingerprint == "fp-prop-baseline"
    assert comparison.candidate_proposal_fingerprint == "fp-prop-candidate"
    assert comparison.baseline_objective_set == "objective-set-baseline"
    assert comparison.candidate_objective_set == "objective-set-candidate"
    assert comparison.baseline_correlation_id == CorrelationId("c-baseline")
    assert comparison.candidate_correlation_id == CorrelationId("c-candidate")


def test_fingerprint_propagation_through_real_pipeline() -> None:
    """Integration: real generate_schedule() output carries through compare_proposals()
    unmodified -- same request produces the same input_fingerprint and proposal_fingerprint
    deterministically, and comparison never touches either."""
    dataset = sample_data.load_dataset("tiny")
    command = ScheduleCommand(request=dataset.request)

    baseline = generate_schedule(command, dataset.travel_time_provider)
    candidate = generate_schedule(command, dataset.travel_time_provider)

    comparison = compare_proposals(baseline, candidate)

    assert comparison.baseline_input_fingerprint == baseline.metadata.input_fingerprint
    assert comparison.candidate_input_fingerprint == candidate.metadata.input_fingerprint
    assert comparison.baseline_input_fingerprint == comparison.candidate_input_fingerprint
    assert comparison.baseline_proposal_fingerprint == comparison.candidate_proposal_fingerprint
    assert comparison.compatibility.comparable_for_objective_preference is True
    assert comparison.preference.preference == ProposalPreference.OBJECTIVE_TIE


# --- 21. No mutation ----------------------------------------------------------------------------


def test_neither_proposal_is_mutated() -> None:
    baseline = _proposal(assignments=[_assignment("trip-1")], exceptions=[_exception("trip-2")])
    candidate = _proposal(
        assignments=[_assignment("trip-1", vehicle_id="vehicle-2")],
        exceptions=[_exception("trip-3")],
    )
    baseline_assignments_before = list(baseline.schedule.assignments)
    baseline_exceptions_before = list(baseline.schedule.exceptions)
    candidate_assignments_before = list(candidate.schedule.assignments)
    candidate_exceptions_before = list(candidate.schedule.exceptions)

    compare_proposals(baseline, candidate)

    assert baseline.schedule.assignments == baseline_assignments_before
    assert baseline.schedule.exceptions == baseline_exceptions_before
    assert candidate.schedule.assignments == candidate_assignments_before
    assert candidate.schedule.exceptions == candidate_exceptions_before


# --- ProposalLike accepts both result types -----------------------------------------------------


def test_compares_across_generate_and_simulation_result_types() -> None:
    baseline = _proposal(assignments=[_assignment("trip-1")], result_type=GenerateScheduleResult)
    candidate = _proposal(
        assignments=[_assignment("trip-1"), _assignment("trip-2", vehicle_id="vehicle-2")],
        result_type=SimulationResult,
    )

    comparison = compare_proposals(baseline, candidate)

    assert comparison.preference.preference == ProposalPreference.CANDIDATE_PREFERRED


# --- 22. Invalid validation state fails loudly --------------------------------------------------


def test_invalid_baseline_validation_raises() -> None:
    baseline = _proposal(valid=False)
    candidate = _proposal()

    with pytest.raises(InvalidProposalForComparisonError):
        compare_proposals(baseline, candidate)


def test_invalid_candidate_validation_raises() -> None:
    baseline = _proposal()
    candidate = _proposal(valid=False)

    with pytest.raises(InvalidProposalForComparisonError):
        compare_proposals(baseline, candidate)


# --- 23. Elapsed-time metric naming/semantics ---------------------------------------------------


def test_elapsed_metric_includes_full_span_not_just_travel_time() -> None:
    proposal = _proposal(
        assignments=[_assignment("trip-1", pickup=_instant(8, 0), dropoff=_instant(8, 45))]
    )

    metrics = compare_proposals(proposal, proposal).metrics

    assert metrics.baseline.total_assignment_elapsed_seconds == 45 * 60
    assert metrics.candidate.total_assignment_elapsed_seconds == 45 * 60


def test_elapsed_metric_docstring_disclaims_travel_time() -> None:
    source = inspect.getsource(comparison_types)
    assert "MUST NOT be presented as travel time" in source
    assert "total_assignment_duration_seconds" not in source
