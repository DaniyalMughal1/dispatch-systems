"""Generic corpus runner: one pipeline for every scenario.

    IV1-IV9 -> optimizer.schedule -> independent_validator (oracle) -> explanations ->
    partition/accounting -> fingerprint determinism (second run) -> scenario expectations.

The independent validator is treated as the oracle: any schedule it rejects is a defect in
the optimizer, whatever the scenario expected. A raised OptimizerInternalError on IV-valid input
is likewise a defect (the contract says infeasibility is a SchedulingException, never a raise).
"""

from dataclasses import dataclass

from dispatch_api.explanations import (
    ScheduledFactCode,
    SchedulingExplanation,
    UnscheduledReasonCode,
    explain_result,
)
from dispatch_api.independent_validator import ValidationResult, validate_schedule
from dispatch_api.models import SchedulingResult, TripId
from dispatch_api.optimizer import schedule
from dispatch_api.services.fingerprint import (
    compute_input_fingerprint,
    compute_proposal_fingerprint,
)
from dispatch_api.validation import validate_scheduling_request
from sample_data.corpus import Scenario


@dataclass(frozen=True)
class Outcome:
    result: SchedulingResult
    validation: ValidationResult
    explanation: SchedulingExplanation
    proposal_fingerprint: str
    reason_codes: dict[TripId, frozenset[UnscheduledReasonCode]]
    total_lateness_seconds: int


def run_pipeline(scenario: Scenario) -> Outcome:
    request = scenario.request
    errors = validate_scheduling_request(request)
    assert not errors, f"{scenario.name}: IV1-IV9 rejected the input: {errors}"

    provider = scenario.provider()
    result = schedule(request, provider)

    validation = validate_schedule(request, result, scenario.provider())
    assert validation.valid, (
        f"{scenario.name}: independent validator rejected the optimizer's schedule: "
        f"{[(v.code.value, str(v.trip_id), v.message) for v in validation.violations]}"
    )

    explanation = explain_result(request, result, scenario.provider())
    reason_codes = {
        e.trip_id: frozenset(r.code for r in e.reasons) for e in explanation.exception_explanations
    }
    total_lateness = 0
    for assignment_explanation in explanation.assignment_explanations:
        for fact in assignment_explanation.facts:
            if fact.code is ScheduledFactCode.APPOINTMENT_LATENESS:
                assert fact.lateness_seconds is not None and fact.lateness_seconds >= 0
                total_lateness += fact.lateness_seconds

    input_fp = compute_input_fingerprint(request)
    proposal_fp = compute_proposal_fingerprint(input_fp, result)
    return Outcome(result, validation, explanation, proposal_fp, reason_codes, total_lateness)


def check_accounting(scenario: Scenario, outcome: Outcome) -> None:
    """Every input trip appears exactly once: as an assignment or as a structured exception with
    at least one reason; no duplicate assignment; every unscheduled trip is explained."""
    request = scenario.request
    scheduled = [a.trip_id for a in outcome.result.assignments]
    unscheduled = [e.trip_id for e in outcome.result.exceptions]
    assert len(set(scheduled)) == len(scheduled), f"{scenario.name}: duplicate assignment"
    assert set(scheduled).isdisjoint(unscheduled), f"{scenario.name}: trip both scheduled and not"
    assert set(scheduled) | set(unscheduled) == {t.trip_id for t in request.trips}, (
        f"{scenario.name}: trips missing from the result"
    )
    for exception in outcome.result.exceptions:
        assert exception.violated_constraints, f"{scenario.name}: empty exception"
        for violation in exception.violated_constraints:
            assert violation.message, f"{scenario.name}: empty violation message"
    for trip_id in unscheduled:
        assert trip_id in outcome.reason_codes and outcome.reason_codes[trip_id], (
            f"{scenario.name}: unscheduled trip {trip_id!r} has no explanation reason"
        )
    for assignment in outcome.result.assignments:
        assert assignment.scheduled_dropoff_time >= assignment.scheduled_pickup_time


