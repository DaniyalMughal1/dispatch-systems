# Travel Provider — First Production `TravelTimeProvider` Implementation

## Status

**Approved with corrections (D1-D7, batching, timeout/retry, cache, malformed-response, and
live-test requirements) — see section 17.**

This is the `docs/BUILD_PLAN.md` `travel-provider` stage: "Implement the approved real travel-time
provider behind the existing abstraction, including timeout, unavailable-route, caching, and
provenance behavior." It does not add SO3, does not change HC1-HC13, `evaluate_pairing_sequence`,
SO1/SO2, or any existing public domain model unless a specific, flagged section below is approved.
It does not add application services, an API, persistence, a frontend, agents, MCP, CSV import,
authentication, geocoding, or live re-optimization.

## Goal

Give the optimizer and independent validator real, production-grade travel-time estimates through
the existing `TravelTimeProvider` abstraction, with safe, typed failure handling, a bounded and
predictable cost/latency profile, and zero coupling to a specific mapping vendor anywhere outside
the provider implementation itself.

## 1. Inventory of current travel abstractions/types

**`apps/api/src/dispatch_api/travel.py`** (the entire current contract):

```python
class TravelTimeUnavailableError(Exception):
    def __init__(self, origin: Location, destination: Location, reason: str) -> None: ...

@runtime_checkable
class TravelTimeProvider(Protocol):
    def get_travel_estimate(self, origin: Location, destination: Location) -> TravelEstimate: ...
```

- One method, two `Location` arguments (coordinates only — never addresses), one return type.
  `runtime_checkable` — any object with a matching method satisfies it structurally, no inheritance.
- `TravelTimeUnavailableError` already carries `origin`/`destination`/`reason`. Deliberately raised,
  not returned as `TravelEstimate | None` — per `docs/ARCHITECTURE.md`'s 2026-08-21 decision log
  entry, this shape was chosen specifically so "both a live routing API and a precomputed matrix
  have a coherent 'could not produce an estimate' failure mode" **regardless of which integration
  mechanism is chosen later** — i.e. this stage was already anticipated and the failure contract was
  already designed to accommodate it without changes.

**`apps/api/src/dispatch_api/models.py`**:

```python
@dataclass(frozen=True)
class Location:
    latitude: float
    longitude: float
    label: str | None = None

@dataclass(frozen=True)
class TravelEstimate:
    duration_seconds: int
    distance_meters: int
```

- `Location` already carries only coordinates (+ an optional human label) — never an address string.
  There is no address-to-coordinate resolution anywhere in the domain model.
- `TravelEstimate` carries only `duration_seconds`/`distance_meters` — no origin/destination
  (redundant — the caller already has them, they're the method's own arguments), no departure time,
  no source/provider, no retrieved-at/cache-age, no provenance flag.

