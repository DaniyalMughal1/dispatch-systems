# dispatch-api

Python backend for Dispatch Systems. This package provides the typed
scheduling domain model (`dispatch_api/models.py`), input validation for
`SchedulingRequest` (`dispatch_api/validation.py`, IV1-IV9 plus
identifier-uniqueness checks), and the hard-constraint layer's interfaces
(`dispatch_api/travel.py`'s `TravelTimeProvider`, `dispatch_api/constraints.py`'s
HC1-HC13 function signatures). HC1-HC13 logic itself is not yet implemented
(stub bodies raise `NotImplementedError`), and no CP-SAT solver, API,
database, or frontend exist yet. See `../../CLAUDE.md` and
`../../docs/ARCHITECTURE.md` for the rules this backend must follow as it
grows.

## Setup

```bash
uv sync
```

## Commands

```bash
uv run ruff format .      # format
uv run ruff check .       # lint
uv run mypy src            # type check
uv run pytest              # test
```

## Tooling choices

- **uv** — package manager, virtualenv, and lockfile (`uv.lock`).
- **ruff** — formatting and linting (replaces Black/isort/Flake8).
- **mypy** (strict) — static type checking.
- **pytest** — test runner.
- **ortools** — Google OR-Tools, for the deterministic scheduling/optimization
  module required by `CLAUDE.md` (`tests/test_ortools_smoke.py` verifies the
  CP-SAT solver actually runs — it is not a scheduling test).
