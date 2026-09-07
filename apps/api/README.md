# dispatch-api

Python backend for Dispatch Systems. This package provides the typed
scheduling domain model (`dispatch_api/models.py`), input validation for
`SchedulingRequest` (`dispatch_api/validation.py`, IV1-IV9 plus
identifier-uniqueness checks), the hard-constraint layer
(`dispatch_api/travel.py`'s `TravelTimeProvider`, `dispatch_api/constraints.py`'s
HC1-HC13 real logic and `evaluate_pairing_sequence`), and the deterministic
CP-SAT scheduler (`dispatch_api/optimizer.py`). The optimizer maximizes scheduled-trip count
(SO1), then fixes that optimum and minimizes appointment lateness (SO2), and independently
rechecks solved sequences against the constraint evaluator. On top of that core sit the
independent validator (`dispatch_api/independent_validator.py`), deterministic explanations
(`dispatch_api/explanations.py`), typed application services (`dispatch_api/services/`:
generate, simulate, compare, manual overrides, approval, exports), the versioned FastAPI
scheduling API with PostgreSQL/SQLAlchemy/Alembic persistence and audit (`dispatch_api/api/`),
the CSV import connector (`dispatch_api/connectors/csv/`), and the production Google Routes
travel-time provider (`dispatch_api/production_travel/`). No agent/MCP interface, authentication,
or write-back exists. See `../../CLAUDE.md`, `../../docs/ARCHITECTURE.md`, and
`../../docs/BUILD_PLAN.md` for the rules and the current stage.

## Setup

```bash
uv sync
```

## Commands

```bash
uv run ruff format .      # format
uv run ruff check .       # lint
uv run mypy                # type check (src, tests, sample_data, shadow_pilot)
uv run pytest              # test (default tier; `-m benchmark`, `-m live_db`, `-m live_provider` opt in)
```

## API credentials (organization isolation)

Every `/v1/*` request needs `Authorization: Bearer <token>`; `/healthz` does not
(`docs/specs/access-control.md`). Tokens are bound to one organization and one actor label and
are stored as a SHA-256 hash only. Create one (the token is printed exactly once):

```bash
uv run python scripts/bootstrap_api_credential.py --organization-name acme-transit --actor-id pilot-operator-ui
uv run python scripts/bootstrap_api_credential.py --organization-name legacy-development --actor-id legacy-reader
```

The second form makes history persisted before access control readable: migration `0006`
assigned every earlier row to the `legacy-development` organization and created no credential
for it. Revoke a credential by setting its `disabled_at`. Give the operator UI its token through
the Next.js server's `DISPATCH_API_BEARER_TOKEN` (`apps/web/.env.example`), never through the
browser. `DISPATCH_DATABASE_URL` selects the database for the API, the scripts, and Alembic.

## Shadow-pilot runner

One command runs an operating day through the real product path in-process (CSV import ->
generate -> persistence/audit -> independent validation -> explanations -> metrics -> optional
explicit approval + export -> reproducibility checks) and writes a report:

```bash
uv run python -m shadow_pilot --dataset shadow --out ./shadow-runs/shadow --fresh-process
uv run python -m shadow_pilot --csv-dir ./operator-day --out ./shadow-runs/day-1 --provider google
```

See `../../docs/SHADOW_PILOT.md` for options, outputs, the live Google Routes procedure, and the
operator data request.

## Troubleshooting

- `ModuleNotFoundError: No module named 'dispatch_api'` from pytest or the runner although
  `uv sync` succeeded: on macOS the venv can carry the `hidden` flag, and Python 3.12.14 skips
  hidden `.pth` files. Run `chflags -R nohidden .venv` and retry.

## Tooling choices

- **uv** — package manager, virtualenv, and lockfile (`uv.lock`).
- **ruff** — formatting and linting (replaces Black/isort/Flake8).
- **mypy** (strict) — static type checking.
- **pytest** — test runner.
- **ortools** — Google OR-Tools, for the deterministic scheduling/optimization
  module required by `CLAUDE.md` (`tests/test_ortools_smoke.py` verifies the
  CP-SAT solver actually runs — it is not a scheduling test).
