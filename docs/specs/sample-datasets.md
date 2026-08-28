# Sample Datasets — Representative Synthetic Scheduling Fixtures

## Status

**Approved with modifications (D1-D7) — see section 13.** This is the `docs/BUILD_PLAN.md`
`sample-datasets` stage: "Create clearly labelled operator-representative datasets and expected
outcomes." It does not add SO3, does not change HC1-HC13, `evaluate_pairing_sequence`, SO1/SO2,
solver settings, or any existing public model. It does not add application services, an API,
persistence, a frontend, agents, MCP, or independent-validator work.

Three corrections from the original proposal before approval:

- The pre-existing root-level `sample-data/` directory is the **canonical, repository-level home
  and identity** for these datasets — not orphaned in favor of an `apps/api`-only location. Backend
  Python builder code may still live under `apps/api/` (import ergonomics require it), but every
  dataset's name and identity is visibly represented at the repository-level `sample-data/`
  boundary (section 2).
- Sample-data code must not import from `apps/api/tests/` or depend on `tests/fakes.py`. A new,
  independent, deterministic travel-time provider lives inside the sample-data code itself
  (section 5) — `tests/` may import sample-data code, never the reverse.
- Each dataset is a complete, runnable **bundle** — request, deterministic travel-time data,
  expected outcome, and identity — not a bare `SchedulingRequest` a caller must separately
  reconstruct travel data for (section 2).

## Goal

Deterministic, clearly-labelled synthetic datasets that exercise the real `Trip`/`Vehicle`/
`Driver`/`DriverVehiclePairing` models, the real `schedule()`, and the real `explain_result()`
end-to-end — useful for optimizer development, explanation testing, future independent-validator
testing, future CLI/demo development, and future regression benchmarking. Never presented as real
operator data.

## 1. Inventory of existing fixtures/sample data

