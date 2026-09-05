"""Provenance metadata for every corpus scenario (docs/STRESS_TEST_MATRIX.md).

Every scenario in the validation corpus says, per field, where its values came from. The
vocabulary is deliberately small and mandatory so that a synthetic wheelchair flag can never be
mistaken for something a public dataset recorded:

- ORIGINAL_PUBLIC_DATA: the value is taken verbatim from a named public dataset.
- DERIVED: computed from public data by a documented, deterministic rule (unit conversion,
  coordinate projection, a time window widened by a stated rule).
- SYNTHETIC: invented by a documented, seeded rule because the source has no such field.
- DISPATCH_TEST_ONLY: exists only to exercise a Dispatch Systems rule and has no real-world
  meaning at all (an identity trip with a zero-width window, an unroutable pair, ...).

The field keys are dotted paths over the canonical models (`trip.pickup_location`,
`vehicle.wheelchair_capacity`, `pairing.start_location`, `travel.duration_seconds`, ...).
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum


class FieldOrigin(Enum):
    ORIGINAL_PUBLIC_DATA = "ORIGINAL_PUBLIC_DATA"
    DERIVED = "DERIVED"
    SYNTHETIC = "SYNTHETIC"
    DISPATCH_TEST_ONLY = "DISPATCH_TEST_ONLY"


TRIP_FIELDS: tuple[str, ...] = (
    "trip.trip_id",
    "trip.pickup_location",
    "trip.dropoff_location",
    "trip.pickup_window",
    "trip.passenger_count",
    "trip.wheelchair_passenger_count",
    "trip.required_vehicle_type",
    "trip.required_driver_qualifications",
    "trip.appointment_time",
    "trip.dropoff_window",
    "trip.max_ride_minutes",
    "trip.dwell_time_minutes",
    "trip.return_trip_id",
)
VEHICLE_FIELDS: tuple[str, ...] = (
    "vehicle.vehicle_id",
    "vehicle.vehicle_type",
    "vehicle.seat_capacity",
    "vehicle.wheelchair_capacity",
    "vehicle.availability_window",
)
DRIVER_FIELDS: tuple[str, ...] = (
    "driver.driver_id",
    "driver.shift",
    "driver.qualifications",
    "driver.qualified_vehicle_types",
)
PAIRING_FIELDS: tuple[str, ...] = (
    "pairing.driver_id",
    "pairing.vehicle_id",
    "pairing.start_location",
    "pairing.end_location",
)
TRAVEL_FIELDS: tuple[str, ...] = ("travel.duration_seconds", "travel.distance_meters")

ALL_FIELDS: tuple[str, ...] = (
    TRIP_FIELDS + VEHICLE_FIELDS + DRIVER_FIELDS + PAIRING_FIELDS + TRAVEL_FIELDS
)


@dataclass(frozen=True)
class Provenance:
    """Dataset-level provenance plus a complete per-field origin map.

    `fields` must cover every key in ALL_FIELDS (enforced in __post_init__) so a scenario
    cannot silently omit the origin of, say, its wheelchair counts. `enrichment_seed` records the
    seed of any SYNTHETIC enrichment applied to public data so the transformed dataset is
    reproducible; `checksum` pins the exact public input bytes when one was used.
    """

    source: str
    fields: Mapping[str, FieldOrigin]
    source_url: str | None = None
    license: str | None = None
    checksum: str | None = None
    enrichment_seed: int | None = None
    notes: str = ""
    extra: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        missing = [key for key in ALL_FIELDS if key not in self.fields]
        unknown = [key for key in self.fields if key not in ALL_FIELDS]
        if missing or unknown:
            raise ValueError(
                f"Provenance for {self.source!r} must map exactly ALL_FIELDS; "
                f"missing={missing} unknown={unknown}"
            )

    def uses_public_data(self) -> bool:
        return any(
            origin in (FieldOrigin.ORIGINAL_PUBLIC_DATA, FieldOrigin.DERIVED)
            for origin in self.fields.values()
        )


def uniform_provenance(source: str, origin: FieldOrigin, *, notes: str = "") -> Provenance:
    """Every field has the same origin -- the common case for fully synthetic scenarios."""
    return Provenance(source=source, fields=dict.fromkeys(ALL_FIELDS, origin), notes=notes)


def synthetic_provenance(source: str, *, notes: str = "") -> Provenance:
    return uniform_provenance(source, FieldOrigin.SYNTHETIC, notes=notes)


def test_only_provenance(source: str, *, notes: str = "") -> Provenance:
    return uniform_provenance(source, FieldOrigin.DISPATCH_TEST_ONLY, notes=notes)
