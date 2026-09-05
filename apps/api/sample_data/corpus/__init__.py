"""Validation corpus for Dispatch Systems (docs/STRESS_TEST_MATRIX.md).

The purpose of this package is to break the scheduler before a customer does. It holds every
dataset-based check outside the seven representative `sample_data` datasets, organised as:

    A. contract/     -- small deterministic fixtures, one rule at a time
    B. adversarial/  -- deliberately difficult but valid operating days (3-6 factors each)
    C. benchmarks/   -- public DARP benchmark adaptations (Cordeau; download-on-demand)
    D. real_demand/  -- public real-demand-derived days (Manhattan NYC-TLC benchmark)
    E. scale/        -- increasingly large synthetic days for runtime/envelope characterisation
    generative.py    -- seeded random valid SchedulingRequests (validator-as-oracle testing)
    mutation.py      -- one-thing-at-a-time mutations of a known-good day

Every scenario carries a `Provenance` that states, per field, whether the value is
ORIGINAL_PUBLIC_DATA, DERIVED, SYNTHETIC or DISPATCH_TEST_ONLY. Nothing here changes HC1-HC13,
IV1-IV9, SO1/SO2, or any model; the package only builds inputs and expectations. It must never
import from apps/api/tests/.
"""

from collections.abc import Iterator

from . import adversarial, contract
from .provenance import FieldOrigin, Provenance
from .scenario import Category, Expectation, Scenario, ScenarioBuilder

REGISTRY: list[ScenarioBuilder] = [*contract.SCENARIOS, *adversarial.SCENARIOS]


def iter_scenarios() -> Iterator[Scenario]:
    for build in REGISTRY:
        yield build()


def scenario_names() -> list[str]:
    return [build().name for build in REGISTRY]


__all__ = [
    "REGISTRY",
    "Category",
    "Expectation",
    "FieldOrigin",
    "Provenance",
    "Scenario",
    "ScenarioBuilder",
    "iter_scenarios",
    "scenario_names",
]
