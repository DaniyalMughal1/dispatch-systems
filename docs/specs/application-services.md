# Application Services — Typed Orchestration Over the Deterministic Core

## Status

**Approved with corrections (D1-D10, fingerprint clarifications, correlation-ID rules, error
model, validation gate, and simulation/provider-injection confirmations) — see section 17.**

This is the `docs/BUILD_PLAN.md` `application-services` stage: "Expose validated scheduling use
cases through typed services shared by UI, API, and future tool adapters." It does not add SO3,
does not change HC1-HC13, `evaluate_pairing_sequence`, SO1/SO2, or any existing public model. It
does not add HTTP routes, persistence, approval storage, CSV import, a frontend, auth, agents, MCP,
vendor connectors, billing, or new optimizer objectives.

## Goal

A thin, typed orchestration layer above `optimizer.schedule()`, `independent_validator`, and
`explanations` that becomes the one supported product-facing entry point for consequential
scheduling workflows — deterministic, validation-gated, explicit about side effects, and shaped so a
future HTTP API, CLI, vendor connector, or agent/tool adapter can call the same capability without
duplicating orchestration logic. Business rules stay exactly where they already live; this layer
only sequences calls and adds envelope-level metadata.

## 1. Inventory of existing orchestration/caller code

**No orchestration layer exists today.** Confirmed by direct inspection (`grep -rn "schedule("
src/ sample_data/`): the only calls to `optimizer.schedule()` outside `optimizer.py` itself are
`explanations.py`'s own downstream single-trip mini-resolve (already-approved architecture, strictly
internal to that module, not a product-facing caller). No `services/`, `app/`, or `api/` directory
exists anywhere in the repository.

**The three deterministic-core entry points this stage orchestrates**, exactly as they exist today,
unmodified:

```python
# dispatch_api.optimizer
def schedule(request: SchedulingRequest, travel_time_provider: TravelTimeProvider) -> SchedulingResult: ...
class OptimizerInternalError(Exception): ...

# dispatch_api.independent_validator
def validate_schedule(request, result, travel_time_provider) -> ValidationResult: ...  # pure
def validate_schedule_or_raise(request, result, travel_time_provider) -> None: ...      # fail-loud
class ScheduleValidationError(Exception):
    violations: tuple[ValidationViolation, ...]

# dispatch_api.explanations
def explain_result(request, result, travel_time_provider) -> SchedulingExplanation: ...
class ExplanationInternalError(Exception): ...

# dispatch_api.validation
def validate_scheduling_request(request: SchedulingRequest) -> list[InputValidationError]: ...  # pure, IV1-IV9
```

All four already share the identical calling convention `(request, ..., travel_time_provider)` —
this stage's services follow the same convention rather than inventing a new one.

**Closest existing precedent for a typed bundle**: `apps/api/sample_data/types.py`'s
`SampleDataset` (name, description, request, travel_time_provider, expectation). Not reused
directly (it is deliberately test/demo-only per the sample-datasets spec), but its shape — a request
plus everything needed to run it, bundled together — is the right mental model for this stage's
result types.

**No existing production module currently bypasses this future layer** — there is nothing to
migrate. The policy this spec proposes (section 12) governs *future* code, not a present violation.

## 2. Proposed application package/file structure

New package, alongside `dispatch_api`'s other single-concern modules (`models.py`, `validation.py`,
`travel.py`, `constraints.py`, `optimizer.py`, `explanations.py`, `independent_validator.py`):

```
apps/api/src/dispatch_api/services/
  __init__.py       # exports: generate_schedule, simulate_schedule, every public type and error
  types.py           # CorrelationId, ScheduleCommand, ScheduleMetadata, GenerateScheduleResult,
                       SimulationResult
  errors.py           # ApplicationServiceError hierarchy (section 11)
  fingerprint.py        # compute_input_fingerprint, compute_proposal_fingerprint (section 10)
  scheduling.py          # private _run_pipeline() + public generate_schedule()/simulate_schedule()

apps/api/tests/
  test_services.py    # see section 13
```

Five files, matching this project's established one-concern-per-file granularity — not a deeper
package than the two public capabilities in this stage actually justify (CLAUDE.md §12).
`generate_schedule`/`simulate_schedule` share one file because they share nearly all of their logic
(section 5) and splitting them would create two near-empty files with no independent reason to
change separately.

## 3. Exact typed command/result/error contracts

**Command — one shared type for both capabilities**, since the input data is identical between
"generate for real" and "simulate" (only the caller's *intent*, expressed by which function it
calls, differs — CLAUDE.md §4 requires simulation to be distinguishable from execution, not that
their inputs differ):

```python
CorrelationId = NewType("CorrelationId", str)

@dataclass(frozen=True)
class ScheduleCommand:
    request: SchedulingRequest
    correlation_id: CorrelationId | None = None  # caller-supplied; auto-generated if None
```

`travel_time_provider` is **not** part of the command — it is an infrastructure dependency, passed
as a separate function argument, exactly matching `schedule()`/`validate_schedule()`/
`explain_result()`'s own existing convention (section 8).

**Result — metadata separated from payload**, one private shared base to avoid literal duplication
between two genuinely distinct public types:

```python
@dataclass(frozen=True)
class ScheduleMetadata:
    correlation_id: CorrelationId
    generated_at: datetime
    objective_set: str              # "dispatch-scheduling-so1-so2-v1" -- see section 13
    input_fingerprint: str          # section 10
    proposal_fingerprint: str       # section 10

@dataclass(frozen=True)
class _SchedulingOutcome:
    metadata: ScheduleMetadata
    schedule: SchedulingResult          # the real, unmodified optimizer output
    validation: ValidationResult        # the real, unmodified validator output (always .valid is True to reach here -- failure raises, section 6)
    explanation: SchedulingExplanation  # the real, unmodified explanation output

@dataclass(frozen=True)
class GenerateScheduleResult(_SchedulingOutcome):
    """A candidate operational proposal. Later stages (approval-workflow) may bind an approval
    to this result's metadata.proposal_fingerprint. Never persisted by this stage."""

@dataclass(frozen=True)
class SimulationResult(_SchedulingOutcome):
    """Side-effect-free, safe to call repeatedly, never operationally binding. Distinguishable
    at the type level from GenerateScheduleResult so no future code can mistake a simulation
    for a real proposal by construction, not just by convention."""
```

`schedule`/`validation`/`explanation` are the **exact, unmodified objects** the deterministic core
produced — this layer never re-derives, flattens, or duplicates their content (avoids exactly the
`SchedulingRequest`/`SchedulingResult` duplication the task warns against). Only envelope-level
metadata is new.

**Errors**: see section 11.

## 4. Generate-schedule flow

```python
def generate_schedule(
    command: ScheduleCommand, travel_time_provider: TravelTimeProvider
) -> GenerateScheduleResult:
    outcome = _run_pipeline(command, travel_time_provider)
    return GenerateScheduleResult(
        metadata=outcome.metadata, schedule=outcome.schedule,
        validation=outcome.validation, explanation=outcome.explanation,
    )
```

`_run_pipeline` (private, shared with `simulate_schedule`, section 5) executes the approved 8-step
gate, in strict order, wrapped in one outer boundary catch (any non-`ApplicationServiceError`
exception becomes `UnexpectedApplicationServiceError`, section 11):

1. Resolve `correlation_id` (caller-supplied or freshly generated, section 9). A blank/whitespace
   caller-supplied value raises `InvalidScheduleCommandError` immediately, before any other step.