- **No reusable sample datasets exist.** `apps/api/tests/test_optimizer.py`,
  `test_explanations.py`, and `test_optimizer_benchmark.py` each define small, file-private builder
  functions (`_valid_trip`, `_request`, etc.) — deliberately not shared across files (established
  convention, see each file's own docstring), and not meant for reuse outside their own test
  module. `test_optimizer_benchmark.py`'s `_build_request(num_trips, num_pairings)` is the closest
  precedent to a "dataset generator": a seeded `random.Random`, fixed operating day, synthetic
  locations in a bounded box, uniformly AMBULATORY. It measures solver performance, not scheduling
  variety, and produces zero exceptions by design — it does not exercise wheelchair capacity,
  qualifications, dropoff windows, or any failure path.
- `apps/api/tests/fakes.py`'s `FakeTravelTimeProvider` — haversine-distance-at-fixed-speed,
  explicitly documented "NOT for production use," the established travel-time double for every
  *test* in the repo. **Not reusable here** per the approved dependency rule: sample-data code must
  not import from `tests/`. A small, independent equivalent is added instead (section 5) — the
  duplication is a deliberate, bounded tradeoff (a ~15-line haversine formula, not hard-constraint
  logic), not the kind of business-logic duplication the project's principles warn against.
- **A pre-existing, empty, untracked, top-level `sample-data/` directory** exists at the repo root
  (dated to repository initialization, never committed, no files). Confirmed by decision D1 as the
  canonical, repository-level identity for these datasets — not abandoned.
- No CLI, demo script, or dataset-loading utility exists anywhere in the repository.

## 2. Proposed directory/file structure

Two layers: a repository-level **identity** layer (human-browsable, no code) and an `apps/api`
**code** layer (the actual typed builders, importable by tests and any future backend caller).

```
sample-data/                        # repository-level identity boundary (D1) — docs only, no code
  README.md                         # index: what this is, SYNTHETIC labelling, points into apps/api
  tiny/README.md                    # per dataset: purpose, size, synthetic label, pointer to the
  normal/README.md                  # apps/api/sample_data module that builds it, and (filled in
  wheelchair_heavy/README.md        # after implementation) the actual observed high-level outcome
  impossible/README.md
  stress/README.md

apps/api/
  sample_data/                      # NEW — sibling to src/ and tests/, outside the installable
    __init__.py                     # dispatch_api package (mirrors tests/fakes.py's own placement:
    types.py                        # fixture/demo data, never shipped as production code). Must
    travel.py                       # never import from apps/api/tests/.
    tiny.py
    normal.py
    wheelchair_heavy.py
    impossible.py
    stress.py
  tests/
    test_sample_data.py             # tiny/normal/wheelchair_heavy/impossible — fast, default CI
    test_sample_data_stress.py      # stress tier only — `benchmark` marker, opt-in (section 9)
```

Directory/module names use underscores (`wheelchair_heavy`, not `wheelchair-heavy`) inside
`apps/api/sample_data/` since Python module names can't contain hyphens; the repository-level
`sample-data/` identity directories keep the task's literal hyphenated names since they are plain
documentation directories, not Python modules. Both names appear side by side in each README so the
mapping is never ambiguous.

**The bundle** (`apps/api/sample_data/types.py`), approved per D2 — every dataset provides
everything needed to run it, not a bare request:

```python
@dataclass(frozen=True)
class DatasetExpectation:
    """Safely-assertable facts about a dataset's outcome -- never an exact schedule.
    See docs/specs/sample-datasets.md section 7 for what belongs here and why."""

    trip_count: int
    pairing_count: int
    min_scheduled: int
    max_scheduled: int
    known_reason_codes: frozenset[UnscheduledReasonCode]
    notes: str

@dataclass(frozen=True)
class SampleDataset:
    """A complete, runnable representative scheduling scenario -- request, deterministic
    travel-time data, and the safely-assertable expected outcome. Synthetic engineering
    data only; never real operator data. A caller loads one named dataset and can run it
    immediately without reconstructing travel data from test fixtures."""

    name: str
    description: str
    request: SchedulingRequest
    travel_time_provider: TravelTimeProvider
    expectation: DatasetExpectation
```

Each dataset module exposes one function, `build_dataset() -> SampleDataset` (`stress.py`:
`build_dataset(num_trips: int = ..., num_pairings: int = ...) -> SampleDataset`, defaults set after
measurement per decision D3). `apps/api/sample_data/__init__.py` adds a small registry so a future
caller can load one named dataset without knowing which module it lives in:

```python
DATASETS: dict[str, Callable[[], SampleDataset]] = {
    "tiny": tiny.build_dataset,
    "normal": normal.build_dataset,
    "wheelchair_heavy": wheelchair_heavy.build_dataset,
    "impossible": impossible.build_dataset,
    "stress": stress.build_dataset,
}

def load_dataset(name: str) -> SampleDataset: ...
```

No serialization format (JSON/YAML/CSV) is introduced (decision D2 confirmed) — a typed Python
builder function needs zero new infrastructure and can never silently drift from the real model
shape the way a hand-maintained schema could. Real serialization is the future `csv-import` stage's
job, applied to real operator data.

## 3. Exact size and purpose of each dataset

| Dataset | Trips | Pairings | Purpose | Construction |
|---|---|---|---|---|
| `tiny` | 5 | 2 | Sanity/demo case, human-inspectable at a glance | Hand-written, literal |
| `normal` | ~30 | ~6 | Representative ordinary operating day | Seeded generator, realistic (bursty, not uniform) pickup-time density |
| `wheelchair_heavy` | ~20-30 | ~6-8 (limited wheelchair-capable) | Deterministic wheelchair capacity/resource pressure | Seeded generator + a proven pigeonhole construction (section 4) |
| `impossible` | ~10 (one trip per case, 2 for the contention pair) | 3 | Independently diagnosable failure/explanation coverage | Hand-written, one trip = one reason |
| `stress` | Start at 100 (see decision D3 — may be reduced after measurement) | Start at 20 | Future performance/regression engineering scenario | Seeded generator, same style as `test_optimizer_benchmark.py` |

## 4. Constraints / explanation cases exercised per dataset

- **`tiny`**: HC1-HC13 all satisfied for every trip (straightforward capacity, one qualification
  mix, one dropoff-window and one plain trip). No exceptions by design — every trip schedulable.
  `ScheduledFactCode.APPOINTMENT_LATENESS` appears at least once, `ASSIGNMENT_IN_MAX_COVERAGE_SCHEDULE`
  on every assignment.
- **`normal`**: varied pickup windows and appointment times, a mix of AMBULATORY/WHEELCHAIR trips
  against a mixed fleet, at least one `DriverQualification` requirement, at least one pairing with
  `end_location=None` (exercising the just-fixed circuit-closure path with a real, non-toy
  scenario). Pickup-window generation is deliberately concentrated into two realistic demand bands
  (a morning and an afternoon band) rather than spread uniformly across the day, matching real
  dial-a-ride demand patterns and giving the dataset a genuine, non-manufactured chance at some
  contention — the actual resulting count is measured and documented after implementation
  (decision D4), never forced.
- **`wheelchair_heavy`**: a proven pigeonhole construction — more simultaneous (same-instant)
  wheelchair-trip pickup demand than wheelchair-capable pairings can serve at that instant,
  guaranteeing at least (demand − capable pairings) of them cannot all be scheduled, regardless of
  solver internals. Plus at least one trip whose `wheelchair_passenger_count` alone exceeds every
  vehicle's `wheelchair_capacity` (a static `INSUFFICIENT_WHEELCHAIR_CAPACITY` case, provable
  independent of timing). Standard AMBULATORY trips fill out the rest so the scenario stays
  realistic, not purely adversarial.
