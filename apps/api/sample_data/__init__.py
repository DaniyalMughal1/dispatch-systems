"""Representative synthetic sample datasets for Dispatch Systems (docs/specs/sample-datasets.md).

SYNTHETIC ENGINEERING DATA ONLY. Every dataset here is fictional, deterministic, and clearly
labelled as such -- never real operator data, never derived from a real transportation operator,
route, driver, or passenger.

This package must never import from apps/api/tests/. Tests may import this package; the
dependency only runs one direction.

Canonical identity for these datasets also lives at the repository root, `sample-data/<name>/`,
alongside a README per dataset -- this package is the runnable implementation behind that
identity, not a competing one.
"""

from collections.abc import Callable

from . import impossible, normal, pilot, shadow, stress, tiny, wheelchair_heavy
from .types import DatasetExpectation, SampleDataset

DATASETS: dict[str, Callable[[], SampleDataset]] = {
    "tiny": tiny.build_dataset,
    "normal": normal.build_dataset,
    "wheelchair_heavy": wheelchair_heavy.build_dataset,
    "impossible": impossible.build_dataset,
    "stress": stress.build_dataset,
    "pilot": pilot.build_dataset,
    "shadow": shadow.build_dataset,
}


def load_dataset(name: str) -> SampleDataset:
    """Load one named dataset by its DATASETS key. Raises KeyError for an unknown name."""
    return DATASETS[name]()


__all__ = ["DATASETS", "DatasetExpectation", "SampleDataset", "load_dataset"]
