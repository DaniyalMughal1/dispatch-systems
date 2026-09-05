# Dispatch Systems — Representative Sample Datasets

**SYNTHETIC ENGINEERING DATA. Not real operator data.** Every dataset in this directory is
fictional, deterministic, and clearly labelled as such — never derived from a real transportation
operator, route, driver, or passenger.

This directory is the canonical, repository-level identity for these datasets
(`docs/specs/sample-datasets.md` decision D1). The runnable implementation behind each one lives in
`apps/api/sample_data/` — a Python package, since dataset names there use underscores
(`wheelchair_heavy`) where this directory uses hyphens (`wheelchair-heavy`), the only difference
between the two (Python module names can't contain hyphens).

## Datasets

| Name here | Python module | Purpose |
|---|---|---|
| [`tiny/`](tiny/README.md) | `sample_data.tiny` | Small, human-inspectable sanity/demo case |
| [`normal/`](normal/README.md) | `sample_data.normal` | Representative ordinary operating day |
| [`wheelchair-heavy/`](wheelchair-heavy/README.md) | `sample_data.wheelchair_heavy` | Deterministic wheelchair capacity/resource pressure |
| [`impossible/`](impossible/README.md) | `sample_data.impossible` | Independently diagnosable failure/explanation coverage |
| [`stress/`](stress/README.md) | `sample_data.stress` | Larger opt-in performance/regression engineering scenario |
| [`pilot/`](pilot/README.md) | `sample_data.pilot` | Representative single-day scenario for MVP pilot-readiness verification |
| [`shadow/`](shadow/README.md) | `sample_data.shadow` | Realistic operating-day shape (42 trips/8 pairings) for shadow-pilot rehearsal |

## Loading a dataset

From `apps/api`, any dataset is one import away — no file parsing, no schema:

```python
import sample_data

dataset = sample_data.load_dataset("tiny")  # or "normal", "wheelchair_heavy", "impossible", "stress", "pilot", "shadow"
# dataset.request               -- a real SchedulingRequest
# dataset.travel_time_provider  -- a deterministic synthetic TravelTimeProvider
# dataset.expectation           -- safely-assertable facts about its outcome (never one exact schedule)
```

See `docs/specs/sample-datasets.md` for the full specification, including exactly what may and may
not be asserted about each dataset's outcome.
