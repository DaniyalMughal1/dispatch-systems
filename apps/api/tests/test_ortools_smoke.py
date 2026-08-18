"""Verifies OR-Tools is installed and its CP-SAT solver actually runs.

Not a scheduling test — the model below has no domain meaning. It exists only
to catch an OR-Tools install/ABI break (e.g. a Python version it doesn't yet
support) before any real constraint code is written.
"""

from ortools.sat.python import cp_model


def test_cp_sat_solves_trivial_model() -> None:
    model = cp_model.CpModel()
    x = model.new_int_var(0, 10, "x")
    model.add(x == 5)

    solver = cp_model.CpSolver()
    status = solver.solve(model)

    assert status == cp_model.OPTIMAL
    assert solver.value(x) == 5