2. Call `validate_scheduling_request(command.request)` (IV1-IV9). Any `InputValidationError` →
   raise `InvalidScheduleCommandError` (section 11) — **before** the optimizer ever runs. This
   stage is the first point in the whole system that enforces "no unvalidated request reaches the
   optimizer" as a boundary rule rather than a documented caller obligation
   (`schedule()`'s own docstring: "must already have passed validate_scheduling_request").
3. Call `optimizer.schedule(command.request, travel_time_provider)`. `OptimizerInternalError` →
   raise `ScheduleGenerationFailedError` (section 11), preserving the original exception as `cause`.
4. Call `independent_validator.validate_schedule_or_raise(command.request, result,
   travel_time_provider)` directly. `ScheduleValidationError` → raise
   `ScheduleValidationFailedError` (section 11) carrying the real violations (step 5: **stop here on
   failure** — no `GenerateScheduleResult`/`SimulationResult` can exist without passing this gate,
   section 6). On success, construct `ValidationResult(valid=True, violations=())` locally (not a
   re-derivation of business logic — reaching this line already proves that state, per
   `validate_schedule_or_raise`'s own documented contract).
5. (stop-on-failure, folded into step 4 above, matching the approved gate's own step numbering.)
6. Call `explanations.explain_result(command.request, result, travel_time_provider)` — only
   reachable after step 4 succeeds. `ExplanationInternalError` → raise
   `ExplanationGenerationFailedError` (section 11).
7. Compute `generated_at` (UTC, tz-aware), `input_fingerprint`, and `proposal_fingerprint`
   (section 10), and assemble `ScheduleMetadata`.
8. Return the private `_PipelineOutcome` (metadata, schedule, validation, explanation) for the
   public function to wrap into its own named result type.

`input_fingerprint` is computed at step 7, alongside the rest of the metadata bundle — **not**
attached to any error raised at steps 1-6 (section 11 explains why: only `correlation_id` is
required on every error by the approved error model, and computing a fingerprint out of the gate's
defined order to attach it to an early failure was rejected as unnecessary complexity).

**No persistence anywhere in this flow** — matches the task's explicit instruction. Nothing is
written; the result is returned to the caller and nothing else happens.

## 5. Simulation/dry-run flow

**What simulation means now, precisely**: at this stage, `generate_schedule` and `simulate_schedule`
execute the **identical** pipeline (steps 1-8 above) — there is no persistence, approval, or
execution layer yet for a "real" generate to reach that a "simulation" would need to skip. The
distinction is entirely at the **type level and the caller-intent level**, not the code-path level:

```python
def simulate_schedule(
    command: ScheduleCommand, travel_time_provider: TravelTimeProvider
) -> SimulationResult:
    outcome = _run_pipeline(command, travel_time_provider)
    return SimulationResult(
        metadata=outcome.metadata, schedule=outcome.schedule,
        validation=outcome.validation, explanation=outcome.explanation,
    )
```

**What simulation will mean later**: once persistence/approval/execution exist,
`generate_schedule`'s result becomes eligible to be *bound* to an approval (via
`metadata.proposal_fingerprint`) and eventually executed; `simulate_schedule`'s result never is —
enforced then by which downstream capability accepts which result type (a future
`request_approval(GenerateScheduleResult)` signature simply cannot accept a `SimulationResult`).
That enforcement doesn't need to be built now; the type distinction already in place today is what
makes it possible to add later without a breaking change.

**No fake persistence abstraction is added** to make "no writes" look sophisticated (per the task's
explicit instruction) — the honest, complete statement of the guarantee is: there is no
database/file/network-mutating code anywhere in `dispatch_api.services`, so there is structurally
nothing for either function to write to. This is verified by code review and by a repeatability
test (section 13), not by a simulated no-op persistence layer.

**Required semantics, confirmed**: no writes (nothing exists to write to); no approval-state changes
(no approval state exists yet); no external operational side effects (no connector/dispatch calls
exist anywhere in this package); safe to call repeatedly (pure function of `command` +
`travel_time_provider`, proven by the determinism test in section 13); same deterministic core as
real generation (literally the same `_run_pipeline` call).

## 6. Independent-validation gate

This stage's structural mechanism for the carried-forward `docs/BUILD_PLAN.md` requirement ("wire
independent validation into every consequential schedule-generation workflow so an invalid schedule
cannot proceed..."):

- `_run_pipeline` is the **only** place either public function obtains a `SchedulingResult`, and it
  is the **only** function permitted to construct a `GenerateScheduleResult`/`SimulationResult`
  (both public functions are pure one-line wrappers around it).
- Step 5 of the pipeline (section 4) always runs, always before the explanation step, and its
  failure path (`not validation.valid`) always raises — there is no branch that returns a
  success-shaped envelope after a failed validation. This means a `GenerateScheduleResult`'s or
  `SimulationResult`'s mere *existence* is already proof that `independent_validator.validate_schedule`
  ran and returned `valid=True` for that exact `(request, schedule)` pair — "make illegal states
  unrepresentable," not a runtime check a caller could accidentally skip.
- The pipeline calls `validate_schedule_or_raise` directly, per the approved requirement to use it
  (or an equivalently strict implementation). On success (no exception), the pipeline constructs
  `ValidationResult(valid=True, violations=())` itself for the result envelope — this is not a
  re-derivation of any business logic, only knowledge of `validate_schedule_or_raise`'s own
  documented contract (it raises `ScheduleValidationError` for exactly the cases where
  `validate_schedule` would return `valid=False`; reaching the line after the call already proves
  `valid=True, violations=()`), and avoids a second, redundant validation call purely to obtain a
  result object.
- **Future callers must consume this service rather than calling `optimizer.schedule()` directly**
  — see section 12 for the exact policy and why it isn't enforced by a runtime/lint check yet.

## 7. Explanation boundary

`explain_result()` is called **only** after step 5's validation gate passes (section 4, step 6) —
never before, never in parallel, never on a result that failed validation. This is a direct,
literal sequencing requirement in `_run_pipeline`'s control flow (not a convention callers must
remember) and is directly tested (section 13: "explanations run only after successful validation").
This layer never generates, modifies, or supplements an explanation fact itself — it only calls the
existing, unmodified `explain_result()` and passes its output through unchanged, matching
`explanations.py`'s own established rule that it is "strictly downstream of `schedule()`" and "no
LLM generates or modifies a fact."

## 8. Travel-provider injection/composition

Both public functions take `travel_time_provider: TravelTimeProvider` as an explicit parameter —
**this package never constructs `GoogleRoutesTravelTimeProvider` (or any concrete provider)
internally**, anywhere. This directly satisfies "avoid constructing `GoogleRoutesTravelTimeProvider`
deep inside business logic" — the business logic (`_run_pipeline`) only ever sees the `TravelTimeProvider`
Protocol, exactly as `optimizer.py`/`constraints.py`/`independent_validator.py` already do.

**Provider construction/factory selection belongs to a future composition root** (a CLI entrypoint,
an API application-startup module, or a test fixture) — **not** to this stage. No factory,
environment-variable-reading, or provider-selection code is added anywhere in `dispatch_api.services`
in this stage. Default CI continues using `FakeTravelTimeProvider`/`SampleTravelTimeProvider`
exactly as every existing test already does — `dispatch_api.services`' own tests inject them
directly, the same way `test_optimizer.py`/`test_independent_validator.py` already do.

## 9. Correlation/request ID design

- **Type**: `CorrelationId = NewType("CorrelationId", str)`, matching the existing
  `TripId`/`DriverId`/`VehicleId` `NewType` convention in `models.py`.
- **Who creates it**: `_run_pipeline`, if `command.correlation_id` is `None`.
- **Caller may supply one**: yes, via `ScheduleCommand.correlation_id`. Validation rule: a
  caller-supplied value must be a non-empty, non-whitespace-only string — no format requirement
  beyond that (a future HTTP caller may want to reuse an upstream trace/request ID in whatever
  format it already has). A blank/whitespace-only supplied value raises `InvalidScheduleCommandError`
  immediately, before any other pipeline step.
- **Generation strategy when not supplied**: `uuid.uuid4()` (random) — **not** derived from the
  request's content. This is a deliberate, important distinction from the fingerprints (section 10):
  a correlation ID identifies *this specific invocation*, so two identical requests submitted twice
  must get two *different* correlation IDs (proving they were separate calls) while getting the
  *same* `input_fingerprint` (proving identical content). Conflating the two would make it
  impossible to tell "the same request submitted twice" from "one request, one call."
- **Propagation**: appears on `ScheduleMetadata.correlation_id` for every successful result, **and**
  on every raised `ApplicationServiceError` (section 11) — a caller can correlate a failure back to
  its originating call exactly as easily as a success.
- **No persistence requirement**: confirmed, purely an in-memory/response-envelope value this stage.
- **No distributed tracing infrastructure**: confirmed — a plain string, no span propagation, no
  OpenTelemetry dependency, nothing beyond what's described above.

## 10. Proposal/input fingerprint design

**Two SHA-256 hex digests**, computed over an explicit canonical serialization — **not** Python's
built-in `hash()`, which is seeded randomly per-process for strings by default (`PYTHONHASHSEED`)
and therefore unsuitable for anything compared across separate runs or processes, even though
several existing domain types already implement `__hash__` for in-process dict/set bookkeeping
(`models.py`'s `_fields_hash`) — a different, narrower purpose. Also never `repr()` or `pickle`,
both implementation/version-dependent.

```python
FINGERPRINT_SCHEMA_VERSION = "v1"
OBJECTIVE_SET_IDENTIFIER = "dispatch-scheduling-so1-so2-v1"

def compute_input_fingerprint(
    request: SchedulingRequest, *, fingerprint_schema_version: str = FINGERPRINT_SCHEMA_VERSION
) -> str: ...

def compute_proposal_fingerprint(
    input_fingerprint: str,
    result: SchedulingResult,
    *,
    objective_set: str = OBJECTIVE_SET_IDENTIFIER,
    fingerprint_schema_version: str = FINGERPRINT_SCHEMA_VERSION,
) -> str: ...
```

`fingerprint_schema_version`/`objective_set` are keyword parameters (with the real constants as
defaults) rather than hardcoded literals inside the function bodies — this makes both directly
testable (call with a different value, assert a different fingerprint) without monkeypatching a
module constant, and is the mechanism that satisfies "fingerprint schema/version participates in
canonical identity" (test #17) and "proposal fingerprint includes the objective-set identifier
semantics" (test #16).

**Canonicalization** (`fingerprint.py`, pure stdlib — `dataclasses`, `enum`, `datetime`, `json`,
`hashlib`, no new dependency): a small recursive function converts any dataclass to a
field-name-keyed dict, any `Enum` to its `.value`, any `datetime`/`date` to `.isoformat()`, any
`set`/`frozenset` to a **sorted** list (set iteration order is not guaranteed stable across
processes/versions), and any `dict` to a dict with sorted, stringified keys (dict insertion order,
while stable within one Python version, is not treated as semantically meaningful here either) —
then `json.dumps(..., sort_keys=True, separators=(",", ":"))` produces a canonical string, hashed
with SHA-256. List/tuple order is preserved (not sorted) — a `Trip` list's order is part of its
actual value, unlike a `set`/`dict`'s iteration order, which has no inherent meaning.

**`compute_input_fingerprint`'s exact semantics**: fingerprints the canonical `SchedulingRequest`
content **only** — independent of `correlation_id` and `generated_at` (neither is ever passed into
either fingerprint function; there is structurally no way for either to influence the digest),
stable across processes and dict/set iteration order.

**Explicit limitation, stated honestly, not glossed over**: this does **not** represent a complete
external "data version." It fingerprints exactly what its name says — the `SchedulingRequest`
content supplied to this service — and nothing more. It does **not** include a persisted routing
snapshot, provider cache contents, vendor response provenance, or external database versioning,
because none of that infrastructure exists yet. A future persistence/audit stage that wants a
complete reproducibility record must extend the operational record with that external-data/routing
provenance explicitly; this fingerprint alone must never be presented as already providing it.

**`compute_proposal_fingerprint`'s exact semantics**: binds, at minimum, the fingerprint schema
version, the `input_fingerprint`, the accepted objective-set identifier, and the canonical
`SchedulingResult` content (assignments + exceptions). Deliberately excludes `correlation_id`,
`generated_at`, and any transient logging metadata — the same request producing the same schedule
under the same objective semantics always yields the same proposal fingerprint; any changed
assignment, timing, or exception changes it.

**Exactly what both prove, stated precisely — no more**:

- `compute_input_fingerprint(a) == compute_input_fingerprint(b)` proves `a` and `b` are
  content-identical `SchedulingRequest` values, independent of object identity, field order, or
  process/run.
- `compute_proposal_fingerprint` additionally proves the **exact same schedule** was produced from
  that exact input under the same objective semantics and fingerprint schema.
- **What it does not prove**: non-repudiation, tamper-evidence against a malicious actor, or
  cryptographic authenticity. It is a content-identity digest, safe to use later as a dedup/binding
  key for an approval mechanism ("this approval is valid only for proposal fingerprint X; if the
  input or result changes even slightly, the fingerprint changes and the approval no longer
  matches" — CLAUDE.md §5's "materially changed or stale proposals require new approval"). It is
  **not** a security control, a digital signature, tamper evidence, authentication, or
  authorization, and must never be presented as one. No signing key, HMAC, or persistence is added
  this stage — SHA-256 over canonical content is the entire mechanism.

**Why an explicit schema version, even though D7 declines a public contract-version field**: if
canonicalization ever changes (a field added/removed/reshaped), an old and a new fingerprint must
never silently claim the same semantics. `FINGERPRINT_SCHEMA_VERSION` is included in **both**
fingerprints' preimages specifically to guarantee that — this is an internal fingerprint-format
concern, distinct from the public `ScheduleCommand`/`GenerateScheduleResult` contract shapes, which
remain unversioned per D7.

## 11. Error mapping

```python
class ApplicationServiceError(Exception):
    """Base class for every typed application-service error. Never raised directly. Every
    subclass carries correlation_id (the one field the approval explicitly requires on every
    application-level error) so a caller can correlate any failure back to its originating
    call."""

    def __init__(self, message: str, *, correlation_id: CorrelationId) -> None: ...

class InvalidScheduleCommandError(ApplicationServiceError):
    """command.request failed IV1-IV9 input validation, or command.correlation_id was supplied
    but blank/whitespace-only. Carries `errors: tuple[InputValidationError, ...]` (empty for
    the correlation-id case) -- the real structured IV codes, never flattened into one
    message."""

class ScheduleGenerationFailedError(ApplicationServiceError):
    """optimizer.schedule() raised OptimizerInternalError -- a solver/modeling bug, never a
    legitimate scheduling infeasibility (which is SchedulingException data, not an exception).
    Carries `cause: OptimizerInternalError`."""

class ScheduleValidationFailedError(ApplicationServiceError):
    """independent_validator found the produced schedule invalid -- the fail-loud gate (section
    6) tripped. Carries `violations: tuple[ValidationViolation, ...]`, the real, typed,
    machine-readable violations -- never a flattened message."""

class ExplanationGenerationFailedError(ApplicationServiceError):
    """explanations.explain_result() raised ExplanationInternalError -- a modeling-assumption
    bug (optimizer.py started emitting a violation type explanations.py doesn't know), reached
    only after successful validation. Carries `cause: ExplanationInternalError`."""

class UnexpectedApplicationServiceError(ApplicationServiceError):
    """Boundary catch-all for a truly unanticipated exception from any pipeline step -- never
    used to hide a known, typed failure above; only wraps something genuinely unexpected, and
    always preserves the original exception as `cause`. Exists so a future HTTP/API layer has
    exactly one exception type it must always be prepared to catch, never a raw, unclassified
    exception leaking through."""
```

**`input_fingerprint` is deliberately not carried on error types** — the approved error model
requires only `correlation_id` on every error; attaching a fingerprint would require deciding
exactly when in a *failed* pipeline run it becomes available, which the approved 8-step gate
ordering (section 6) does not specify (fingerprints are computed at step 7, after explanations
succeed — an error raised at any earlier step has no natural fingerprint to attach without
computing it out of order). Keeping errors to `correlation_id` only avoids that ambiguity entirely;
fingerprints appear exclusively on successful `ScheduleMetadata`.

**No dedicated `TravelDataUnavailableError`** — investigated, not assumed: `TravelTimeUnavailableError`
never escapes `schedule()`/`validate_schedule()` as a raised exception. `constraints.py`'s
`resolve_travel_estimate` already catches it at the source and returns a `ConstraintViolation`
(`TRAVEL_ESTIMATE_UNAVAILABLE`); every call site in `optimizer.py`, `independent_validator.py`
already goes through that translation. By the time this layer's pipeline runs, unavailable travel
data is always already **data** — inside `SchedulingResult.exceptions` and (if validation somehow
still flagged it, which it also expresses as data) `ValidationResult.violations` — never a raised
exception this layer needs to catch. A provider **misconfiguration** (e.g.
`GoogleRoutesTravelTimeProvider`'s `MissingApiKeyError`) fails at provider construction time, in the
future composition root, *before* `generate_schedule`/`simulate_schedule` is ever called — outside
this layer's own error boundary by construction (section 8).

**No raw vendor/HTTP internals ever reach a caller**: confirmed by the chain above — nothing in
`dispatch_api.services` imports `httpx`, `dispatch_api.production_travel`, or any vendor-specific
type; every error this layer can raise is one of the five types above, each wrapping only
already-typed domain/application data.

## 12. Direct optimizer-call policy

**Current state, confirmed by inspection (section 1)**: no product-facing module calls
`optimizer.schedule()` directly today. `explanations.py`'s downstream mini-resolve is the one
existing exception, and it is not product-facing (it's an internal implementation detail of
`explain_result()`, already-approved architecture, unaffected by this stage).

**Policy for future code**: any product-facing caller (a future HTTP API handler, CLI command,
vendor connector, or agent/tool adapter) must call `dispatch_api.services.generate_schedule`/
`simulate_schedule`, never `optimizer.schedule()` directly. Tests and benchmarks that legitimately
test the optimizer in isolation (`test_optimizer.py`, `test_optimizer_benchmark.py`,
`test_sample_data*.py`, `test_independent_validator.py`, `test_explanations.py`) are explicitly
**exempt** — they test the deterministic core's own behavior and must keep calling `schedule()`
directly; this policy governs product-facing orchestration, not the core's own test suite.

**Not enforced by a runtime or static check in this stage** — there is currently no product-facing
caller to test against (no API/CLI exists yet), so a bypass-prevention test would have no real
target and would be testing a hypothetical rather than actual code (matching the task's own
"without brittle source scanning" caution). This becomes concretely testable once the first
API/CLI stage adds a real caller; that stage's own spec should include the enforcement test. This
spec records the policy in `docs/PROJECT_DECISIONS.md` (section 17 approval) so it is binding when
that caller is built, not forgotten between stages.

## 13. Testing plan

New file: `apps/api/tests/test_services.py`, local builder-function convention matching every other
test file in this project (not imported elsewhere). Mapped to the 21 approved required items:

1. **`generate_schedule` happy path**: a small hand-built valid command (mirroring `tiny`'s shape)
   returns a `GenerateScheduleResult` with `validation.valid is True`, a real `schedule` with
   assignments, and a real `explanation`.
2. **`simulate_schedule` happy path**: same fixture, asserts a `SimulationResult` (not a
   `GenerateScheduleResult` — `isinstance` check both ways) with equivalent content.
3. **Validator always invoked before explanations**: monkeypatch both
   `independent_validator.validate_schedule_or_raise` and `explanations.explain_result` (as imported
   into `dispatch_api.services.scheduling`) with spies appending to one shared call-order list; call
   `generate_schedule`; assert the validator spy appears before the explanation spy.
4. **Forced validation failure prevents explanation generation**: monkeypatch the validator spy to
   raise `ScheduleValidationError`; assert the explanation spy was **never called**.
5. **Forced validation failure cannot return a successful result**: same setup as (4); assert
   `ScheduleValidationFailedError` is raised (not a result value) and carries the exact violations.
6. **Optimizer/internal failure maps correctly**: monkeypatch `schedule` to raise
   `OptimizerInternalError`; assert `ScheduleGenerationFailedError` is raised with `.cause` set to
   the exact original exception and `.correlation_id` set to the call's resolved correlation ID.
7. **Explanation failure maps correctly**: monkeypatch `explain_result` to raise
   `ExplanationInternalError`; assert `ExplanationGenerationFailedError` is raised with the real
   cause and the correct `.correlation_id`, only after a real, successful validation already ran.
8. **Caller-supplied correlation ID preserved**: supply an explicit `correlation_id`; assert it
   appears unchanged on `result.metadata.correlation_id`.
9. **Auto-generated correlation ID exists and is valid**: omit `correlation_id`; assert the result's
   `metadata.correlation_id` is a non-empty string parseable as a UUID (`uuid.UUID(value)` does not
   raise).
10. **`generated_at` is timezone-aware UTC**: assert `result.metadata.generated_at.tzinfo is not None`
    and its UTC offset is zero.
11. **`correlation_id` does not change `input_fingerprint`**: two commands with identical `request`
    but different explicit `correlation_id` values produce identical `input_fingerprint`s.
12. **`generated_at` does not change fingerprints**: call `generate_schedule` twice with an
    identical command (same explicit `correlation_id`) at two different real wall-clock moments;
    assert `input_fingerprint`/`proposal_fingerprint` are identical despite `generated_at` differing.
13. **Canonical input fingerprint is stable across order-independent representations**: two
    `SchedulingRequest`s built with an identical `Trip.required_driver_qualifications` set (or
    `vehicle_type_compatibility` dict) constructed via different insertion orders produce the
    identical `input_fingerprint`, proving set/dict iteration order never leaks into the digest.
14. **A meaningful `SchedulingRequest` change changes `input_fingerprint`**: change one field (e.g.
    `passenger_count`) between two otherwise-identical requests; assert different fingerprints.
15. **A meaningful `SchedulingResult` change changes `proposal_fingerprint`**: call
    `compute_proposal_fingerprint` directly on two different hand-built `SchedulingResult` values
    with the same `input_fingerprint`; assert different digests.
16. **Proposal fingerprint includes the objective-set identifier semantics**: call
    `compute_proposal_fingerprint` twice with the same `input_fingerprint`/`result` but different
    `objective_set` keyword values; assert different digests.
17. **Fingerprint schema/version participates in canonical identity**: call both
    `compute_input_fingerprint` and `compute_proposal_fingerprint` with different
    `fingerprint_schema_version` keyword values (same content otherwise); assert different digests.
18. **Simulation performs no external writes/side effects**: call `simulate_schedule` twice with an
    identical command (same explicit `correlation_id`); assert the two `SimulationResult`s are
    equal — no persistence-layer assertion is possible or needed, since none exists (section 5).
19. **Fast-tier sample dataset integration**: parametrized over `tiny`/`normal`/`wheelchair_heavy`/
    `impossible` (`sample_data.load_dataset(name)`), asserting `generate_schedule` succeeds and
    `result.validation.valid is True` for each — mirrors the integration pattern already established
    in `test_independent_validator.py`.
20. **Provider injection without constructing the production provider**: a minimal custom stub class
    implementing only the `TravelTimeProvider` Protocol (not `FakeTravelTimeProvider`/
    `SampleTravelTimeProvider`, and never importing `dispatch_api.production_travel`) is accepted
    and used correctly by `generate_schedule` — proves the function depends on the Protocol only.
21. **No direct product-facing optimizer bypass introduced by this stage**: **not** added as a
    source-grep/static test — no genuinely maintainable mechanism exists yet (no real product-facing
    caller to test against, section 12). Confirmed instead by the inventory in section 1 (no
    violation exists to test against) and recorded as a policy in `docs/PROJECT_DECISIONS.md`,
    binding for the future stage that adds the first real caller.

**Additional, not separately numbered above**: blank/whitespace-only supplied `correlation_id`
raises `InvalidScheduleCommandError` before any other pipeline step runs (assert `schedule`/
`validate_schedule_or_raise`/`explain_result` were never called).

**`stress` dataset**: **not included in default CI**, per D9 — no HC-diversity or
orchestration-specific behavior would be newly exercised by the larger dataset (this layer's own
logic is O(1) relative to schedule size; it just calls three existing functions once each), so the
~18s cost isn't justified. One optional `pytest.mark.benchmark`-marked parity test may be added if
trivial, mirroring the precedent from `independent_validator`'s own stress integration test — not
required for stage completion.

## 14. File-by-file implementation plan

- New: `apps/api/src/dispatch_api/services/__init__.py`, `types.py`, `errors.py`, `fingerprint.py`,
  `scheduling.py` (sections 2-11).
- New: `apps/api/tests/test_services.py` (section 13).
- No changes to `models.py`, `validation.py`, `travel.py`, `constraints.py`, `optimizer.py`,
  `independent_validator.py`, `explanations.py`, `sample_data/`, `production_travel/`, or any
  existing test file.
- No `pyproject.toml` change needed — `[tool.mypy] files` already includes `"src"`, covering any new
  module under `apps/api/src/dispatch_api/` automatically; no new dependency is introduced.

## 15. Allowed paths

- New: `apps/api/src/dispatch_api/services/*.py`
- New: `apps/api/tests/test_services.py`
- This file: `docs/specs/application-services.md`
- No changes to `models.py`, `validation.py`, `travel.py`, `constraints.py`, `optimizer.py`,
  `independent_validator.py`, `explanations.py`, `sample_data/`, `production_travel/`,
  `pyproject.toml`, or any existing test file.

## 16. Verification commands

```bash
cd apps/api && uv run ruff format --check .
cd apps/api && uv run ruff check .
cd apps/api && uv run mypy
cd apps/api && uv run pytest                                    # fast suite, stress excluded
cd apps/api && uv run pytest tests/test_services.py -v -m benchmark  # only if D9 adds a stress parity test
```

## Approval questions (decided)

- **D1 — APPROVED.** Package name `dispatch_api.services`. Kept thin/orchestration-only — must not
  absorb HC1-HC13, SO1/SO2, routing-vendor logic, explanation-generation logic, persistence, HTTP
  concerns, UI concerns, or agent-specific behavior.
- **D2 — APPROVED.** One shared `ScheduleCommand(request, correlation_id=None)` for both
  `generate_schedule` and `simulate_schedule`. No separate `GenerateScheduleCommand`/
  `SimulationCommand` while their inputs are genuinely identical; a future divergence in
  execution/persistence semantics would be its own, separately-approved contract change.
- **D3 — APPROVED.** Distinct public `GenerateScheduleResult`/`SimulationResult` types sharing a
  private `_SchedulingOutcome` base to avoid field duplication — the type distinction matters so a
  future approval/execution workflow can never accidentally treat a simulation as an operationally
  generated proposal. No fake runtime behavior was added to make them different today; the
  difference is structural (type identity), not behavioral.
- **D4 — APPROVED.** No `TravelDataUnavailableError` or other dead application-level error type.
  `TravelTimeUnavailableError` is already fully absorbed into typed `SchedulingResult`/
  `ValidationResult` data before this layer runs (section 11) — confirmed by inspection, not
  assumed.
- **D5 — APPROVED WITH REQUIRED FINGERPRINT CLARIFICATIONS.** SHA-256 over explicit canonical
  serialization (section 10), with the two fingerprints' semantics precisely separated:
  `input_fingerprint` represents the canonical `SchedulingRequest` content only — independent of
  `correlation_id`/`generated_at`, stable across processes and set/dict iteration order, and
  explicitly **not** a claim of a complete external "data version" (no routing snapshot, provider
  cache, vendor provenance, or database versioning — that infrastructure doesn't exist yet).
  `proposal_fingerprint` binds the fingerprint schema version, `input_fingerprint`, the accepted
  objective-set identifier, and canonical `SchedulingResult` content — never `correlation_id`,
  `generated_at`, or transient logging metadata. Neither is a signature, tamper evidence,
  authentication, or authorization; no cryptographic signing is added this stage.
- **D5b — FINGERPRINT_SCHEMA_VERSION added.** An explicit internal fingerprint-format version
  (`"v1"`) is included in both fingerprints' preimages, distinct from any public contract-version
  concern (D7) — so a future canonicalization change can never silently produce a fingerprint that
  claims the same semantics as an old one.
- **D6 — APPROVED.** No idempotency keys this stage — there are no writes, persistence operations,
  or external side effects to deduplicate. Deferred to the future API/persistence/consequential-write
  layer.
- **D7 — APPROVED WITH THE FINGERPRINT EXCEPTION.** No generic public `contract_version` field on
  any command/result type — the service types can evolve under normal versioned API work later.
  Fingerprint canonicalization gets its own explicit internal schema/version (D5b) specifically
  because fingerprints may later be persisted or used for approval binding, a narrower and more
  concrete need than a general contract-version field.
- **D8 — APPROVED WITH BETTER SEMANTICS.** `ScheduleMetadata.objective_set` is a stable identifier,
  `"dispatch-scheduling-so1-so2-v1"` — not the looser `"SO1+SO2"` label originally proposed, since
  this value participates in proposal-fingerprint identity. Truthfully identifies the current, only
  accepted objective set (no SO3); changing the accepted objective semantics later requires a new
  identifier.
- **D9 — APPROVED.** No `stress` in default CI. An opt-in `benchmark`-marked service parity test is
  allowed if trivial, but not required for stage completion. Required integration coverage:
  `tiny`/`normal`/`wheelchair_heavy`/`impossible`.
- **D10 — APPROVED WITH MODIFICATION.** The direct-call policy is recorded now as an
  architecture/governance rule in `docs/PROJECT_DECISIONS.md`: future product-facing callers
  (HTTP/API routes, CLI product workflows, UI backend operations, vendor-connector-triggered
  workflows, agent/MCP/tool adapters) must use `dispatch_api.services`, never call
  `optimizer.schedule()` directly. Direct calls remain allowed in optimizer unit tests, benchmarks,
  solver-specific engineering tools/tests, and other explicitly internal deterministic-core testing.
  No brittle source-grep/static enforcement test is added yet, since no real product-facing caller
  exists — that enforcement is added when the first one is built.

**Correlation ID — approved rules**: UUID4 by default; caller may supply one; resolved at the very
start of the service call; every application-level error raised after service entry carries it;
every successful result carries it; it must not affect deterministic scheduling and must not affect
input/proposal fingerprints (structurally guaranteed — neither fingerprint function accepts it as
an input). Simple non-blank validation only — no distributed tracing.

**`generated_at` — approved**: a timezone-aware UTC timestamp, metadata only — must not affect
optimizer behavior, simulation behavior, or fingerprints (structurally guaranteed the same way).

**Error model — approved**: typed application-level failures for input-validation failure,
optimizer/internal scheduling failure, independent schedule-validation failure, and
explanation/internal explanation failure (section 11), each preserving the real underlying cause
where one exists. Every error carries `correlation_id`. No raw Google/httpx/vendor internals are
exposed; no failure is flattened into one generic exception; no application error is manufactured
for a condition already represented as valid scheduling-exception/result data (D4).

**Validation gate — approved, required**: both `generate_schedule` and `simulate_schedule` follow
the 8-step order in section 4/6, using `validate_schedule_or_raise()` directly. Explanations never
execute if independent validation fails. No successful `GenerateScheduleResult`/`SimulationResult`
can exist for a result that failed independent validation.

**Simulation — approved**: side-effect-free; `generate_schedule`/`simulate_schedule` are
intentionally mechanically equivalent at this stage since persistence/execution doesn't exist yet.
No fake write layers, fake transaction objects, or no-op `dry_run` flags were added. The type
distinction (D3) is what lets future execution/approval flows evolve safely, not any runtime
behavior difference today.

**Travel-provider injection — approved**: `TravelTimeProvider` is passed into the service; no
concrete provider (`GoogleRoutesTravelTimeProvider` or otherwise) is constructed inside
`dispatch_api.services`. Provider/config composition belongs to a future bootstrap/API/
dependency-injection boundary. Tests use `FakeTravelTimeProvider`/`SampleTravelTimeProvider` and a
minimal Protocol-only stub (section 13, test 20).

**Audit/metadata scope — approved**: only `correlation_id`, `generated_at`, `objective_set`,
`input_fingerprint`, and `proposal_fingerprint` are included. No provider provenance, cache-hit
status, routing-snapshot ID, database data version, user identity, approval identity, or agent
identity — none of that exists at this layer yet. A future persistence/audit stage extending the
operational record with external-data/routing provenance is required before any claim of complete
reproducibility (section 10's explicit limitation).

## Out of scope

- SO3 or any objective change. HC1-HC13 or `evaluate_pairing_sequence` semantic changes.
- HTTP/FastAPI routes, database/persistence, approval storage, CSV import, frontend, auth,
  agents/MCP, vendor connectors, billing, live GPS, or dynamic re-optimization.
- Provider construction/factory/composition-root code (section 8) — deferred to the future
  API/CLI stage.
- A direct-bypass architecture test (section 12/13) — deferred until a real product-facing caller
  exists.
- Cryptographic signing or persistence for the proposal fingerprint (section 10) — content-identity
  hashing only.

## Human-stop conditions

Stop before implementation if the plan requires changing HC1-HC13, `evaluate_pairing_sequence`,
SO1/SO2, or solver settings; changing any existing public scheduling/validation/explanation model;
adding a new dependency; constructing a concrete `TravelTimeProvider` implementation inside this
package; or changing product/architecture scope.