- **`impossible`**: one isolated trip per `UnscheduledReasonCode` member —
  `INSUFFICIENT_SEAT_CAPACITY`, `INSUFFICIENT_WHEELCHAIR_CAPACITY`, `NO_COMPATIBLE_VEHICLE`,
  `NO_QUALIFIED_DRIVER_FOR_VEHICLE`, `TRIP_QUALIFICATION_UNMET`, `MAX_RIDE_TIME_INFEASIBLE`,
  `TRAVEL_ESTIMATE_UNAVAILABLE` (via the new sample-data travel provider's `unavailable_locations`
  support), `NO_FEASIBLE_PAIRING` (an HC8-style unreachable-even-alone case, reusing the pattern
  already proven in `test_optimizer.py`/`test_explanations.py`), and `GLOBAL_SCHEDULING_CONTENTION`
  (a genuine two-trip conflict for one pairing). All nine are achievable cleanly with existing
  interfaces and realistic, understandable scenarios — confirmed at implementation time per
  decision D6; none require inventing fields or exploiting solver quirks.
- **`stress`**: same style as the optimization-quality benchmark tiers (uniform AMBULATORY,
  realistic spread) — performance/regression coverage, not explanation-case coverage. Not intended
  to exercise every HC.

## 5. Travel-time representation strategy

A new, independent, deterministic travel-time provider — `apps/api/sample_data/travel.py`,
structurally satisfying the existing `TravelTimeProvider` protocol (`dispatch_api.travel`) —
haversine-distance-at-fixed-speed, the same physical model `tests/fakes.py`'s
`FakeTravelTimeProvider` already uses, implemented independently so sample-data code never imports
from `apps/api/tests/` (the approved dependency rule). It supports the same
`unavailable_locations` construction parameter for the `impossible` dataset's
`TRAVEL_ESTIMATE_UNAVAILABLE` case. No new third-party dependency.

## 6. Determinism strategy

- `tiny` and `impossible`: fully literal hand-written values — no randomness anywhere, trivially
  deterministic.
- `normal`, `wheelchair_heavy`, `stress`: a `random.Random(FIXED_SEED)` instance created fresh
  inside `build_dataset()` (never a module-level shared RNG), mirroring
  `test_optimizer_benchmark.py`'s already-proven `_build_request` pattern. A fixed `operating_day`/
  `operating_day_timezone="UTC"` — never `datetime.now()` anywhere, matching every existing fixture
  in the repo.
- Every generated dataset gets an explicit `test_..._generation_is_deterministic` test (build
  twice, assert equal `SampleDataset.request`), mirroring `test_optimizer_benchmark.py`'s existing
  determinism test.

## 7. Expected-outcome contract

