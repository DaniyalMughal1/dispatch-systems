# dispatch-api

Python backend for Dispatch Systems. This package provides the typed
scheduling domain model (`dispatch_api/models.py`), input validation for
`SchedulingRequest` (`dispatch_api/validation.py`, IV1-IV9 plus
identifier-uniqueness checks), the hard-constraint layer
(`dispatch_api/travel.py`'s `TravelTimeProvider`, `dispatch_api/constraints.py`'s
HC1-HC13 real logic and `evaluate_pairing_sequence`), and the deterministic
CP-SAT scheduler (`dispatch_api/optimizer.py`). The optimizer maximizes scheduled-trip count
(SO1), then fixes that optimum and minimizes appointment lateness (SO2), and independently
rechecks solved sequences against the constraint evaluator. No HTTP API, database, frontend,
connector, application-service layer, or agent/MCP interface exists yet. See `../../CLAUDE.md` and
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
