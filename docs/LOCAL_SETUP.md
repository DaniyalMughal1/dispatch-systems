# Dispatch Systems — Local Setup

How to run the API and the operator workspace on one machine. The root
[README](../README.md#quickstart) has the short version; this page has the details. For the
no-key command-line demo, see [SHADOW_PILOT.md](SHADOW_PILOT.md).

Tested on macOS with Python 3.12.14 (managed by uv 0.12), Node.js 24.16, and pnpm 11.24.
`docker-compose.yml` at the repository root is an empty placeholder; there is no container setup.

## 1. API (`apps/api`)

```bash
cd apps/api
uv sync
```

**Database.** `DISPATCH_DATABASE_URL` selects the database for the API, Alembic, and the helper
scripts. Unset, all three use SQLite at `apps/api/dispatch_api.db` (relative to the directory you
run them from, so run them from `apps/api`). For PostgreSQL, set a SQLAlchemy URL using the
installed psycopg driver, for example `postgresql+psycopg://user:password@localhost:5432/dispatch`.
Schema changes come only from Alembic migrations:

```bash
uv run alembic upgrade head
```

**Credential.** Every `/v1/*` request needs `Authorization: Bearer <token>`. Create a credential
for the workspace; the JSON output includes `token`, printed this one time only (only its hash is
stored):

```bash
uv run python scripts/bootstrap_api_credential.py --organization-name demo --actor-id pilot-operator-ui
```

Credentials belong to one organization, and every read and write is scoped to it. Revoke one by
setting its `disabled_at`. See [apps/api/README.md](../apps/api/README.md) for reading history
created before access control existed.

**Travel times.** The API server always builds the Google Routes provider and never falls back to
estimated or invented travel times. Generate, simulate, and override calls need the key in the
shell that starts the server. Requests are billable.

```bash
export DISPATCH_GOOGLE_ROUTES_API_KEY=...   # shell only; never commit it
uv run uvicorn dispatch_api.api:create_app --factory --port 8000
```

`GET http://localhost:8000/healthz` returns `{"status":"ok"}` without a credential.

## 2. Operator workspace (`apps/web`)

```bash
cd apps/web
pnpm install
cp .env.example .env.local
```

Set two server-side variables in `.env.local`:

| Variable | Value |
|---|---|
| `BACKEND_URL` | Where the API listens, `http://localhost:8000` by default |
| `DISPATCH_API_BEARER_TOKEN` | The token from the bootstrap step |

The browser only calls same-origin `/api/...`; the Next.js server proxies those requests and
attaches the token. Never expose it through a `NEXT_PUBLIC_*` variable or browser storage.

```bash
pnpm dev            # development server on http://localhost:3000
pnpm build && pnpm start   # production build
```

## 3. Sample CSV bundles

All sample data is synthetic. Any of the sample datasets can be written as a CSV bundle for the
workspace's import panel:

```bash
cd apps/api
PYTHONPATH=. uv run python scripts/export_pilot_csv.py /tmp/pilot-csv pilot   # or tiny, normal, shadow, ...
```

The shadow-pilot runner also writes the bundle it imported to `<out>/csv-bundle/`, and
[apps/web/public/demo-data](../apps/web/public/demo-data) holds a three-trip bundle. The column
reference is in [DESIGN_PARTNER_HANDOFF.md](DESIGN_PARTNER_HANDOFF.md#b-data-request).

Times in the workspace are shown in the browser's time zone. The `pilot` dataset's operating day
is declared in UTC, so in another zone its morning trips appear shifted (in Toronto, 07:50 UTC
shows as 2:50 AM).

## 4. Synthetic travel times for local review (development only)

To click through the workspace without a Google key, run the same FastAPI app with the
repository's synthetic `SampleTravelTimeProvider` injected through FastAPI's dependency
override, the mechanism the test suite and the shadow-pilot runner already use. Save this
outside the repository, for example as `/tmp/run_api_synthetic.py`:

```python
import uvicorn

from dispatch_api.api import create_app
from dispatch_api.api.dependencies import get_travel_time_provider
from sample_data.travel import SampleTravelTimeProvider

_provider = SampleTravelTimeProvider()
app = create_app()
app.dependency_overrides[get_travel_time_provider] = lambda: _provider

uvicorn.run(app, host="127.0.0.1", port=8000)
```

Run it from `apps/api` after the migration and credential steps:

```bash
cd apps/api
PYTHONPATH=. uv run python /tmp/run_api_synthetic.py
```

Travel times are straight-line distance at a fixed speed, not roads. Every proposal records this
as `sample-haversine` / `STRAIGHT_LINE` routing, and the workspace shows it. Use it for looking
around and development only, never for real operator data or operational decisions.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `ModuleNotFoundError: No module named 'dispatch_api'` after `uv sync` | macOS set the `hidden` flag on the virtualenv and Python skips hidden `.pth` files. Run `chflags -R nohidden .venv` in `apps/api` and retry. It can come back; repeat as needed. |
| Generate shows "an unexpected error occurred" | Check the API log. `MissingApiKeyError` means `DISPATCH_GOOGLE_ROUTES_API_KEY` was not set in the server's shell. |
| Workspace requests fail with `UI_API_CREDENTIAL_NOT_CONFIGURED` (503) | `DISPATCH_API_BEARER_TOKEN` is missing from `apps/web/.env.local`. Restart `pnpm dev` after editing it. |
| Requests fail with 401 | The token is wrong or disabled, or it was created against a different `DISPATCH_DATABASE_URL` than the server uses. |
| `UNIQUE constraint failed: organizations.name` from `python -m shadow_pilot` | The `--out` folder already holds a previous run's database. Use a new folder. |
| Startup or first requests take minutes on macOS | If the checkout sits in an iCloud-synced folder with storage optimization on, macOS may have evicted files that are downloaded again on first read. Keep the checkout in a folder that is not synced. |

## How the README images were made

Captured on 2026-11-22 from commit `209c735`, using the real workspace and API with the
synthetic travel provider from section 4, a fresh SQLite database, and a production build of
`apps/web`. The input was the `pilot` dataset's CSV bundle. Headless Chromium ran at a
1040 × 760 CSS-pixel viewport at 2× scale, with the browser time zone set to UTC to match the
dataset. The simulated change in the animation sets `pilot-trip-wc-overcapacity`'s wheelchair
passenger count from 3 to 2. Frames were cropped and scaled, the hero image has a fade at its
bottom edge, and each animation frame has a step label added above the screenshot. Nothing inside
the application UI was edited.