**Safe to assert exactly:**
- A trip that is statically infeasible by construction (e.g., `passenger_count` exceeding every
  vehicle's `seat_capacity`) is *never* scheduled and its `UnscheduledReasonCode` is exact —
  provable by hand, independent of solver internals or tie-breaking.
- A count derived from a pigeonhole argument (e.g., `wheelchair_heavy`'s simultaneous demand vs.
  wheelchair-capable pairing count) — a mathematical guarantee, not a solver behavior guess.
- `tiny`'s full-schedule outcome (`len(dataset.request.trips)` all scheduled, zero exceptions) —
  safe because the dataset is deliberately constructed with zero contention or infeasibility.
- That a specific reason code appears *somewhere* in a dataset's explanation output (e.g.,
  `impossible`'s nine cases) — a presence check, not a position/count claim.
- Trip/pairing counts, and schedule validity under the real post-solve `evaluate_pairing_sequence`
  verification (i.e., `schedule()` completes without `OptimizerInternalError`) — always assertable
  for every dataset, since that verification is mandatory and unconditional.

**Not safe to assert, and must not be encoded:**
- *Which* specific trip wins a genuine contention tie — assert set membership instead
  (`{scheduled} <= {trip_a, trip_b}` and `len(scheduled & {trip_a, trip_b}) == 1`), exactly the
  pattern already used in `test_optimizer.py`'s `test_more_trips_than_jointly_feasible_max_count_selected`.
- An exact total scheduled count for `normal` derived from anything other than a provable static
  fact — assert a range or a lower bound until the real number is measured at implementation time,
  then document the observed number in the dataset's own module docstring and its
  `sample-data/normal/README.md` (same precedent as the optimization-quality benchmark suite's
  measure-then-document ceilings).
- Any exact `driver_id`/`vehicle_id` pairing for a trip where more than one statically-eligible
  pairing exists and nothing forces a unique winner.
- One exact schedule for `wheelchair_heavy` or `stress` beyond what a pigeonhole/static argument
  proves.

## 8. How datasets should be loaded by future CLI/tests

`sample_data.load_dataset(name)` (or the per-module `build_dataset()`) returns a complete
`SampleDataset` — request, travel-time provider, and expectation together — callable directly from
`apps/api/tests/test_sample_data.py` today, and from any future CLI/demo entry point (not built in
this stage) via a plain `from sample_data import load_dataset`. No parser, no file I/O, no schema
needed for a future caller.

## 9. CI vs. opt-in/benchmark workflows

| Dataset | Tier | Expected cost | Where it runs |
|---|---|---|---|
| `tiny` | fast | well under 0.1s | default `uv run pytest` |
| `normal` | fast | sub-second, extrapolating from the 20-trip/4-pairing benchmark tier (~0.15s) | default `uv run pytest` |
| `wheelchair_heavy` | fast | sub-second, same basis | default `uv run pytest` |
| `impossible` | fast | well under 0.1s (mostly pre-solve rejections, one small solve) | default `uv run pytest` |
| `stress` | slow, measured at implementation time | see decision D3 | `test_sample_data_stress.py`, reusing the existing `benchmark` pytest marker — run explicitly with `-m benchmark` |

No new pytest marker is introduced (decision D5) — `stress` reuses the exact opt-in mechanism
already wired for the Phase 3D benchmark suite.

## 10. Required validation/tests for the dataset files themselves

- Every dataset's `request` passes `validate_scheduling_request` with zero `InputValidationError`s.
- Every dataset's `schedule()` call completes without raising `OptimizerInternalError` (both solve
  phases reach `OPTIMAL`, post-solve verification passes).
- Generated datasets (`normal`, `wheelchair_heavy`, `stress`): determinism test (section 6).
- Per-dataset expected-outcome assertions exactly as scoped in section 7 — no more, no less.
- `impossible`: assert each of the nine intended `UnscheduledReasonCode` values is actually present
  somewhere in `explain_result()`'s output.
- `stress`: only determinism and well-formedness checks run by default; the solve-completes/timing
  checks live in the opt-in `test_sample_data_stress.py`.
- Full existing suite stays green — proof this stage touches no production scheduling/explanation
  code and does not import from `tests/`.

## 11. Allowed paths

- New: `sample-data/README.md` and one `README.md` per dataset under `sample-data/<name>/`.
- New: `apps/api/sample_data/__init__.py`, `types.py`, `travel.py`, `tiny.py`, `normal.py`,
  `wheelchair_heavy.py`, `impossible.py`, `stress.py`
- New: `apps/api/tests/test_sample_data.py`, `apps/api/tests/test_sample_data_stress.py`
- Edit: `apps/api/pyproject.toml` — add `sample_data` to mypy's `files` list (one line; `stress`
  reuses the existing `benchmark` marker unmodified, no other config change)
- This file: `docs/specs/sample-datasets.md`
- No changes to `models.py`, `validation.py`, `travel.py`, `constraints.py`, `optimizer.py`,
  `explanations.py`, `tests/fakes.py`, or any existing test file.

## 12. Verification commands

```bash
cd apps/api && uv run ruff format --check .
cd apps/api && uv run ruff check .
cd apps/api && uv run mypy
cd apps/api && uv run pytest                                        # fast suite, stress excluded
cd apps/api && uv run pytest tests/test_sample_data_stress.py -v -m benchmark   # stress tier, explicit
```

## 13. Decisions (approved)

