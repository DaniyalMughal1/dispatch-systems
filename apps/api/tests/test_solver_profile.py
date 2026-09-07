"""Structural solver-profile selection (docs/STRESS_TEST_MATRIX.md section 11).

Two explicit CP-SAT parameter profiles exist, STANDARD_EXACT and DENSE_EXACT. Which one a
request gets is a pure function of the reduced model's arc structure (the share of candidate
pairs that stay order-feasible in both directions), never of elapsed time, a first attempt, or
partial solution quality. Both are exact under identical HC1-HC13 / SO1 / SO2 semantics. These
tests pin the selection boundary, that every parameter the product relies on is set explicitly
for either profile, and that the two profiles agree on every objective value.
"""

from collections.abc import Iterator

import pytest
from ortools.sat.python import cp_model

from dispatch_api import optimizer
from dispatch_api.independent_validator import validate_schedule
from dispatch_api.models import SchedulingRequest
from dispatch_api.travel import TravelTimeProvider
from sample_data.corpus.builders import Fleet, Plane, at, instant_window, request, trip, window

_ε = 1e-9


class _RecordedParameters:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []


@pytest.fixture
def recorded(monkeypatch: pytest.MonkeyPatch) -> Iterator[_RecordedParameters]:
    """Records the CP-SAT parameters actually in force at every solve() call."""
    sink = _RecordedParameters()

    class RecordingSolver(cp_model.CpSolver):
        def solve(
            self,
            model: cp_model.CpModel,
            solution_callback: cp_model.CpSolverSolutionCallback | None = None,
        ) -> cp_model.CpSolverStatus:
            p = self.parameters
            sink.calls.append(
                {
                    "linearization_level": p.linearization_level,
                    "num_search_workers": p.num_search_workers,
                    "random_seed": p.random_seed,
                    "max_time_in_seconds": p.max_time_in_seconds,
                }
            )
            return super().solve(model, solution_callback)

    monkeypatch.setattr("dispatch_api.optimizer.cp_model.CpSolver", RecordingSolver)
    yield sink


def _ordered_day() -> tuple[SchedulingRequest, TravelTimeProvider]:
    """Three trips whose pinned pickups are an hour apart on one pairing: only one route order
    is time-feasible, so no candidate pair is mutually order-feasible (ratio 0.0)."""
    plane = Plane()
    fleet = Fleet()
    fleet.add("a", plane.loc(0, 0, "depot"))
    trips = [
        trip(f"t{i}", plane.loc(i, 0, f"p{i}"), plane.loc(i, 1, f"d{i}"), instant_window(at(8 + i)))
        for i in range(3)
    ]
    return request(trips, fleet), plane.provider()


def _same_window_day() -> tuple[SchedulingRequest, TravelTimeProvider]:
    """Three short trips sharing one wide window on one pairing: every pair can be served in
    either order (ratio 1.0)."""
    plane = Plane()
    fleet = Fleet()
    fleet.add("a", plane.loc(0, 0, "depot"))
    shared = window(at(8), at(10))
    trips = [
        trip(f"t{i}", plane.loc(i, 0, f"p{i}"), plane.loc(i, 0.5, f"d{i}"), shared)
        for i in range(3)
    ]
    return request(trips, fleet), plane.provider()


def _diag(req: SchedulingRequest, provider: TravelTimeProvider) -> optimizer.SolveDiagnostics:
    optimizer.schedule(req, provider)
    d = optimizer._LAST_DIAGNOSTICS
    assert d is not None
    return d


# --- the selection function itself, pinned from both sides of the threshold ---------------


def test_selection_boundary_is_the_documented_threshold() -> None:
    t = optimizer.DENSE_MUTUAL_PAIR_RATIO_THRESHOLD
    assert optimizer.select_solver_profile(0.0) is optimizer.STANDARD_EXACT
    assert optimizer.select_solver_profile(t - _ε) is optimizer.STANDARD_EXACT
    assert optimizer.select_solver_profile(t) is optimizer.DENSE_EXACT
    assert optimizer.select_solver_profile(1.0) is optimizer.DENSE_EXACT


def test_threshold_sits_inside_the_measured_gap() -> None:
    """The 2026-09-06 ladder: highest ratio of any case DENSE_EXACT slows (Cordeau pr02) and
    lowest ratio of any case it rescues or is neutral on (synthetic dense 20/4). A threshold
    outside this gap would misclassify a measured case."""
    assert 0.0463 < optimizer.DENSE_MUTUAL_PAIR_RATIO_THRESHOLD < 0.137