def check_expectations(scenario: Scenario, outcome: Outcome) -> None:
    expect = scenario.expect
    scheduled = frozenset(a.trip_id for a in outcome.result.assignments)
    unscheduled = frozenset(e.trip_id for e in outcome.result.exceptions)
    if expect.scheduled is not None:
        assert scheduled == expect.scheduled, (
            f"{scenario.name}: scheduled {sorted(scheduled)} != expected "
            f"{sorted(expect.scheduled)}; reasons={outcome.reason_codes}"
        )
    if expect.unscheduled is not None:
        assert unscheduled == expect.unscheduled, (
            f"{scenario.name}: unscheduled {sorted(unscheduled)} != expected "
            f"{sorted(expect.unscheduled)}"
        )
    if expect.min_scheduled is not None:
        assert len(scheduled) >= expect.min_scheduled, (
            f"{scenario.name}: {len(scheduled)} scheduled < min {expect.min_scheduled}; "
            f"reasons={outcome.reason_codes}"
        )
    if expect.max_scheduled is not None:
        assert len(scheduled) <= expect.max_scheduled, (
            f"{scenario.name}: {len(scheduled)} scheduled > max {expect.max_scheduled}"
        )
    for trip_id, required in expect.reason_codes.items():
        actual = outcome.reason_codes.get(trip_id, frozenset())
        assert required <= actual, (
            f"{scenario.name}: trip {trip_id!r} reasons {sorted(c.value for c in actual)} "
            f"lack required {sorted(c.value for c in required)}"
        )
    for trip_id, forbidden in expect.forbidden_reason_codes.items():
        actual = outcome.reason_codes.get(trip_id, frozenset())
        assert not (forbidden & actual), (
            f"{scenario.name}: trip {trip_id!r} carries forbidden reasons "
            f"{sorted(c.value for c in forbidden & actual)}"
        )
    for trip_id in unscheduled:
        actual = outcome.reason_codes.get(trip_id, frozenset())
        assert expect.every_unscheduled_has <= actual, (
            f"{scenario.name}: unscheduled trip {trip_id!r} reasons "
            f"{sorted(c.value for c in actual)} lack "
            f"{sorted(c.value for c in expect.every_unscheduled_has)}"
        )
    if expect.exact_total_lateness_seconds is not None:
        assert outcome.total_lateness_seconds == expect.exact_total_lateness_seconds, (
            f"{scenario.name}: total lateness {outcome.total_lateness_seconds}s != "
            f"{expect.exact_total_lateness_seconds}s"
        )
    if expect.max_total_lateness_seconds is not None:
        assert outcome.total_lateness_seconds <= expect.max_total_lateness_seconds
    for check in scenario.checks:
        check(scenario.request, outcome.result)


def check_determinism(scenario: Scenario, outcome: Outcome) -> None:
    again = run_pipeline(scenario)
    assert again.proposal_fingerprint == outcome.proposal_fingerprint, (
        f"{scenario.name}: two runs of the identical input produced different proposals"
    )


def run_input_validation_scenario(scenario: Scenario) -> None:
    assert scenario.expect.input_invariants is not None
    errors = validate_scheduling_request(scenario.request)
    labels = frozenset(e.invariant for e in errors)
    assert labels == scenario.expect.input_invariants, (
        f"{scenario.name}: IV labels {sorted(labels)} != expected "
        f"{sorted(scenario.expect.input_invariants)}; errors={errors}"
    )
    for error in errors:
        assert error.message


def run_scenario(scenario: Scenario) -> Outcome | None:
    if scenario.expect.input_invariants is not None:
        run_input_validation_scenario(scenario)
        return None
    outcome = run_pipeline(scenario)
    check_accounting(scenario, outcome)
    check_expectations(scenario, outcome)
    check_determinism(scenario, outcome)
    return outcome
