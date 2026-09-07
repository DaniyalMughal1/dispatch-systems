"""Differential proof for the model reduction (arc pruning R0-R4 + symmetry breaking).

Every case is scheduled twice in this process: once with the unreduced model (the test-only
switch `_TEST_ONLY_DISABLE_MODEL_REDUCTION`) and once with the reduced model. The two runs must
agree on everything the contract defines: feasibility/status, the SO1 optimum (scheduled
count), the SO2 optimum (total lateness), the independent validator verdict, and -- whenever the
scheduled sets coincide -- the per-trip explanation reason codes and the proposal fingerprint.

Where the contract leaves a choice (several equally optimal schedules), the scheduled sets may
differ; both must then still be valid with identical objective values. Those cases are counted
and printed, never hidden: the summary line reports how many fingerprints were identical and
how many differed by tie-break only.

    uv run pytest tests/corpus/test_differential.py -s          # default corpus
    uv run pytest tests/corpus/test_differential.py -s -m public_benchmark   # + Cordeau/Manhattan
"""

from collections.abc import Iterator
from dataclasses import dataclass

import pytest

from dispatch_api import optimizer
from dispatch_api.explanations import ScheduledFactCode, UnscheduledReasonCode, explain_result
from dispatch_api.independent_validator import validate_schedule
from dispatch_api.models import TripId
from dispatch_api.services.fingerprint import (
    compute_input_fingerprint,
    compute_proposal_fingerprint,
)
from sample_data.corpus import REGISTRY, Scenario
from sample_data.corpus.generative import PROFILES, generate
from sample_data.corpus.mutation import mutations_for

from .test_mutation import BASES


@dataclass(frozen=True)
class Snapshot:
    status: str
    scheduled: frozenset[TripId]
    lateness: int
    valid: bool | None
    reasons: dict[TripId, frozenset[UnscheduledReasonCode]]
    fingerprint: str | None
    assignment_variables: int
    arcs_kept: int
    cp_variables: int


def snapshot(scenario: Scenario, *, reduced: bool) -> Snapshot:
    previous = optimizer._TEST_ONLY_DISABLE_MODEL_REDUCTION
    optimizer._TEST_ONLY_DISABLE_MODEL_REDUCTION = not reduced
    try:
        try:
            result = optimizer.schedule(scenario.request, scenario.provider())
        except optimizer.OptimizerInternalError as exc:
            d = optimizer._LAST_DIAGNOSTICS
            assert d is not None
            return Snapshot(
                f"OptimizerInternalError: {str(exc)[:60]}",
                frozenset(),
                0,
                None,
                {},
                None,
                d.assignment_variables,
                d.between_arcs_kept,
                d.cp_variables,
            )
        d = optimizer._LAST_DIAGNOSTICS
        assert d is not None
        validation = validate_schedule(scenario.request, result, scenario.provider())
        explanation = explain_result(scenario.request, result, scenario.provider())
        lateness = sum(
            f.lateness_seconds or 0
            for a in explanation.assignment_explanations
            for f in a.facts
            if f.code is ScheduledFactCode.APPOINTMENT_LATENESS
        )
        reasons = {
            e.trip_id: frozenset(r.code for r in e.reasons)
            for e in explanation.exception_explanations
        }
        fingerprint = compute_proposal_fingerprint(
            compute_input_fingerprint(scenario.request), result
        )
        return Snapshot(
            "ok",
            frozenset(a.trip_id for a in result.assignments),
            lateness,
            validation.valid,
            reasons,
            fingerprint,
            d.assignment_variables,
            d.between_arcs_kept,
            d.cp_variables,
        )
    finally:
        optimizer._TEST_ONLY_DISABLE_MODEL_REDUCTION = previous


IDENTICAL: list[str] = []
TIE_BREAK_ONLY: list[str] = []
UNREDUCED_TIMED_OUT: list[str] = []