def test_profiles_are_explicit_single_worker_and_distinct() -> None:
    for profile in (optimizer.STANDARD_EXACT, optimizer.DENSE_EXACT):
        assert profile.num_search_workers == 1
    assert optimizer.STANDARD_EXACT.linearization_level == 1
    assert optimizer.DENSE_EXACT.linearization_level == 2
    assert optimizer.STANDARD_EXACT.name != optimizer.DENSE_EXACT.name


# --- what a real request gets, and that every parameter is set explicitly -----------------


def test_ordered_windows_select_standard_exact(recorded: _RecordedParameters) -> None:
    req, provider = _ordered_day()
    d = _diag(req, provider)
    assert d.mutual_pair_ratio == 0.0
    assert d.solver_profile == "STANDARD_EXACT"
    assert len(recorded.calls) == 2  # phase A and phase B
    for call in recorded.calls:
        assert call == {
            "linearization_level": 1,
            "num_search_workers": 1,
            "random_seed": optimizer.OPTIMIZER_RANDOM_SEED,
            "max_time_in_seconds": optimizer.MAX_SOLVE_SECONDS,
        }


def test_same_window_trips_select_dense_exact(recorded: _RecordedParameters) -> None:
    req, provider = _same_window_day()
    d = _diag(req, provider)
    assert d.mutual_pair_ratio == 1.0
    assert d.solver_profile == "DENSE_EXACT"
    assert len(recorded.calls) == 2
    for call in recorded.calls:
        assert call == {
            "linearization_level": 2,
            "num_search_workers": 1,
            "random_seed": optimizer.OPTIMIZER_RANDOM_SEED,
            "max_time_in_seconds": optimizer.MAX_SOLVE_SECONDS,
        }


def test_single_candidate_has_no_pairs_and_selects_standard_exact() -> None:
    plane = Plane()
    fleet = Fleet()
    fleet.add("a", plane.loc(0, 0, "depot"))
    req = request([trip("t", plane.loc(1, 0), plane.loc(1, 1), instant_window(at(8)))], fleet)
    d = _diag(req, plane.provider())
    assert d.mutual_pair_ratio == 0.0
    assert d.solver_profile == "STANDARD_EXACT"


def test_selection_does_not_depend_on_the_time_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    """The profile is chosen from the problem's structure before solving; the guard, and by
    extension anything about elapsed time, plays no part."""
    req, provider = _same_window_day()
    with_default = _diag(req, provider)
    monkeypatch.setattr(optimizer, "_TEST_ONLY_MAX_SOLVE_SECONDS_OVERRIDE", 5.0)
    with_override = _diag(req, provider)
    assert with_default.solver_profile == with_override.solver_profile == "DENSE_EXACT"
    assert with_default.mutual_pair_ratio == with_override.mutual_pair_ratio


def test_same_request_always_gets_the_same_profile_and_result() -> None:
    req, provider = _same_window_day()
    first = optimizer.schedule(req, provider)
    first_profile = _diag(req, provider).solver_profile
    second = optimizer.schedule(req, provider)
    d = optimizer._LAST_DIAGNOSTICS
    assert d is not None and d.solver_profile == first_profile
    assert first == second


# --- both profiles are exact and agree on every objective value ---------------------------


@pytest.mark.parametrize("build", [_ordered_day, _same_window_day], ids=["ordered", "dense"])
def test_both_profiles_agree_on_so1_so2_and_validity(
    build: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    req, provider = build()  # type: ignore[operator]
    outcomes = []
    for profile in (optimizer.STANDARD_EXACT, optimizer.DENSE_EXACT):
        monkeypatch.setattr(optimizer, "select_solver_profile", lambda _r, p=profile: p)
        result = optimizer.schedule(req, provider)
        d = optimizer._LAST_DIAGNOSTICS
        assert d is not None and d.solver_profile == profile.name
        assert d.phase_a_status == "OPTIMAL" and d.phase_b_status == "OPTIMAL"
        assert validate_schedule(req, result, provider).valid
        outcomes.append((len(result.assignments), d.phase_b_objective))
    assert outcomes[0] == outcomes[1]
