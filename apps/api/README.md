# dispatch-api

Python backend for Dispatch Systems. This package currently contains only
project scaffolding (tooling, structure) — no domain logic yet. See
`../../CLAUDE.md` and `../../docs/ARCHITECTURE.md` for the rules this backend
must follow as it grows.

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