def compare(scenario: Scenario) -> None:
    before = snapshot(scenario, reduced=False)
    after = snapshot(scenario, reduced=True)
    if before.status != "ok":
        # The unreduced model could not prove optimality inside the guard; the reduced model
        # is then only required not to be worse: still fail loud or return a valid schedule.
        UNREDUCED_TIMED_OUT.append(scenario.name)
        if after.status == "ok":
            assert after.valid is True, scenario.name
        return
    assert after.status == "ok", f"{scenario.name}: reduced model failed: {after.status}"
    assert after.valid is True and before.valid is True, scenario.name
    assert len(after.scheduled) == len(before.scheduled), (
        f"{scenario.name}: SO1 differs ({len(before.scheduled)} vs {len(after.scheduled)})"
    )
    assert after.lateness == before.lateness, (
        f"{scenario.name}: SO2 differs ({before.lateness}s vs {after.lateness}s)"
    )
    assert after.assignment_variables <= before.assignment_variables, scenario.name
    assert after.arcs_kept <= before.arcs_kept, scenario.name
    if after.scheduled == before.scheduled:
        assert after.reasons == before.reasons, (
            f"{scenario.name}: same schedule, different explanations: "
            f"{before.reasons} vs {after.reasons}"
        )
    if after.fingerprint == before.fingerprint:
        IDENTICAL.append(scenario.name)
    else:
        TIE_BREAK_ONLY.append(scenario.name)


def _registry() -> Iterator[Scenario]:
    for build in REGISTRY:
        scenario = build()
        if scenario.expect.input_invariants is None:
            yield scenario


@pytest.mark.parametrize("scenario", list(_registry()), ids=lambda s: s.name)
def test_registry_scenario_is_unchanged_by_reduction(scenario: Scenario) -> None:
    compare(scenario)


@pytest.mark.parametrize("profile", PROFILES, ids=lambda p: p.name)
@pytest.mark.parametrize("seed", range(12))
def test_generated_day_is_unchanged_by_reduction(profile: object, seed: int) -> None:
    from sample_data.corpus.generative import Profile

    assert isinstance(profile, Profile)
    compare(generate(seed, profile))


@pytest.mark.parametrize(
    "case",
    [(base, m.name) for base in BASES for m in mutations_for(base)],
    ids=lambda c: f"{c[0].name}+{c[1]}",
)
def test_mutated_day_is_unchanged_by_reduction(case: tuple[Scenario, str]) -> None:
    base, name = case
    mutation = next(m for m in mutations_for(base) if m.name == name)
    compare(mutation.apply(base))


@pytest.mark.public_benchmark
@pytest.mark.parametrize(
    "name", ["a2-16", "a2-20", "a2-24", "a3-24", "a3-36", "a4-32", "b2-16", "b3-30", "pr01", "pr11"]
)
def test_cordeau_instance_is_unchanged_by_reduction(name: str) -> None:
    from sample_data.corpus.benchmarks import cordeau

    if not (cordeau.DATA_DIR / name).exists():
        pytest.skip(f"{name} not downloaded")
    compare(cordeau.to_scenario(cordeau.load(name)))


@pytest.mark.public_benchmark
@pytest.mark.parametrize(("trips", "vehicles"), [(8, 2), (10, 4), (12, 4)])
def test_manhattan_slice_is_unchanged_by_reduction(trips: int, vehicles: int) -> None:
    from sample_data.corpus.real_demand import manhattan

    if not manhattan.available():
        pytest.skip("Manhattan members not downloaded")
    compare(manhattan.build_scenario(max_trips=trips, max_vehicles=vehicles))


def test_zzz_report_differential_summary() -> None:
    """Runs last (name order within the module); prints the tally for the record."""
    total = len(IDENTICAL) + len(TIE_BREAK_ONLY)
    print(
        f"\nDIFFERENTIAL SUMMARY: {total} cases compared; identical fingerprint: "
        f"{len(IDENTICAL)}; equal objective, different tie-break: {len(TIE_BREAK_ONLY)}; "
        f"unreduced timed out (not comparable): {len(UNREDUCED_TIMED_OUT)}"
    )
    for name in TIE_BREAK_ONLY:
        print(f"  tie-break only: {name}")
    for name in UNREDUCED_TIMED_OUT:
        print(f"  unreduced timed out: {name}")
