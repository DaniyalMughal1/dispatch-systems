"""Shared types for representative sample datasets (docs/specs/sample-datasets.md).

Synthetic engineering data only -- never real operator data. This module (and every module in
this package) must never import from apps/api/tests/; tests may import sample_data, never the
reverse.
"""

from dataclasses import dataclass

from dispatch_api.explanations import UnscheduledReasonCode
from dispatch_api.models import SchedulingRequest
from dispatch_api.travel import TravelTimeProvider


@dataclass(frozen=True)
class DatasetExpectation:
    """Safely-assertable facts about a dataset's outcome -- never an exact schedule.

    See docs/specs/sample-datasets.md section 7 for exactly what belongs here and why: a count
    derived from a provable static or pigeonhole argument, a reason code known to appear
    somewhere, or a bound -- never a specific winning trip/vehicle/driver where more than one
    SO1/SO2-optimal outcome could legitimately exist.
    """

    trip_count: int
    pairing_count: int
    min_scheduled: int
    max_scheduled: int
    known_reason_codes: frozenset[UnscheduledReasonCode]
    notes: str


@dataclass(frozen=True)
class SampleDataset:
    """A complete, runnable representative scheduling scenario.

    Bundles the request, a deterministic travel-time provider, and the safely-assertable
    expected outcome together so a caller can load one named dataset and run it immediately --
    never reconstructing travel-time data from test fixtures (see travel.py).
    """

    name: str
    description: str
    request: SchedulingRequest
    travel_time_provider: TravelTimeProvider
    expectation: DatasetExpectation