- **D1 — Directory location. APPROVED WITH MODIFICATION.** The repository-level `sample-data/`
  directory is the canonical identity for these datasets (section 2), not abandoned. Backend Python
  builder code lives under `apps/api/sample_data/` for import ergonomics, but every dataset's name
  and purpose is visibly represented at the `sample-data/` boundary via per-dataset READMEs.
- **D2 — Format and bundle. APPROVED.** Typed Python builders, no JSON/YAML/CSV. Each dataset
  returns a complete `SampleDataset` bundle (request + deterministic travel-time provider +
  expectation + identity), not a bare `SchedulingRequest` (section 2). Sample-data code must not
  import from `apps/api/tests/` — a new, independent travel-time provider replaces
  `FakeTravelTimeProvider` for this purpose (section 5).
- **D3 — `stress` tier sizing. APPROVED WITH A SAFETY RULE.** Build and measure the 100-trip/
  20-pairing candidate first, using the real optimizer. If it reliably reaches `OPTIMAL` within the
  existing per-phase `MAX_SOLVE_SECONDS=30.0` guard and is useful as an opt-in fixture, retain it.
  `MAX_SOLVE_SECONDS` is never raised. If 100/20 approaches/exceeds the guard, becomes unstable, or
  is impractically slow, reduce the committed size to the largest useful size that remains
  comfortably runnable, and report the measurement. 150/30 is not attempted this slice; if 100/20 is
  unexpectedly cheap, growing further requires stopping for approval first, not a unilateral bump.
- **D4 — `normal`'s unscheduled-trip count. APPROVED.** Not guaranteed in advance. Build a realistic
  deterministic scenario (concentrated demand bands, section 4), measure the actual outcome, and
  document it. Never distort the dataset to force a predetermined count.
- **D5 — Marker reuse. APPROVED.** Reuse the existing `benchmark` pytest marker for the stress
  dataset; no new marker.
- **D6 — `impossible` coverage. APPROVED WITH TRUTHFULNESS REQUIREMENT.** All nine
  `UnscheduledReasonCode` values may be covered only if each is producible with a realistic,
  understandable case under the current model — no invented fields, no exploited solver
  implementation quirks, no scenario constructed solely for enum-coverage's sake. If any one case
  cannot be represented naturally at implementation time, that gets reported, not forced.
- **D7 — Scope confirmation. CONFIRMED.** This stage is representative sample datasets and their
  direct validation/tests only. No CLI, API, database, frontend, agents, MCP, CSV import,
  independent validator, routing-provider production work, or new optimizer objectives. No
  HC1-HC13, SO1, SO2, solver-setting, or public optimizer-semantics changes.

**Additional approved requirements:**

1. Every dataset is visibly labelled SYNTHETIC (module docstring, `SampleDataset.description`, and
   the corresponding `sample-data/<name>/README.md`).
2. No real names, addresses, PII, or claims of operator provenance anywhere.
3. Fictional but readable identifiers (e.g. `sample-trip-1`, `Sample Depot A`) — never placeholder
   gibberish, never anything resembling a real address.
4. No exact-assignment overspecification where multiple SO1/SO2-optimal schedules could exist
   (section 7).
5. Expectations assert stable properties (trip/pairing counts, post-solve verification success,
   known static-infeasibility reason codes, known contention cases, scheduled-count bounds when
   provable) — never one arbitrary exact route unless uniqueness is proven.
6. `tiny`/`normal`/`wheelchair_heavy`/`impossible` run in ordinary regression/CI only if their
   measured runtime is reasonable (section 9); if any is not, that gets reported rather than
   silently committed.
7. `stress` stays opt-in via the `benchmark` marker.
8. No changes to HC1-HC13, SO1, SO2, solver settings, or public optimizer semantics.

## Out of scope

- SO3 or any objective change. HC1-HC13, `evaluate_pairing_sequence`, or public-contract changes.
- Application services, HTTP endpoints, persistence, frontend, connectors, or agent/MCP work.
- The independent-validator stage itself (datasets are *for* that future stage, not it).
- Any CLI or demo tool (datasets are made *usable* by one later, not built now).
- Real operator data of any kind, or any field the current domain models do not already support.
- Raising `MAX_SOLVE_SECONDS` to make a larger `stress` size fit.

## Human-stop conditions

Stop before implementation if the plan requires changing HC1-HC13, `evaluate_pairing_sequence`,
SO1/SO2, or solver settings; changing any existing public scheduling or explanation model; adding a
new dependency; or changing product/architecture scope.
