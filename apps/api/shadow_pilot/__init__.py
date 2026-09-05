"""Shadow-pilot runner: one repeatable developer workflow that takes an operating-day CSV bundle
(or a named synthetic sample dataset) through the real product path -- CSV import -> canonical
validation -> schedule generation -> independent validation -> deterministic explanations ->
persistence/audit -> optional explicit approval + export -> metrics -> reproducibility checks --
and writes everything a shadow evaluation needs into one output directory.

It is a developer/evaluation tool, not a product surface. It never calls the optimizer, validator,
or explanation layer directly for the schedule it evaluates: every product step goes through the
real FastAPI application (`dispatch_api.api.create_app`) in-process, so the same routers,
services, persistence, idempotency, and audit paths a dispatcher's browser session exercises are
the ones under test. The only thing it composes itself is infrastructure: which database the app
writes to and which travel-time provider it uses (the SYNTHETIC straight-line
`sample_data.travel.SampleTravelTimeProvider`, clearly labelled as such in every report, or the
real `GoogleRoutesTravelTimeProvider`, which requires `DISPATCH_GOOGLE_ROUTES_API_KEY`).

It never records, prints, or writes the API key; reports carry the provider's name, version, and
routing mode and the env var's NAME only. Approval is never implicit: an export happens only when
the caller passes `approve=True`, which records a real approval row with an explicit note.

Run from apps/api:

    uv run python -m shadow_pilot --dataset pilot --out ./shadow-runs/pilot
    uv run python -m shadow_pilot --csv-dir ./operator-day --out ./shadow-runs/day-1 \\
        --provider google --fresh-process

See docs/SHADOW_PILOT.md for the full runbook and the meaning of every reported number.
"""

import warnings

# fastapi.testclient warns about the httpx-backed starlette TestClient at import time; it is the
# in-process transport this tool deliberately uses, and the warning is not actionable here.
warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient`")

from .report import ShadowPilotReport  # noqa: E402
from .runner import ProviderChoice, ShadowPilotOptions, run_shadow_pilot  # noqa: E402

__all__ = ["ProviderChoice", "ShadowPilotOptions", "ShadowPilotReport", "run_shadow_pilot"]