**Every current consumer of `TravelEstimate`** (`grep`-verified across `constraints.py`,
`optimizer.py`, `independent_validator.py`, `explanations.py`) reads exactly two fields:
`.duration_seconds` (HC8/9/10/12/13, all of `optimizer.py`'s arc precomputation) and
`.distance_meters` (never actually read by any HC or optimizer code today — carried for
completeness/future analytics, per the original Phase 3C spec). Nothing anywhere reads or would
benefit from a `source`/`retrieved_at`/`provenance` field on the type itself — see section 3 for why
this stage does not add one.

**Two existing implementations**, both explicitly test/demo-only, never production:
`apps/api/tests/fakes.py`'s `FakeTravelTimeProvider` and `apps/api/sample_data/travel.py`'s
`SampleTravelTimeProvider` — both haversine-distance-at-fixed-speed, both documented "NOT for
production use." Neither is reusable or extended by this stage; the production provider is a
wholly new, separate implementation.

**No HTTP client library exists in `apps/api/pyproject.toml`** — the only runtime dependency today
is `ortools`. Adding any vendor SDK or HTTP library is a new dependency and therefore a protected
decision per `AGENTS.md`'s mandatory-stop list (approval question, section 17).

## 2. Recommended first production provider

Both candidates were evaluated against current public documentation (verified via web search this
session — pricing/limits below **must be re-verified against live vendor documentation immediately
before implementation**, since both change without notice and this spec is not a pricing contract):

| | Google Routes API — Compute Route Matrix | Mapbox Matrix API |
|---|---|---|
| Matrix limit | Up to 625 elements/request (100 for `TRAFFIC_AWARE_OPTIMAL` or transit) | Up to 625 elements/request (25×25) |
| Rate limit | 3,000 elements/minute | 60 requests/minute |
| Traffic/departure-time | `TRAFFIC_AWARE` / `TRAFFIC_AWARE_OPTIMAL` routing preference | `depart_at` parameter, live + 90-day historical traffic data |
| Pricing (per 1,000 elements) | Essentials free tier: 10,000 free elements/month, then $5/1,000 in the first paid tier (static) | Free tier up to 100,000 elements/month, then $2/1,000 in the next tier |
| Free monthly tier | 10,000 elements/month (static/Essentials SKU) | Up to 100,000 elements/month |
| Canadian coverage | Mature, well-established road network coverage | Mature, well-established road network coverage — no material differentiator found |
| Documentation/ergonomics | Well-documented request/response shape, explicit per-element `status`/`condition` for partial-matrix handling | Also documented, matrix-shaped request/response |
| Implementation complexity | Comparable — both are a single authenticated HTTPS POST with a JSON matrix request/response | Comparable |

**Corrected cost finding (D7): Mapbox is currently materially cheaper for low-volume matrix
usage** — a 10x larger free tier (100,000 vs. 10,000 elements/month) and a 60% lower marginal rate
($2/1,000 vs. $5/1,000) once past the free tier. The original draft of this spec incorrectly implied
Google was the cheaper option; that was wrong and is corrected here. Both figures were gathered via
web search during spec-writing, not a signed vendor agreement — **both must be re-verified against
live vendor documentation immediately before implementation**, since pricing changes without notice
and neither figure has been confirmed against an actual billing console.

**Recommendation, unchanged despite the cost correction: Google Routes API, `Compute Route Matrix`
endpoint, `TRAFFIC_UNAWARE` (static) routing preference for V1.** Reasoning — explicitly **not**
cost-based:

- Product/engineering fit and mature routing infrastructure: Google's Routes API documentation is
  the more complete and explicit of the two on exactly the mechanics this stage depends on —
  per-element `status`/`condition` codes for partial-matrix handling (section 6/H), and a
  well-specified `routingPreference` field that gives a clean, same-vendor upgrade path to
  traffic-awareness later (`TRAFFIC_AWARE`/`TRAFFIC_AWARE_OPTIMAL`) if that is ever separately
  approved (section 9/K), rather than a vendor migration.
- Canadian suitability: both vendors have mature coverage; no material differentiator found either
  way.
- Element-per-request and rate-limit ceilings are comparable to Mapbox's; neither is a
  differentiator at this stage's measured scale (section 13/P).
- `TravelTimeProvider`'s Protocol boundary makes this choice non-lock-in by construction: switching
  vendors later means writing a new class behind the same Protocol, not touching the optimizer,
  validator, constraints, or explanations layers at all. This lowers the cost of being wrong about
  the first choice — including being wrong about which vendor is cheaper.
- Pricing/quota values are treated as time-sensitive vendor facts, not encoded into product logic
  anywhere in this design (no code branches on price; the cost comparison above is documentation
  only) — re-verify both before production launch, and revisit the vendor choice at that point if
  the cost gap has grown materially, rather than treating this recommendation as permanent.

Mapbox remains a reasonable second candidate on pure cost grounds if Google's product/engineering
advantages turn out not to matter for the actual pilot's usage pattern — but per the task's explicit
instruction, only one is implemented now.

**Sources** (session web search, not vendor SLAs — re-verify before implementation):
[Routes API Usage and Billing](https://developers.google.com/maps/documentation/routes/usage-and-billing),
[Get a route matrix](https://developers.google.com/maps/documentation/routes/compute_route_matrix),
[Mapbox Matrix API docs](https://docs.mapbox.com/api/navigation/matrix/),
[Real-time traffic with the Mapbox Matrix API](https://blog.afi.io/blog/real-time-traffic-with-the-mapbox-api/).

## 3. Exact provider contract and proposed changes

**No changes are proposed to `TravelTimeProvider` or `TravelEstimate`.** Walking the task's own
candidate-field list against the actual current consumers (section 1):

| Candidate field | Already present? | Add it? |
|---|---|---|
| duration | Yes (`duration_seconds`) | — |
| distance | Yes (`distance_meters`) | — |
| origin/destination | No, but redundant — caller already holds both as call arguments | No |
| departure time | No | No — see section 9; adding it would require a signature change rippling into `optimizer.py`'s precompute architecture, out of scope this stage |
| source/provider | No | No — nothing downstream reads it; provenance is an implementation-internal, loggable fact, not a scheduling input (see below) |
| retrieved_at / cache age | No | No — same reasoning; belongs to the provider's internal cache bookkeeping, not the public estimate |
| provenance / estimated-vs-cached | No | No — same reasoning |

This is a deliberate reading of CLAUDE.md §12 (no unnecessary abstractions) and this task's own
instruction ("do not add fields merely because a vendor exposes them... only propose contract
changes if they materially support product requirements"). None of the omitted fields are consumed
by any hard constraint, the optimizer, the independent validator, or `explain_result()` today, and
none are required to satisfy this stage's own goals (schedule feasibility, caching, reproducibility)
— caching/provenance/reproducibility are all achievable entirely **inside** the provider
implementation (section 7) without surfacing new fields on the public domain type. If a future
persistence/audit stage needs to record which provider/version produced a given estimate, that
belongs to that stage's own audit-event design (`docs/PRODUCT.md`'s structured-audit principle),
not a retroactive change to `TravelEstimate` today.

**Approval question (section 17, D1)**: confirm no contract change to `TravelTimeProvider`/
`TravelEstimate` is wanted for this stage.

## 4. HTTP/vendor boundary

New subpackage, entirely new files, under the installable production package (not `sample_data/`,
which is explicitly test/demo-only per the sample-datasets spec's established convention):

```
apps/api/src/dispatch_api/production_travel/
  __init__.py       # exports GoogleRoutesTravelTimeProvider only
  provider.py        # GoogleRoutesTravelTimeProvider -- satisfies TravelTimeProvider; the only
                      # class anything outside this package ever imports
  client.py           # thin HTTP wrapper around Compute Route Matrix; ALL vendor-specific request/
                      # response JSON shapes, field names, and status/condition codes live here,
                      # isolated from provider.py's Protocol-facing surface
  cache.py            # in-memory TTL cache (section 7)
  config.py           # env var reading, fail-loud on missing required config (section 11)
```

`provider.py`'s `GoogleRoutesTravelTimeProvider.get_travel_estimate(origin, destination) ->
TravelEstimate` is the only thing `optimizer.py`/`constraints.py`/tests ever see — it returns the
existing, unmodified `TravelEstimate` type and raises the existing, unmodified
`TravelTimeUnavailableError`. No Google-specific type (`RouteMatrixElement`, `Waypoint`, a raw JSON
dict, an HTTP status code) ever crosses that boundary. `client.py` is the only file that imports an
HTTP library or references Google's request/response shape by name.

## 5. Timeout/retry behavior

**Timeout**: a connect timeout of 3s and an overall per-HTTP-call deadline of 10s (both
configurable via env var, section 11, with these values as defaults — not vendor-recommended
numbers, chosen to fail fast rather than let one slow call stall an entire `schedule()` precompute
pass). On timeout, `client.py` raises an internal transport error that `provider.py` catches and
translates into `TravelTimeUnavailableError(origin, destination, "request timed out")` — the
**existing** typed failure, not a new one, consistent with section 1's finding that this contract
was already designed to accommodate exactly this case. No call ever hangs indefinitely.

**Retry**: lives inside the provider (no separate infrastructure/gateway layer exists in this
architecture, and adding one would be premature infrastructure per CLAUDE.md §11).

- Retryable: connection errors, timeouts, and 5xx server responses (transient).
- Never retried: 4xx client errors (bad request, invalid coordinates, auth failure) — retrying a
  request that is wrong by construction wastes quota and cannot succeed.
- Retry budget: up to 2 retries (3 attempts total) with exponential backoff and jitter (e.g. 0.5s,
  1.5s base delays plus jitter) — bounded, never unbounded, so one bad arc cannot stall the whole
  precompute pass or create a retry storm against the vendor.
- Rate-limit (429) handling: treated as retryable within the same bounded budget, honoring a
  `Retry-After` header if the vendor sends one; if still rate-limited after the retry budget is
  exhausted, raise `TravelTimeUnavailableError(origin, destination, "rate limited")` — a legitimate,
  typed degraded-mode outcome, never a crash, never an indefinite wait.

## 6. Unavailable-route semantics

Every case below becomes `TravelTimeUnavailableError`, propagating through the **already-existing**
chain (section 13 traces the full downstream path with zero new code needed there):

| Case | Handling |
|---|---|
| No route exists between two points | Vendor's per-element `condition`/status (e.g. `ROUTE_NOT_FOUND`) mapped directly to `TravelTimeUnavailableError` |
| Invalid coordinates | Vendor 4xx response mapped to `TravelTimeUnavailableError`, never retried (section 5) |
| Provider returns partial matrix results | **Parsed per-element, not per-request** — a matrix response with 500 valid elements and 3 failed elements yields 500 real `TravelEstimate`s and 3 `TravelTimeUnavailableError`s for exactly those pairs; one bad cell never fails the whole batch |
| Provider omits a cell entirely | Treated identically to an explicit failure for that cell — `TravelTimeUnavailableError`, never silently skipped (which would let a candidate arc disappear from the optimizer without a recorded reason) |
| External service unavailable (5xx, timeout, network error) | `TravelTimeUnavailableError` after the retry budget in section 5 is exhausted |

**No travel time is ever fabricated.** A missing/failed estimate is always a typed failure, never a
guessed or default duration — matching CLAUDE.md §13 (no fake functionality) directly.

## 7. Cache design

**Cache key**: `(origin.latitude, origin.longitude, destination.latitude, destination.longitude,
routing_mode, provider_version)`. No departure-time component — section 9 recommends static
(non-traffic) duration for V1, so departure time is not an input that affects the returned value,
and including it in the key would be dead complexity. `routing_mode` is a fixed constant for V1
(driving — NEMT vehicles have no walking/transit profile), included so the key shape doesn't need
to change if a mode ever becomes relevant. `provider_version` guards against silently reusing a
stale entry across a provider/API-version change.

- **Location for MVP**: in-process, in-memory (a plain dict with expiry timestamps), scoped to one
  `GoogleRoutesTravelTimeProvider` instance's lifetime. No Redis or other distributed cache — there
  is no multi-process/multi-worker deployment yet to share a cache across, and adding one now would
  be premature infrastructure (CLAUDE.md §11).
- **TTL**: positive entries (a real successful estimate) default to 24 hours — road networks change
  slowly, and V1's static duration doesn't vary by time of day, so a day-long TTL is safe. Negative
  entries (a confirmed unavailable route) default to 5 minutes — long enough to absorb the
  cross-pairing call redundancy measured in section 13 within one `schedule()` run, short enough that
  a transient provider blip doesn't permanently mask a route that becomes available again. Both are
  configurable (section 11).
- **Unavailable routes are negatively cached** (see above) — required specifically because section
  13's measurement shows the same `(origin, destination)` pair can be requested by
  `_precompute_travel_arcs` many times across different pairings within a single `schedule()` call;
  without negative caching, a single genuinely-unreachable pair would trigger a full timeout+retry
  cycle every time it's re-requested.
- **Stale data**: a cache entry past its TTL is simply treated as a miss and re-fetched — no
  background refresh process (no premature infra).
- **Cache provenance**: internal only (a debug-level log line noting hit/miss), never surfaced on
  the public `TravelEstimate` (section 3).
- **Determinism inside one `schedule()` run**: guaranteed structurally — the same provider instance
  serving one `schedule()` call returns the identical cached value for a repeated `(origin,
  destination)` lookup after the first real fetch, with no explicit "run-scoped" concept needed
  beyond the cache's own TTL already being far longer than one solve.

## 8. Matrix/batching design (D5 — approved, true batching required)

**Current state, measured** (section 13): `optimizer.py`'s `_precompute_travel_arcs` calls
`get_travel_estimate` one `(origin, destination)` pair at a time, synchronously, as it walks each
pairing's candidate arcs — it has no notion of a "batch" today. Section 13 measures up to an 8.75x
same-pair redundancy factor across pairings, and 5,040 distinct pairs at the `stress` tier alone —
cache-only deduplication (section 7) is necessary but was judged **not sufficient** for a production
provider (D5): a raw single-pair-per-call design still means 5,040 individual HTTP round-trips for
one `schedule()` call at that scale, which the approval explicitly rejects ("do not issue one
network request per distinct pair when the provider supports matrix requests").

**Approved design**: a new, purely **additive** Protocol in `dispatch_api/travel.py` (alongside
`TravelTimeProvider`, not inside `production_travel/` — it is a general capability of the
abstraction, not vendor-specific):

```python
class BatchTravelTimeProvider(Protocol):
    def prefetch(self, pairs: Iterable[tuple[Location, Location]]) -> None: ...
```

`GoogleRoutesTravelTimeProvider` implements both `TravelTimeProvider` and
`BatchTravelTimeProvider`; `FakeTravelTimeProvider`/`SampleTravelTimeProvider` implement neither (no
change to either). `optimizer.py`'s `_precompute_travel_arcs` gains the smallest necessary addition:
a new private helper, `_enumerate_travel_pairs`, that walks the exact same loop structure the
function already has (own leg, depot_out, depot_in, between-arcs) to build the **set** of
`(origin, destination)` `Location` pairs it is about to request — computing nothing new, calling no
travel provider — and, only `if isinstance(travel_time_provider, BatchTravelTimeProvider)`, calls
`.prefetch(pairs)` once before the function's existing per-pair loop runs completely unchanged.

**Batching algorithm inside `prefetch()`** (chosen specifically to avoid wasted cross-product
elements): pairs are grouped by shared **origin** (`_precompute_travel_arcs`'s own arc shapes
naturally share an origin across many destinations — e.g. one pairing's `depot_out` arcs all
originate from the same `start_location`; one trip's `between` arcs all originate from that trip's
own `dropoff_location`), deduplicated per origin, and each origin's destination list is chunked to
the vendor's 625-element cap. Each resulting request is a **1×K matrix** (1 origin, K ≤ 625
destinations) — every cell in such a request is a real, distinct, needed pair, so this produces zero
wasted/uncharged-for elements, unlike a naive full N-origins×M-destinations cross product would.

This takes the `stress` tier from ~44,110 individual calls down to a small number of batched
requests bounded by `distinct_pairs / 625` (see section 14/P for the exact measured count against
the real algorithm). Every returned cell is mapped back to its exact requested `(origin,
destination)` pair by index; a missing cell or a failed cell is negatively cached, never fabricated
(section 6).

**Rate-limit pacing (explicit requirement)**: requests are issued **sequentially**, never
concurrently — no async/concurrency subsystem is introduced. A small in-provider `_RateLimiter`
tracks elements sent in the current rolling 60-second window and sleeps (bounded, capped by the
overall operation deadline — section F/G) before issuing a chunk that would exceed
3,000 elements/minute, shared between the single-pair `get_travel_estimate` path and the batch
`prefetch` path so neither can independently blow the quota.

This is a genuine but narrow touch to `optimizer.py` (one new private helper function, one
conditional call) and one small additive Protocol in `travel.py` — **not** a change to HC1-HC13,
SO1/SO2, solver mechanics, `schedule()`'s public signature, or any public model. Regression coverage
(section 12/N) proves the existing per-pair loop's behavior with `FakeTravelTimeProvider`/
`SampleTravelTimeProvider` is byte-identical before and after this change, since neither implements
`BatchTravelTimeProvider` and the `isinstance` check is a strict no-op for them.

## 9. Departure-time/traffic decision

**Recommendation: static (non-traffic-aware) duration for V1** — Google's `routingPreference:
TRAFFIC_UNAWARE`.

Reasoning, architectural before cost:

- The current optimizer architecture treats travel duration as **assignment-independent** —
  `_precompute_travel_arcs` computes every arc's duration once, before the CP-SAT solve decides any
  pickup time, and `check_trip_max_ride_time_feasibility` (HC13) is evaluated once per Trip for
  exactly this reason. `docs/ARCHITECTURE.md`'s own 2026-08-21 decision log entry already documents
  this as a caveat: *"a future routing model dependent on departure time, vehicle, pooling, or route
  sequence may require moving [HC13] back into per-assignment or sequence-level evaluation."*
  Introducing departure-time-aware duration this stage would trigger exactly that caveat — HC13's
  precheck, `_precompute_travel_arcs`'s single-pass caching, and the CP-SAT model's constant-duration
  arc constraints would all need to become functions of the (not-yet-decided) pickup time, a
  materially larger architecture change than "swap in a real provider."
- **Reproducibility**: a schedule generated from the same `SchedulingRequest` at two different times
  of day would differ if duration depended on live/predicted traffic at request time — undermining
  the deterministic, auditable posture this whole project is built around (CLAUDE.md's general
  rule: "correctness and traceability matter more than cleverness").
- **Cost**: static is also the cheaper tier ($5/1,000 vs. $10/1,000 elements) — a coincidental
  alignment, not the primary reason, but worth noting the architecturally-correct choice is also the
  cheaper one here.

**If traffic-awareness is ever wanted**, it is a separate, future architecture decision requiring
its own spec — not something this stage's provider silently enables by picking a different routing
preference string. **Snapshotting sketch for that future spec** (documented here for continuity,
not proposed now): a traffic-aware provider would need to record the departure-time input and the
live/predicted duration returned as part of a persisted "planning snapshot" so a later audit or
re-render can explain why a schedule differed from a re-run at a different time — this requires the
future persistence/audit stage to exist first, and likely does need the `TravelEstimate` contract
extension this stage is declining to add now (departure_time, provenance).

**Approval question (D2)**: confirm static/non-traffic duration for V1.

## 10. Coordinate/address boundary

**No geocoding in this stage.** `Trip.pickup_location`/`dropoff_location` and
`DriverVehiclePairing.start_location`/`end_location` are already typed as `Location` (coordinates),
never addresses — the domain model was built this way from Phase 3A onward, and this provider's
`get_travel_estimate(origin: Location, destination: Location)` signature already assumes resolved
coordinates are present on every caller's input. Address-to-coordinate resolution, if ever needed,
belongs to the future `csv-import` stage (where raw operator spreadsheet addresses would first
become canonical `Location` values before reaching any scheduling code) — not to a travel-time
provider, and not silently added here per the task's explicit instruction.

**Approval question (D3)**: confirm geocoding stays fully out of scope for this stage.

## 11. Configuration/security

- **API key**: read from `DISPATCH_GOOGLE_ROUTES_API_KEY` (namespaced to avoid colliding with any
  unrelated `GOOGLE_MAPS_API_KEY` a developer's shell might already have set). `config.py` reads it
  once at `GoogleRoutesTravelTimeProvider.__init__` time and **fails loudly** (raises immediately,
  clear message naming the missing env var) if absent — never falls back to a fake/silent provider,
  matching CLAUDE.md §13.
- Additional, non-mandatory config with defaults baked into `config.py` (no env var required to
  function): `DISPATCH_TRAVEL_PROVIDER_TIMEOUT_SECONDS` (default 10),
  `DISPATCH_TRAVEL_PROVIDER_CACHE_TTL_SECONDS` (default 86400),
  `DISPATCH_TRAVEL_PROVIDER_NEGATIVE_CACHE_TTL_SECONDS` (default 300), and
  `DISPATCH_TRAVEL_PROVIDER_MAX_OPERATION_SECONDS` (default 120 — the bounded overall deadline for
  one `prefetch()` call, added per the approved timeout/retry modification: a per-request timeout ×
  a retry budget × many chunks must never compose into an effectively unbounded wait; see section
  F/G of the implementation report for the exact bound achieved).
- **No credentials committed to Git.** `.env.example` (currently empty at the repo root) gets one
  new line: `DISPATCH_GOOGLE_ROUTES_API_KEY=` (name only, empty value) — never a real key, in this
  file, in a test, in a fixture, or in this spec.
- **Safe logging**: the API key is never logged, in full or in part. Any debug logging of a request
  (e.g. for troubleshooting a failed lookup) redacts the key parameter/header explicitly before the
  log line is constructed — not relying on a downstream log-scrubbing layer that doesn't exist yet.

**Approval question (D4)**: confirm the env var name and default timeout/TTL values, or supply
different ones.

## 12. Testing strategy

**No live external API calls in default CI** — enforced by construction, not convention:
`GoogleRoutesTravelTimeProvider`'s HTTP client (`client.py`) accepts an injectable transport
(`httpx.MockTransport` in tests, a real transport in production — `httpx` is the proposed new
dependency, see D6). Every test in the default suite constructs the provider with a mock transport
returning canned JSON; none reach the network.

Required test coverage, all fast-tier (no `benchmark` marker needed — no real HTTP calls means no
real latency):

- **Unit — happy path**: a mocked single-element response maps to the correct `TravelEstimate`.
- **Timeout**: a mock transport that raises/hangs past the configured deadline results in
  `TravelTimeUnavailableError` with reason "request timed out" — never an unhandled exception, never
  a hang (assert via a bounded test timeout).
- **Retry**: a mock transport returning 5xx twice then succeeding on the third attempt yields a real
  `TravelEstimate` (proves the retry budget works); a mock transport returning 4xx once is never
  retried (assert exactly one call was made).
- **Rate-limit (429)**: exhausting the retry budget on repeated 429s yields
  `TravelTimeUnavailableError` with reason "rate limited," never an infinite retry loop.
- **Unavailable route**: a mock response with `ROUTE_NOT_FOUND`/equivalent status for one element
  yields `TravelTimeUnavailableError` for exactly that pair.
- **Partial matrix**: a mock multi-element response with some elements successful and others failed
  yields the correct mix of `TravelEstimate`s and `TravelTimeUnavailableError`s, one per pair,
  matching section 6's per-element (not per-request) handling.
- **Caching**: two calls for the same `(origin, destination)` within the TTL window hit the mock
  transport exactly once (asserts the second call is served from cache); a call after the TTL
  expires hits the mock transport again.
- **Deterministic cache-key tests**: two `Location`s with identical coordinates but different
  `label` values produce the same cache key/hit (label is not part of the key); a different
  `routing_mode` or `provider_version` produces a cache miss even for identical coordinates.
- **Negative caching**: a repeated lookup for a confirmed-unavailable pair within the negative TTL
  window hits the mock transport exactly once.
- **Provenance (internal only)**: a cache-hit and a cache-miss both produce the identical public
  `TravelEstimate` value (proves the cache never changes what the caller sees, only how the value
  was obtained) — no public field asserts hit/miss, per section 3.
- **Config**: constructing the provider with the required env var unset raises immediately, with a
  message naming the missing variable, before any network code runs.
- **Malformed response (required, named explicitly per approval)**: a mock transport returning a
  response body that is not valid JSON, or valid JSON that doesn't match the expected matrix shape
  (missing `originIndex`, wrong type, out-of-range index, etc.) never propagates a raw
  `KeyError`/`JSONDecodeError`/`ValueError` to the scheduling stack — it becomes
  `TravelTimeUnavailableError` for the affected pair(s), with no fabricated `TravelEstimate`.
- **Batching (D5)**: `prefetch()` batches N pairs sharing a common origin into `ceil(N / 625)`
  mock-transport calls, and a subsequent `get_travel_estimate` for any prefetched pair hits the warm
  cache with zero additional mock-transport calls; pairs across different origins are grouped and
  chunked independently; a missing or failed cell within a batch is negatively cached without
  affecting the other cells in the same response.
- **Rate-limit pacing**: a fake clock/sleep pair proves the rate limiter sleeps (via the injected
  `sleep_fn`, never a real `time.sleep`) before issuing a chunk that would exceed the configured
  elements-per-minute budget, and that the sleep is capped by the operation deadline.
- **Bounded overall operation budget**: a `prefetch()` call whose mock transport always times out
  terminates within the configured `max_operation_seconds` (not before every chunk is attempted, and
  not by hanging) and negatively caches every pair that could not be resolved in time.
- **Optimizer regression (D5 point 7)**: `schedule()` produces byte-identical `SchedulingResult`
  values for the same fixture whether the travel-time provider implements `BatchTravelTimeProvider`
  or not, and `FakeTravelTimeProvider`/`SampleTravelTimeProvider`-backed tests (the full existing
  `test_optimizer.py`/`test_sample_data.py` suites) pass unchanged, proving the `isinstance` gate is
  a strict no-op for every non-batching provider.

**Live-provider smoke test**: one clearly separate, opt-in-only test (new `pytest` marker,
`live_provider`, excluded from default `addopts` the same way `benchmark` already is) that makes the
minimum practical billable real call against the real Google Routes API using a real key from the
environment. Skips cleanly (does not fail) when the required API key is absent from the environment
— it is never required for stage acceptance if no key is configured locally. Never prints or logs
the API key. Never runs in CI by default; documented as a manual/pre-release check only.

## 13. Failure semantics with validator/optimizer, and the full propagation chain

**No changes needed anywhere downstream of the provider** — the entire chain already exists and is
already tested:

```
GoogleRoutesTravelTimeProvider.get_travel_estimate
        |  raises TravelTimeUnavailableError (unchanged type, unchanged shape)
        v
constraints.resolve_travel_estimate
        |  catches it, returns ConstraintViolation(TRAVEL_ESTIMATE_UNAVAILABLE)  [unchanged]
        v
optimizer._resolve_duration / pre-solve filters / _precompute_travel_arcs
        |  records it into exceptions_by_trip, excludes the arc/trip from the CP-SAT model  [unchanged]
        v
optimizer._assemble_result
        |  emits a SchedulingException carrying that ConstraintViolation  [unchanged]
        v
independent_validator.validate_schedule (if invoked)
        |  re-derives ValidationViolationCode.TRAVEL_ESTIMATE_UNAVAILABLE via the same
        |  _CONSTRAINT_TYPE_TO_CODE mapping used for every other HC  [unchanged]
        v
explanations.explain_result (if invoked)
        |  _DIRECT_PASSTHROUGH already maps ConstraintType.TRAVEL_ESTIMATE_UNAVAILABLE ->
        |  UnscheduledReasonCode.TRAVEL_ESTIMATE_UNAVAILABLE  [unchanged]
```

This was confirmed by direct inspection of `constraints.py`, `optimizer.py`,
`independent_validator.py`, and `explanations.py` — every link in this chain was built generically
against `TravelTimeUnavailableError`, not against any specific provider, exactly per the 2026-08-21
architecture decision this section's header quotes. This stage's entire failure-handling
responsibility is producing a **correct** `TravelTimeUnavailableError` for every real-world failure
mode (section 6) — the propagation contract itself needs no new code. No LLM is added anywhere in
this chain.

## 14. Performance/lookup-count analysis against current datasets

Measured directly (instrumented `get_travel_estimate` call counter around a real `schedule()` run
for every representative sample dataset):

| Dataset | Trips | Pairings | Total calls (current architecture) | Distinct `(origin, destination)` pairs | Redundancy factor |
|---|---|---|---|---|---|
| tiny | 5 | 2 | 35 | 23 | 1.5x |
| normal | 30 | 6 | 2,392 | 767 | 3.1x |
| wheelchair_heavy | 20 | 4 | 535 | 297 | 1.8x |
| impossible | 7 | 4 | 32 | 23 | 1.4x |
| stress (60/12) | 60 | 12 | 44,110 | 5,040 | **8.75x** |

**Findings**:

- The current architecture's O(trips²) between-arc construction (flagged as a known cost in
  `docs/ARCHITECTURE.md`'s optimization-quality decision log entry) is confirmed here in real call
  counts, not just asymptotic notation: going from 30 to 60 trips (2x) took total calls from 2,392 to
  44,110 (**~18.4x**), because pairings also grew and each pairing's between-arc candidate set scales
  with the trips assigned to it.
- The cross-pairing redundancy (the same distinct pair re-requested for multiple pairings) grows
  with dataset size — 1.4x-1.8x at the small tiers, but 8.75x at `stress`. This is the concrete,
  measured justification for section 7's cache design: a plain in-process cache alone would cut real
  API calls by that same factor with zero other changes.
- At the `stress` tier, even with perfect deduplication (5,040 distinct pairs), a naive
  one-call-per-pair implementation would issue 5,040 individual HTTP round-trips for one
  `schedule()` call — likely tens of seconds to minutes of added wall-clock latency before the
  CP-SAT solve (which itself already takes ~18.7s at this tier) can even begin, and would
  immediately exceed Google's 3,000-elements-per-minute rate limit in a single burst. The approved
  batch-prefetch design (section 8, D5) reduces this to a small number of matrix requests bounded by
  `distinct_pairs / 625` — see the implementation report for the exact measured count.
- **Risk flagged explicitly, not silently absorbed**: the current architecture's between-arc growth
  is already known to be non-linear (`docs/PROJECT_DECISIONS.md`'s "Discoveries" section: "solver
  scaling beyond 60 trips/12 pairings is currently non-linear... must be revisited before any claim
  about operator-scale performance"). This stage's measurement shows the same non-linearity applies
  to routing-lookup volume, not just CP-SAT solve time — a real operator-scale deployment (hundreds
  of trips) risks both an expensive/slow precompute pass **and** a slow solve, compounding. This
  spec does not propose fixing the underlying O(trips²) arc construction (that is `optimizer.py`
  architecture work, out of scope here) — it is flagged as a finding for whoever plans real
  operator-scale rollout, consistent with "measure/inventory first, do not optimize blindly."

## 15. File-by-file implementation plan

- New: `apps/api/src/dispatch_api/production_travel/__init__.py`,
  `provider.py`, `client.py`, `cache.py`, `config.py` (section 4).
- New: `apps/api/tests/test_production_travel.py` (fast tier, mocked transport only, section 12) and
  `apps/api/tests/test_production_travel_live.py` (opt-in `live_provider`-marked smoke test only,
  section 12).
- Edit: `apps/api/pyproject.toml` — add `httpx` as a runtime dependency (D6), add
  `production_travel` to `[tool.mypy] files`, add the `live_provider` marker to `[tool.pytest.ini_options]`
  markers (mirroring the existing `benchmark` marker's `addopts` exclusion pattern).
- Edit: `.env.example` — add `DISPATCH_GOOGLE_ROUTES_API_KEY=` (section 11).
- Edit: `apps/api/src/dispatch_api/travel.py` — add the additive `BatchTravelTimeProvider` Protocol
  only (section 8); `TravelTimeProvider`, `TravelTimeUnavailableError` unchanged.
- Edit: `apps/api/src/dispatch_api/optimizer.py` — the approved (D5) small, additive change to
  `_precompute_travel_arcs` (a new `_enumerate_travel_pairs` helper plus one conditional
  `prefetch()` call, section 8) — no change to `constraints.py`, HC1-HC13, SO1/SO2, or any public
  model.
- Edit: `apps/api/tests/test_optimizer.py` — new regression tests proving the batching touch is a
  no-op for `FakeTravelTimeProvider` and produces byte-identical schedules (D5 point 7).
- This file: `docs/specs/travel-provider.md`.
- No changes to `models.py`, `validation.py`, `constraints.py`, `independent_validator.py`,
  `explanations.py`, `sample_data/`, or any other existing test file.

## 16. Allowed paths

- New: `apps/api/src/dispatch_api/production_travel/*.py`
- New: `apps/api/tests/test_production_travel.py`, `apps/api/tests/test_production_travel_live.py`
- Edit: `apps/api/pyproject.toml` (new dependency + mypy files + pytest marker, per D6)
- Edit: `.env.example` (one new line, name only, no value)
- Edit: `apps/api/src/dispatch_api/travel.py` (additive `BatchTravelTimeProvider` Protocol only)
- Edit: `apps/api/src/dispatch_api/optimizer.py` (narrow, additive prefetch integration only — no
  HC/SO1/SO2/public-model change)
- Edit: `apps/api/tests/test_optimizer.py` (new regression tests only)
- This file: `docs/specs/travel-provider.md`
- No changes to `models.py`, `validation.py`, `constraints.py`, `independent_validator.py`,
  `explanations.py`, `sample_data/`, or any other existing test file.

## 17. Verification commands

```bash
cd apps/api && uv run ruff format --check .
cd apps/api && uv run ruff check .
cd apps/api && uv run mypy
cd apps/api && uv run pytest                                                  # fast suite, mocked transport only
cd apps/api && uv run pytest -m live_provider --run-live-provider              # opt-in real-API smoke test, manual only
```

## Approval questions (decided)

- **D1 — APPROVED.** No `TravelTimeProvider`/`TravelEstimate` contract change. No provenance,
  provider, cache-status, departure-time, or retrieval-timestamp fields added to public domain
  models during this stage. *(Historical note: the later `proposal-history` stage added an
  additive, optional `DescribedTravelTimeProvider.describe()` Protocol — the same additive shape
  as D5's `BatchTravelTimeProvider` — without changing `get_travel_estimate` or `TravelEstimate`;
  D1 stands as this stage's decision.)*
- **D2 — APPROVED.** Static (`TRAFFIC_UNAWARE`) Google Routes duration for V1 — preserves schedule
  reproducibility, matches the current assignment-independent travel-time model, avoids premature
  HC13/departure-time architecture changes. Traffic-aware routing remains a separately-scoped future
  architecture decision.
- **D3 — APPROVED.** No geocoding in this stage. The production provider consumes already-resolved
  `Location` coordinates only; address resolution belongs to a later import/location-resolution
  stage.
- **D4 — APPROVED.** Config: `DISPATCH_GOOGLE_ROUTES_API_KEY` (required, fail-loud if missing),
  `DISPATCH_TRAVEL_PROVIDER_TIMEOUT_SECONDS` (default 10), `DISPATCH_TRAVEL_PROVIDER_CACHE_TTL_SECONDS`
  (default 86400), `DISPATCH_TRAVEL_PROVIDER_NEGATIVE_CACHE_TTL_SECONDS` (default 300), plus
  `DISPATCH_TRAVEL_PROVIDER_MAX_OPERATION_SECONDS` (default 120, added per the timeout/retry
  modification below). Real keys never committed; `.env.example` contains only the empty variable
  name; key never logged; missing required key fails loudly during provider construction.
- **D5 — APPROVED: implement true matrix batching.** Cache-only deduplication was judged
  insufficient for a production provider given the measured 767 (`normal`) and 5,040 (`stress`)
  distinct-pair counts. The additive `BatchTravelTimeProvider`/`prefetch()` design (section 8) is
  implemented, with the smallest necessary additive touch to `_precompute_travel_arcs`. Batching
  deduplicates pairs, chunks to the 625-element cap, maps every returned cell back to its exact
  requested pair, and treats missing/failed cells as unavailable rather than fabricating values.
  Regression coverage proves the touch does not change schedules produced with the existing
  fake/sample providers. **Rate-limit rule honored**: bounded sequential/paced batching (no
  concurrency, no async subsystem) — chunks are never fired simultaneously; a shared rate limiter
  paces both the single-pair and batch paths against the 3,000-elements/minute limit.
- **D6 — APPROVED.** `httpx` added as the HTTP client dependency — injectable/mockable transport for
  tests, mature timeout handling, sync API matching the current synchronous scheduling architecture,
  with async available later without forcing a rewrite now. No second HTTP library introduced.
- **D7 — APPROVED WITH PROVIDER-RATIONALE CORRECTION.** Google Routes API `Compute Route Matrix` is
  the first production provider, **not** because it is cheaper — corrected finding: Mapbox is
  currently materially cheaper for low-volume matrix usage (100,000 free elements/month vs.
  Google's 10,000; $2/1,000 vs. $5/1,000 past the free tier). Google is chosen for product/
  engineering fit, mature routing infrastructure, Canadian suitability, and a clean future path to
  Google traffic-aware routing if/when separately approved. `TravelTimeProvider` isolation keeps
  this choice replaceable. All pricing/quota values are time-sensitive vendor facts, not encoded
  into product logic, and must be re-verified before production launch.

**Additional approved requirements**:

- **Timeout/retry modification**: a bounded overall operation budget
  (`DISPATCH_TRAVEL_PROVIDER_MAX_OPERATION_SECONDS`, default 120) prevents a per-request timeout ×
  retry-attempt count × many chunks from composing into an effectively unbounded wait. Transient
  failures (connection errors, timeout, 5xx, 429) may be retried within that budget; permanent
  4xx/config/request errors are never retried. `Retry-After` is honored but capped so it can never
  itself create an unbounded wait. If the provider cannot complete within budget, it returns typed
  `TravelTimeUnavailableError` outcomes rather than hanging.
- **Cache**: in-process, provider-instance-scoped. Positive TTL 24h, negative TTL 5min. Key includes
  exact origin/destination coordinates, routing mode, and provider implementation/version — departure
  time is intentionally omitted only because `TRAFFIC_UNAWARE` is fixed for V1. No Redis/persistent/
  distributed caching this stage.
- **Malformed-response coverage**: an explicit named test proves malformed JSON/schema/provider
  payloads never propagate as a raw `KeyError`/JSON error to the scheduling stack — they become a
  typed `TravelTimeUnavailableError` for the affected pair(s), never a fabricated `TravelEstimate`.
- **Live test**: opt-in only, excluded from default CI, skips cleanly when the API key is absent,
  makes the minimum practical billable request, never logs the key, and is not required for stage
  acceptance without a locally configured key.

## Out of scope

- SO3 or any objective change. HC1-HC13 or `evaluate_pairing_sequence` semantic changes (beyond the
  narrow, optional D5 prefetch touch).
- Application services, HTTP endpoints, persistence, frontend, CSV import, authentication, or
  agent/MCP work.
- Geocoding (section 10, D3).
- Live GPS or dynamic same-day re-optimization.
- Traffic-aware/departure-time-dependent duration (section 9, D2) unless separately approved with
  its own architecture spec.
- Implementing a second (Mapbox) provider.
- Fixing the underlying O(trips²) arc-construction cost in `optimizer.py` (section 14's flagged
  finding, not this stage's job).

## Human-stop conditions

Stop before implementation if the plan requires changing HC1-HC13, `evaluate_pairing_sequence`,
SO1/SO2, or solver settings beyond the narrow D5 prefetch touch; changing any existing public
scheduling/explanation model; adding a dependency beyond the one proposed in D6; adding geocoding;
adding traffic-awareness; or changing product/architecture scope.
