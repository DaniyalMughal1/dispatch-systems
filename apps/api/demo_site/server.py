"""Live demo solver for dispatchs.ca: one bounded, public, read-only endpoint.

    PYTHONPATH=. uv run uvicorn demo_site.server:app --port 8787

It accepts only edits to the built-in synthetic Toronto day: up to three of the engine's typed
overrides, or one of the predefined late bookings. It never accepts coordinates, free text or a
whole request. It solves through `dispatch_api.services.simulate_schedule` (the same pipeline as the
precomputed site data), compares against the baseline with `compare_proposals`, and returns the
same JSON contract the static site reads.

Isolation from the product: no database, no credentials, no Google Routes provider, no routing
snapshots. Travel times are the recorded OSRM matrix in demo_site/data/.

Workload controls (all in-process, configurable by environment variable):
* DEMO_MAX_CONCURRENT solves at once (default 1; the diagnostics read is process-global, so keep 1
  per process and scale with processes or instances),
* a queue wait of DEMO_QUEUE_SECONDS before answering 503 BUSY,
* a per-client token bucket (DEMO_RATE_BURST requests, refilling one every DEMO_RATE_SECONDS),
* request bodies over 8 KB rejected before parsing,
* an LRU cache keyed by the derived request's input fingerprint (results are deterministic).
A client that disconnects does not stop a running solve (CP-SAT cannot be interrupted from
Python here); the result is cached for the next identical request.
"""

import asyncio
import os
import time
from collections import OrderedDict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, Literal

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from dispatch_api.models import SchedulingRequest
from dispatch_api.overrides import apply_manual_overrides
from dispatch_api.services import (
    InvalidScheduleCommandError,
    ScheduleGenerationFailedError,
    compute_input_fingerprint,
)

from .build import git_commit
from .codec import encode_trip
from .export import SolveRun, compare, proposal_json, solve
from .record import load_geometry, load_matrix, load_stops
from .scenario import late_booking_trips, toronto_day
from .travel import MatrixTravelTimeProvider
from .whatifs import decode_change, encode_change

MAX_BODY_BYTES = 8 * 1024
MAX_CHANGES = 3


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass
class _Bucket:
    tokens: float
    updated: float


class RateLimiter:
    def __init__(self, burst: float, refill_seconds: float) -> None:
        self.burst = burst
        self.refill_seconds = refill_seconds
        self._buckets: dict[str, _Bucket] = {}

    def take(self, key: str) -> float | None:
        """Consume one token; return None if allowed, else seconds until the next token."""
        now = time.monotonic()
        bucket = self._buckets.get(key) or _Bucket(self.burst, now)
        bucket.tokens = min(
            self.burst, bucket.tokens + (now - bucket.updated) / self.refill_seconds
        )
        bucket.updated = now
        self._buckets[key] = bucket
        if len(self._buckets) > 10_000:  # bound memory: forget the oldest clients
            for stale in list(self._buckets)[:1000]:
                del self._buckets[stale]
        if bucket.tokens >= 1:
            bucket.tokens -= 1
            return None
        return (1 - bucket.tokens) * self.refill_seconds


class SolveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario: Literal["toronto-day"]
    changes: list[dict[str, Any]] = Field(default_factory=list, max_length=MAX_CHANGES)
    new_trip: str | None = None


def _error(
    status: int, code: str, message: str, headers: dict[str, str] | None = None
) -> JSONResponse:
    return JSONResponse(
        {"error": {"code": code, "message": message}}, status_code=status, headers=headers
    )


class DemoSolver:
    def __init__(self) -> None:
        stops = load_stops()
        self.stops = {s.stop_id: s for s in stops}
        self.matrix = load_matrix()
        self.geometry = load_geometry()
        self.provider = MatrixTravelTimeProvider(self.matrix, stops)
        self.day = toronto_day(self.stops, self.matrix)
        self.late = late_booking_trips(self.stops, self.matrix)
        self.baseline: SolveRun = solve(self.day.request, self.provider)
        self.commit = git_commit()
        self.cache: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self.cache_size = int(_env_float("DEMO_CACHE_SIZE", 256))

    def derive(
        self, body: SolveBody
    ) -> tuple[SchedulingRequest, list[dict[str, Any]], list[dict[str, Any]]]:
        if body.new_trip is not None:
            if body.changes:
                raise ValueError("send either changes or new_trip, not both")
            trip = self.late.get(body.new_trip)
            if trip is None:
                raise ValueError("unknown new_trip")
            base = self.day.request
            derived = SchedulingRequest(
                operating_day=base.operating_day,
                operating_day_timezone=base.operating_day_timezone,
                trips=[*base.trips, trip],
                vehicles=list(base.vehicles),
                drivers=list(base.drivers),
                pairings=list(base.pairings),
                vehicle_type_compatibility={
                    k: set(v) for k, v in base.vehicle_type_compatibility.items()
                },
            )
            return derived, [], []
        if not body.changes:
            raise ValueError("no change requested")
        changes = tuple(decode_change(c, self.day.request) for c in body.changes)
        applied = apply_manual_overrides(self.day.request, changes)
        if applied.derived_request is None:
            raise ValueError("; ".join(e.message for e in applied.structural_errors))
        return (
            applied.derived_request,
            [encode_change(c) for c in changes],
            [f.__dict__ for f in applied.change_facts],
        )

    def run(self, body: SolveBody) -> dict[str, Any]:
        derived, changes, facts = self.derive(body)
        key = compute_input_fingerprint(derived)
        cached = self.cache.get(key)
        if cached is not None:
            self.cache.move_to_end(key)
            return {**cached, "cache": "hit"}
        run = solve(derived, self.provider)
        response, legs = proposal_json(
            run, self.provider, proposal_id=f"live-{key[:12]}", source="live"
        )
        new_trip = self.late.get(body.new_trip) if body.new_trip else None
        stop_id_of = {(s.lat, s.lng): s.stop_id for s in self.stops.values()}
        response["what_if"] = {
            "id": f"live-{key[:12]}",
            "operation": "new_request" if new_trip else str(changes[0]["type"]),
            "title": "",
            "detail": "",
            "changes": changes,
            "new_trip": None if new_trip is None else encode_trip(new_trip, stop_id_of),
            "change_facts": facts,
        }
        response["comparison"] = compare(self.baseline, run)
        response["geometry"] = {
            leg: self.geometry[leg] for leg in sorted(legs) if leg in self.geometry
        }
        response["engine_commit"] = self.commit
        self.cache[key] = response
        if len(self.cache) > self.cache_size:
            self.cache.popitem(last=False)
        return {**response, "cache": "miss"}


def create_app() -> FastAPI:
    state: dict[str, DemoSolver] = {}

    def solver() -> DemoSolver:
        if "solver" not in state:
            state["solver"] = DemoSolver()
        return state["solver"]

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await run_in_threadpool(solver)  # solve the baseline once before taking traffic
        yield

    app = FastAPI(
        lifespan=lifespan,
        title="Dispatch Systems demo solver",
        description="Bounded live what-if solving over the synthetic Toronto day. Read-only.",
        version="1",
        docs_url="/docs",
        redoc_url=None,
    )
    origins = [
        o.strip()
        for o in os.environ.get("DEMO_ALLOWED_ORIGINS", "http://localhost:3000").split(",")
        if o.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET", "POST"],
        allow_headers=["content-type"],
        expose_headers=["retry-after"],
        max_age=600,
    )
    limiter = RateLimiter(_env_float("DEMO_RATE_BURST", 6), _env_float("DEMO_RATE_SECONDS", 20))
    semaphore = asyncio.Semaphore(int(_env_float("DEMO_MAX_CONCURRENT", 1)))
    queue_seconds = _env_float("DEMO_QUEUE_SECONDS", 15)
    trust_proxy = os.environ.get("DEMO_TRUST_PROXY") == "1"

    @app.get("/healthz")
    async def healthz() -> dict[str, Any]:
        s = solver()
        return {
            "status": "ok",
            "engine_commit": s.commit,
            "travel": s.provider.describe().__dict__,
            "limits": {"max_changes": MAX_CHANGES, "max_body_bytes": MAX_BODY_BYTES},
        }

    @app.post("/v1/demo/solve")
    async def solve_endpoint(request: Request) -> JSONResponse:
        length = int(request.headers.get("content-length") or 0)
        if length > MAX_BODY_BYTES:
            return _error(413, "TOO_LARGE", "Request body too large.")
        raw = await request.body()
        if len(raw) > MAX_BODY_BYTES:
            return _error(413, "TOO_LARGE", "Request body too large.")
        client = request.client.host if request.client else "unknown"
        if trust_proxy:
            client = (request.headers.get("x-forwarded-for") or client).split(",")[0].strip()
        wait = limiter.take(client)
        if wait is not None:
            return _error(
                429,
                "RATE_LIMITED",
                "Too many solves from this address.",
                {"retry-after": str(int(wait) + 1)},
            )
        try:
            body = SolveBody.model_validate_json(raw)
        except ValueError as exc:
            return _error(422, "INVALID_REQUEST", str(exc).splitlines()[0])
        try:
            await asyncio.wait_for(semaphore.acquire(), timeout=queue_seconds)
        except TimeoutError:
            return _error(
                503, "BUSY", "The live solver is busy. Try again shortly.", {"retry-after": "10"}
            )
        try:
            result = await run_in_threadpool(solver().run, body)
        except ValueError as exc:
            return _error(422, "INVALID_CHANGE", str(exc))
        except InvalidScheduleCommandError as exc:
            return _error(
                422,
                "INVALID_INPUT",
                f"The edited day fails input validation ({len(exc.errors)} errors).",
            )
        except ScheduleGenerationFailedError:
            return _error(
                422,
                "NOT_PROVEN",
                "The solver could not prove an optimal plan for this edit within its 30 s guard, "
                "so it returns none.",
            )
        finally:
            semaphore.release()
        return JSONResponse(result)

    return app


app = create_app()
