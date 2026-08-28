# CSV Import Stage — First Inbound Connector

## Status

**Approved for implementation.** Originally proposed, then approved with the modifications recorded
in section 22 (formerly "approval questions," now "approved decisions") — most notably Q4, which
adds deterministic coordinate range validation beyond the original parse-only proposal. Written for
the `csv-import` build-plan stage per its BUILD_PLAN scope: (1) implement CSV import as the first
inbound connector, (2) map external columns to canonical typed models and return row-level
validation errors without coupling the core to CSV concepts, (3) preserve external source IDs and
import provenance for later reconciliation.

## Goal

Take CSV input representing one day's scheduling data and convert it into the existing canonical
`SchedulingRequest` (and its constituent `Trip`/`Vehicle`/`Driver`/`DriverVehiclePairing` objects)
without introducing any CSV-specific concept into the optimizer, constraints, application
services, independent validator, explanations, or canonical domain models. CSV is an adapter at
the boundary, matching the already-approved `docs/ARCHITECTURE.md` principle that inbound
connectors "map CSV/Excel or vendor schemas to canonical models, retaining source IDs and
validation errors" and that "vendor-specific fields and conditionals never enter optimizer or
constraint code." Nothing in the scheduling core changes.

This spec designs the smallest useful first import workflow: read a small, fixed set of CSV
files, validate them structurally, map them into canonical types, run the existing canonical
validator, and return a single typed result. No HTTP endpoint, no persistence schema change, no
new dependency.

## 1. Inventory of canonical fields needed to construct `SchedulingRequest`

From `dispatch_api/models.py` (unmodified, read-only inventory):

- `SchedulingRequest`: `operating_day: date`, `operating_day_timezone: str` (validated as a real
  IANA zone at construction), `trips: list[Trip]`, `vehicles: list[Vehicle]`,
  `drivers: list[Driver]`, `pairings: list[DriverVehiclePairing]`,
  `vehicle_type_compatibility: dict[VehicleType, set[VehicleType]]`.
- `Trip`: `trip_id`, `pickup_location: Location`, `dropoff_location: Location`,
  `pickup_window: TimeWindow`, `passenger_count: int`, `wheelchair_passenger_count: int`,
  `required_vehicle_type: VehicleType`, `required_driver_qualifications: set[DriverQualification]`,
  and optional `appointment_time: datetime | None`, `dropoff_window: TimeWindow | None`,
  `max_ride_minutes: int | None`, `dwell_time_minutes: int | None`,
  `return_trip_id: TripId | None`.
- `Vehicle`: `vehicle_id`, `vehicle_type: VehicleType`, `seat_capacity: int`,
  `wheelchair_capacity: int`, `availability_window: TimeWindow`.
- `Driver`: `driver_id`, `shift: TimeWindow`, `qualifications: set[DriverQualification]`,
  `qualified_vehicle_types: set[VehicleType]`.
- `DriverVehiclePairing`: `driver_id` (FK), `vehicle_id` (FK), `start_location: Location`,
  `end_location: Location | None`.
- `Location`: `latitude: float`, `longitude: float`, `label: str | None`.
- `TimeWindow`: `start: datetime`, `end: datetime` — both coerced to aware UTC at construction;
  **raises `ValueError` on a naive datetime**. No ordering check at construction (`start > end` is
  an IV4 canonical check, not a structural one).
- `VehicleType` (V1 placeholder taxonomy): `ambulatory`, `wheelchair`.
- `DriverQualification` (V1 placeholder taxonomy): `wheelchair_service`.

This is a complete list — no field is invented or renamed. Every checked sample dataset
(`tiny`, `normal`, `wheelchair_heavy`, `impossible`) uses the identical
`{AMBULATORY: {AMBULATORY}, WHEELCHAIR: {WHEELCHAIR}}` compatibility mapping; no cross-type
compatibility exists anywhere in the codebase today (informs section 3's compatibility-file
design).

## 2. V1 CSV bundle format

**Decision: multiple typed CSV files (Option B), not one multi-section CSV and not a ZIP.**
Operators typically already hold trip/vehicle/driver data as separate spreadsheets; one file per
entity type needs no custom multi-section parsing format and lets stdlib `csv` read each file
independently. A ZIP/bundle wrapper is deliberately **not** built this stage — it would add a new
dependency surface (`zipfile` handling, archive-safety limits) for a concern that belongs to
whatever future upload mechanism (HTTP multipart, CLI, etc.) delivers the files, not to the
connector itself. The connector's entry point accepts already-opened, already-named file content;
a later caller is free to unpack a ZIP into that shape before calling in.

**Bundle = a mapping of fixed filenames to raw file bytes.** Required files:

- `metadata.csv` — one data row carrying the request-level singular fields.
- `trips.csv`
- `vehicles.csv`
- `drivers.csv`
- `pairings.csv`

Optional file:

- `vehicle_type_compatibility.csv` — see section 3.6. If absent, compatibility defaults to
  **identity only** (every `VehicleType` value actually used in `vehicles.csv` is compatible only
  with itself), which is the only mapping ever used in this codebase today and vacuously satisfies
  IV8 (every used vehicle type is guaranteed a compatibility entry). If present, it fully
  **replaces** the default — nothing is merged.

A missing required file is an import-level `MISSING_REQUIRED_FILE` error (section 8), not a row
error, since there is no file to read rows from.

XLSX is explicitly out of scope (BUILD_PLAN does not require it now).

## 3. Column tables per file

All column names are fixed, documented, case-sensitive, exact-match — no fuzzy matching, no
AI column inference, no user-configurable mapping. A small number of enum-value normalizations
(trim whitespace, lowercase) are allowed since they are deterministic; no unknown alias table is
built.

Multi-value cells (`set[...]` fields) use `;` as the intra-cell delimiter (e.g.
`wheelchair_service;other_qualification`), chosen instead of reusing CSV's own `,` so operators
editing a plain CSV by hand don't need to correctly quote comma-containing cells. An empty cell
means an empty set — legal everywhere a set field appears.

All datetime columns require full ISO-8601 with an explicit UTC offset — see section 12.

Every `latitude`/`longitude` column below is validated in two steps: the cell must parse as a
float, **and** the parsed value must fall within a physically valid range
(`-90.0 <= latitude <= 90.0`, `-180.0 <= longitude <= 180.0`). Either failure is `INVALID_COORDINATE`
— see section 7. This is primitive geographic-data validity at the connector boundary (not
HC1-HC13 scheduling business logic); no geocoding, address validation, road-network validation,
country bounding boxes, zero-coordinate rejection, or GPS-precision rule is added. A coordinate
that passes both checks is mapped into `Location` unchanged.

### 3.1 `metadata.csv` (exactly one data row)

| Column | Required | Format | Canonical target | Structural validation |
|---|---|---|---|---|
| `operating_day` | yes | `YYYY-MM-DD` | `SchedulingRequest.operating_day` | `INVALID_DATE` if unparseable |
| `operating_day_timezone` | yes | IANA zone id string, e.g. `America/Toronto` | `SchedulingRequest.operating_day_timezone` | passed through; construction itself raises if invalid — connector catches and reports as `INVALID_TIMEZONE` |
| `schema_version` | yes | literal `1` for V1 | not stored on the domain model; recorded in `ImportProvenance.schema_version` | `UNSUPPORTED_SCHEMA_VERSION` if not `1` |

### 3.2 `trips.csv`

| Column | Required | Format | Canonical target | Structural validation |
|---|---|---|---|---|
| `trip_id` | yes | non-empty string | `Trip.trip_id` | `MISSING_REQUIRED_VALUE`; `DUPLICATE_SOURCE_ID` if repeated in this file |
| `pickup_latitude` | yes | float | `Trip.pickup_location.latitude` | `INVALID_COORDINATE` |
| `pickup_longitude` | yes | float | `Trip.pickup_location.longitude` | `INVALID_COORDINATE` |
| `pickup_label` | no | string | `Trip.pickup_location.label` | none |
| `dropoff_latitude` | yes | float | `Trip.dropoff_location.latitude` | `INVALID_COORDINATE` |
| `dropoff_longitude` | yes | float | `Trip.dropoff_location.longitude` | `INVALID_COORDINATE` |
| `dropoff_label` | no | string | `Trip.dropoff_location.label` | none |
| `pickup_window_start` | yes | ISO-8601 w/ offset | `Trip.pickup_window.start` | `INVALID_DATETIME` |
| `pickup_window_end` | yes | ISO-8601 w/ offset | `Trip.pickup_window.end` | `INVALID_DATETIME` |
| `passenger_count` | yes | int | `Trip.passenger_count` | `INVALID_INTEGER` |
| `wheelchair_passenger_count` | yes | int | `Trip.wheelchair_passenger_count` | `INVALID_INTEGER` |
| `required_vehicle_type` | yes | enum string | `Trip.required_vehicle_type` | `INVALID_ENUM` |
| `required_driver_qualifications` | yes (may be empty) | `;`-delimited enum list | `Trip.required_driver_qualifications` | `INVALID_ENUM` per element |
| `appointment_time` | no | ISO-8601 w/ offset | `Trip.appointment_time` | `INVALID_DATETIME` |
| `dropoff_window_start` / `dropoff_window_end` | no, but paired | ISO-8601 w/ offset | `Trip.dropoff_window` | `INVALID_DATETIME`; `MISSING_REQUIRED_VALUE` if exactly one of the pair is present |
| `max_ride_minutes` | no | int | `Trip.max_ride_minutes` | `INVALID_INTEGER` |
| `dwell_time_minutes` | no | int | `Trip.dwell_time_minutes` | `INVALID_INTEGER` |
| `return_trip_id` | no | string, must reference another `trip_id` in this file, not itself | `Trip.return_trip_id` | `UNKNOWN_REFERENCE` |

### 3.3 `vehicles.csv`

| Column | Required | Format | Canonical target | Structural validation |
|---|---|---|---|---|
| `vehicle_id` | yes | non-empty string | `Vehicle.vehicle_id` | `MISSING_REQUIRED_VALUE`; `DUPLICATE_SOURCE_ID` |
| `vehicle_type` | yes | enum string | `Vehicle.vehicle_type` | `INVALID_ENUM` |
| `seat_capacity` | yes | int | `Vehicle.seat_capacity` | `INVALID_INTEGER` |
| `wheelchair_capacity` | yes | int | `Vehicle.wheelchair_capacity` | `INVALID_INTEGER` |
| `availability_window_start` | yes | ISO-8601 w/ offset | `Vehicle.availability_window.start` | `INVALID_DATETIME` |
| `availability_window_end` | yes | ISO-8601 w/ offset | `Vehicle.availability_window.end` | `INVALID_DATETIME` |

### 3.4 `drivers.csv`

| Column | Required | Format | Canonical target | Structural validation |
|---|---|---|---|---|
| `driver_id` | yes | non-empty string | `Driver.driver_id` | `MISSING_REQUIRED_VALUE`; `DUPLICATE_SOURCE_ID` |
| `shift_start` | yes | ISO-8601 w/ offset | `Driver.shift.start` | `INVALID_DATETIME` |
| `shift_end` | yes | ISO-8601 w/ offset | `Driver.shift.end` | `INVALID_DATETIME` |
| `qualifications` | yes (may be empty) | `;`-delimited enum list | `Driver.qualifications` | `INVALID_ENUM` per element |
| `qualified_vehicle_types` | yes (may be empty) | `;`-delimited enum list | `Driver.qualified_vehicle_types` | `INVALID_ENUM` per element |

### 3.5 `pairings.csv`

| Column | Required | Format | Canonical target | Structural validation |
|---|---|---|---|---|
| `driver_id` | yes | must reference a row in `drivers.csv` | `DriverVehiclePairing.driver_id` | `UNKNOWN_REFERENCE` |
| `vehicle_id` | yes | must reference a row in `vehicles.csv` | `DriverVehiclePairing.vehicle_id` | `UNKNOWN_REFERENCE` |
| `start_latitude` / `start_longitude` | yes | float | `DriverVehiclePairing.start_location` | `INVALID_COORDINATE` |
| `start_label` | no | string | `DriverVehiclePairing.start_location.label` | none |
| `end_latitude` / `end_longitude` | no, but paired | float | `DriverVehiclePairing.end_location` | `INVALID_COORDINATE`; `MISSING_REQUIRED_VALUE` if exactly one of the pair is present |
| `end_label` | no, only meaningful if `end_latitude`/`end_longitude` present | string | `DriverVehiclePairing.end_location.label` | none |

There is no `pairing_id` — `DriverVehiclePairing` has no id field in the domain model, so pairing
rows are identified in error messages by their `(driver_id, vehicle_id)` pair and row number, not
a source id.

### 3.6 `vehicle_type_compatibility.csv` (optional)

| Column | Required | Format | Structural validation |
|---|---|---|---|
| `vehicle_type` | yes | enum string | `INVALID_ENUM` |
| `compatible_with_vehicle_type` | yes | enum string | `INVALID_ENUM` |

**Directionality (exact, verified against `constraints.py`):** `vehicle_type_compatibility` is
keyed by a **vehicle's actual `Vehicle.vehicle_type`**; each key's value set holds every
**`Trip.required_vehicle_type`** that vehicle type may be used to satisfy. This is the precise
contract `check_hc3_vehicle_type_compatibility` relies on: `trip.required_vehicle_type in
compatibility[vehicle.vehicle_type]`. The CSV `vehicle_type` column is therefore the dict key (the
vehicle's real type) and `compatible_with_vehicle_type` is one member added to that key's value
set (a required-type it can serve). The mapping is **not** assumed symmetric — a row
`wheelchair,ambulatory` means a wheelchair-type vehicle may serve ambulatory-required trips; it
does **not** imply an ambulatory-type vehicle may serve wheelchair-required trips, and no
reverse/mirror row is added automatically. Every `vehicle_type` and `compatible_with_vehicle_type`
value must be a recognized `VehicleType` member (`INVALID_ENUM` otherwise, structural pass).

Each row adds one entry to `vehicle_type_compatibility[vehicle_type]`. Self-compatibility is not
implicit when this file is present — an operator who wants a type compatible with itself must
still write that row. The file, when present, is the **complete** compatibility definition for
the imported bundle — it is never unioned with the identity default or any other hidden default;
only what the canonical model itself already requires (nothing) is assumed beyond what the file's
rows state. If a vehicle type used in `vehicles.csv` ends up with no entry at all after this file
is applied, that surfaces as an ordinary canonical `IV8` failure (section 7), attached to the
affected vehicle's own source row. A repeated identical `(vehicle_type, compatible_with_vehicle_type)`
row pair is a structural `DUPLICATE_SOURCE_ID` error, exactly like a duplicate entity id in any
other file — this file's rows are treated as its "entities" for uniqueness purposes, so a
copy-paste duplicate is surfaced deterministically rather than silently ignored.

## 4. Source-ID strategy

**CSV source IDs are used directly as the canonical `TripId`/`VehicleId`/`DriverId`.** No
derivation, hashing, or separate internal-ID indirection layer is introduced.

Justification: `TripId`/`VehicleId`/`DriverId` are unconstrained `NewType(str)` — any non-empty
string is structurally valid, and nothing elsewhere in the codebase (optimizer, persistence,
`ProposalRow.canonical_schedule_json`) treats them as globally unique across different
`SchedulingRequest`s — they are only ever compared and dereferenced *within* one request/result.
There is therefore no real collision risk today from using operator-chosen strings directly. Do
not use Python's `hash()` for anything here — nothing is hashed for identity purposes.

This trivially satisfies "preserve source IDs": the source ID and the canonical ID are the same
string, so nothing needs reconciling. A `source_entity_id` field is still carried on each
`RowProvenance` record (section 5) even though it is currently identical to the canonical ID —
this keeps the provenance shape ready for a future connector (e.g. a vendor API using non-unique
integer ids) that cannot use source ids directly, per the pattern goal in section 25 of the
originating request.

**Scope of what this identity means (approved, Q3).** `TripId`/`VehicleId`/`DriverId` values
produced by this connector are identities **within the imported `SchedulingRequest`/bundle only**.
They are explicitly **not**:

- globally unique across different operators,
- globally unique across different imports,
- globally unique across different operating days,
- durable cross-system identities that any other system component may rely on beyond the lifetime
  of the request/result they appear in.

External identity and provenance remain separately represented by `RowProvenance.source_entity_id`
and the rest of `ImportProvenance` — never folded into or confused with the canonical id itself. If
a future multi-operator reconciliation model requires globally namespaced internal identity (e.g.
prefixing/deriving ids per source system), that is a separate, separately-approved change; nothing
in this stage builds toward it speculatively.

## 5. Provenance model

Two typed, frozen dataclasses, both living only in `dispatch_api.connectors.csv.types` — never
imported by `models.py`, `validation.py`, `optimizer.py`, or `services/`.

```python
@dataclass(frozen=True)
class RowProvenance:
    source_file: str
    source_row_number: int  # 1-indexed as it appears in the physical file; header = row 1
    source_entity_id: str | None  # None only if the id column itself failed to parse

@dataclass(frozen=True)
class ImportProvenance:
    import_id: str  # opaque identifier for this import attempt (uuid4 by default, injectable)
    source_type: str  # "csv"
    imported_at: datetime  # UTC-aware, captured at import time (injectable via now_fn)
    schema_version: str  # from metadata.csv, "1" for V1
    file_hashes: dict[str, str]  # filename -> sha256 hex digest of that file's raw bytes
    bundle_fingerprint: str  # sha256 over all file bytes concatenated in a fixed, documented order
    row_counts: dict[str, int]  # filename -> data rows read (excludes header)
    accepted_counts: dict[str, int]  # filename -> rows that mapped successfully
    rejected_counts: dict[str, int]  # filename -> rows that failed structurally or canonically
```

`bundle_fingerprint` and each `file_hashes` entry are **content identity/integrity digests only**
— they prove that a given set of bytes was submitted together as one import and let two imports be
compared for byte-identical content. They are explicitly **not** described or used as
authentication, a signature, proof of uploader identity, or tamper-proof provenance of any kind;
no key or signing identity is involved. No authenticated uploader identity, company identity, or
vendor identity is fabricated — those don't exist yet anywhere in the system (matches the
`api`/`database` stage decision that `actor_id` stays `NULL`).

`import_id` (UUID4 by default, injectable via `import_id_fn`) identifies the **import operation**,
not the content — it has no effect on the canonical `SchedulingRequest` content it produces and no
effect on the application-service `input_fingerprint` computed later from that content. Two
imports of byte-identical CSV bytes therefore produce the same `bundle_fingerprint` and the same
resulting `SchedulingRequest` (and thus the same downstream `input_fingerprint`), but a different
`import_id` and `imported_at` each time — each call is a distinct import event even when its
content is not. This is expected, not a bug to fix.

## 6. Internal-ID strategy

Already resolved in section 4 — canonical ids are the source ids directly. Nothing further to
design here; there is no separate internal-id-generation path in V1.

## 7. Row-level error model

```python
@dataclass(frozen=True)
class CsvRowError:
    error_code: str
    source_file: str
    source_row_number: int          # 1-indexed, header = row 1; always present for row errors
    source_entity_id: str | None    # best-effort; None if the id column itself was unparseable
    field: str | None               # column name, when applicable
    message: str                    # safe, human-readable, no stack traces
    raw_value: str | None           # only when safe/useful, length-capped
```

Row-level error codes:

- `MISSING_REQUIRED_VALUE` — required cell is empty (or one half of a required pair, e.g. only
  `dropoff_window_start` present).
- `INVALID_INTEGER` — non-integer text in an int column.
- `INVALID_DATETIME` — fails ISO-8601 parse, or parses successfully but has no UTC offset (a naive
  result) — see section 12.
- `INVALID_DATE` — `metadata.csv`'s `operating_day` fails `YYYY-MM-DD` parse.
- `INVALID_TIMEZONE` — `operating_day_timezone` is not a valid IANA zone.
- `INVALID_ENUM` — unrecognized `VehicleType`/`DriverQualification` string (after trim+lowercase
  normalization).
- `INVALID_COORDINATE` — latitude/longitude fails float parse, **or** parses but falls outside the
  physically valid range (`-90.0 <= latitude <= 90.0`, `-180.0 <= longitude <= 180.0`) — see
  section 3 and approved decision Q4. Deterministic, connector-owned; no geocoding, address
  lookup, or precision heuristics involved.
- `DUPLICATE_SOURCE_ID` — the same id value appears in more than one row of the same file.
- `UNKNOWN_REFERENCE` — `return_trip_id`, pairing `driver_id`/`vehicle_id` does not resolve to an
  existing row elsewhere in the bundle, or `return_trip_id` equals its own `trip_id`.
- `MALFORMED_ROW` — the row has a different number of fields than the header.
- `CANONICAL_VALIDATION_FAILED` — a wrapped `InputValidationError` from
  `validation.validate_scheduling_request` (IV1–IV9 or `ID_UNIQUENESS`), re-attached to source
  context via the id→provenance map built during structural parsing. The underlying invariant code
  (e.g. `"IV2"`) is preserved verbatim in the error's `field`/`message`, never re-derived or
  guessed.
- `INVALID_BOOLEAN` — reserved for pattern completeness (per the originating request's example
  code list); **unreachable in V1**, since no boolean-typed field exists anywhere in the current
  domain model. Documented here rather than silently omitted, so it isn't mistaken for an
  oversight.

Every `InputValidationError` produced by `validate_scheduling_request` today carries at least one
of `trip_id`/`vehicle_id`/`driver_id` (confirmed by reading every branch in `validation.py`), so
every canonical error is always traceable back to a real row via the connector's own
id→provenance table. There is no current case where a fake row number would need to be invented
for a genuinely request-level error.

## 8. Import-level error model

```python
@dataclass(frozen=True)
class CsvImportError:
    error_code: str
    source_file: str
    message: str
```

Codes: `MISSING_REQUIRED_FILE`, `MISSING_REQUIRED_COLUMN` (one per missing required column; a file
missing a required column is not row-parsed at all), `INVALID_ENCODING` (not valid UTF-8, with or
without a BOM), `EMPTY_FILE` (zero data rows including a missing header), `FILE_TOO_LARGE`,
`TOO_MANY_ROWS`, `UNSUPPORTED_SCHEMA_VERSION`.

`MALFORMED_CSV_STRUCTURE` is reserved for the case where the file bytes cannot be parsed as CSV at
all (e.g. binary content) — distinct from `MALFORMED_ROW`, which is a per-row structural error for
an otherwise-readable file with a ragged row. `FIELD_TOO_LONG` is a row-level error (not listed in
section 7, added here for completeness) for a single cell exceeding the approved field-length limit
(section 14) — it is row-scoped, not file-scoped, so it carries the same `CsvRowError` shape as any
other structural row error.

**`CsvImportResult` — the top-level return type composing everything above:**

```python
@dataclass(frozen=True)
class CsvImportResult:
    success: bool
    scheduling_request: SchedulingRequest | None
    provenance: ImportProvenance | None
    row_errors: list[CsvRowError]
    import_errors: list[CsvImportError]
    row_provenance: dict[tuple[str, str], RowProvenance]
```

`provenance` is populated whenever the bundle's files could be read and hashed, even on a failed
import (useful for debugging what was submitted) — it is only `None` when a file could not be read
at all. `row_provenance` is keyed by `(entity_kind, canonical_id)` (e.g.
`("trip", "trip-1")`) rather than by the bare id string, since `TripId`/`VehicleId`/`DriverId` are
independent `NewType(str)` namespaces that could otherwise collide on the same literal string
(e.g. a trip and a driver both named `"1"`) — `entity_kind` is one of `"trip"`, `"vehicle"`,
`"driver"`. `success` is `True` if and only if `row_errors` and `import_errors` are both empty and
`scheduling_request` is not `None`.

## 9. All-or-nothing / partial-import semantics

**All-or-nothing, as recommended.** The parser collects every row-level and import-level error it
can find in one pass (section 10), but no `SchedulingRequest` is ever returned unless the entire
required bundle maps and validates cleanly — both structurally and canonically. Bad rows are never
silently dropped and the remainder optimized; a missing trip is dangerous in transportation
operations, so a failed import returns `success=False`, `scheduling_request=None`, and the full
accumulated error list, and nothing else.

## 10. Error accumulation and pass structure

Two ordered passes, chosen to avoid double-reporting the same logical problem twice:

1. **Structural pass** (per file, per row): parses primitives, resolves references, detects
   duplicate ids, checks pairs (`dropoff_window_start`/`end`, `end_latitude`/`end_longitude`).
   Every row in every file is attempted; every problem found is accumulated — the pass never stops
   at the first bad row. Import-level fatal conditions (missing file, missing required column,
   bad encoding, empty file, size/row limits, unsupported schema version) short-circuit that one
   file's row parsing (there's nothing safe to parse), but do not stop other files from being
   checked.
2. **Canonical pass**: only runs if the structural pass found zero errors across the whole bundle.
   Constructs one `SchedulingRequest` and calls the existing, unmodified
   `validation.validate_scheduling_request()` — never reimplements IV1-IV9. Every returned
   `InputValidationError` is enriched with source context from the id→provenance table built during
   the structural pass and wrapped as `CANONICAL_VALIDATION_FAILED`.

If the structural pass found any errors, the canonical pass is skipped — a bundle with ambiguous
ids or dangling references cannot be safely mapped into objects to validate. This keeps the two
passes mutually exclusive so the same underlying problem is never reported twice.

## 11. Reference resolution behavior

`return_trip_id`, pairing `driver_id`, pairing `vehicle_id`, and (when the optional file is
present) `vehicle_type_compatibility.csv`'s `vehicle_type`/`compatible_with_vehicle_type` values
are resolved deterministically against ids/enum values collected from the rest of the bundle
during the structural pass. An unresolved or self-referencing (`return_trip_id == trip_id`)
reference is `UNKNOWN_REFERENCE` — never best-effort guessed, never silently dropped.

## 12. Duplicate behavior

A repeated `trip_id`/`vehicle_id`/`driver_id` within its own file is rejected
(`DUPLICATE_SOURCE_ID`) during the structural pass, which reports both the original and the
duplicate row numbers — richer context than the existing canonical `ID_UNIQUENESS` check alone
could give (it only knows the id, not which rows). No last-write-wins, no silent overwrite.
Duplicate detection makes the rest of that file's reference resolution unreliable, so (per
section 10) the canonical pass is skipped whenever any structural error, including a duplicate, is
present.

## 13. Datetime/timezone rules

Every datetime column requires a full ISO-8601 string with an **explicit UTC offset** (e.g.
`2026-05-01T08:00:00+00:00` or the `Z` suffix — both parse via `datetime.fromisoformat` on
Python 3.12, confirmed). This matches the domain model's actual, unconditional requirement: every
`Trip`/`Vehicle`/`Driver` datetime field is coerced through `_to_aware_utc`, which raises
`ValueError` on a naive value. There is no "local time relative to `operating_day_timezone`"
semantic anywhere in the current domain model to follow instead — that phrasing in the originating
request was conditional on the model having one, and it does not.

Critically, `datetime.fromisoformat("2026-03-02T08:00:00")` (no offset) parses successfully to a
**naive** `datetime` rather than raising — confirmed by direct test. The connector must therefore
explicitly check `dt.tzinfo is not None` itself and raise `INVALID_DATETIME` for a naive result;
it must not rely on `Trip`/`Vehicle`/`Driver` construction to catch this, since that would surface
as an unhandled `ValueError` instead of a clean row-level error.

No timezone is ever inferred from machine locale, and no ambiguous locale-formatted date (e.g.
`01/02/26`) is accepted or interpreted. A friendlier "local time of day + `operating_day_timezone`"
input format is a plausible future convenience but requires new interpretation logic with no
existing domain-model backing — approved decision Q1 (section 22) keeps V1 to explicit-offset
ISO-8601 only; not built now.

## 14. File limits and encoding

- Encoding: UTF-8 required. A UTF-8 byte-order mark is accepted and stripped; any other encoding
  or a decode failure is `INVALID_ENCODING`.
- **Approved limits (Q5):** 5 MB per file, 5,000 data rows per file, 2,000 characters per field.
  These are plain module-level constants owned by the connector — no environment variable, config
  file, or other configurable infrastructure is introduced solely for these limits. Exceeding any
  of them fails the whole import with a typed `CsvImportError` (`FILE_TOO_LARGE`/`TOO_MANY_ROWS`)
  rather than a partial success; oversized individual field values are truncated only in error
  *messages*, never in the parsed data itself.
- No antivirus/file-scanning infrastructure. No formula/macro handling — V1 is plain CSV only, so
  macros are not physically possible. CSV-formula-injection (a cell starting with `=`, `+`, `-`,
  `@`) is a risk only if this data is later **exported or re-rendered** as CSV/XLSX by a future
  stage — that stage's own spec should decide whether to neutralize such prefixes on export. This
  import path does not mutate incoming string data (e.g. `Location.label`) for this reason; the
  concern is explicitly deferred, not silently ignored (approved decision Q6, section 22).

## 15. Dependency decision

**No new dependency.** `pyproject.toml`'s current dependency list
(`ortools`, `httpx`, `fastapi`, `pydantic`, `uvicorn`, `sqlalchemy`, `alembic`, `psycopg`) has
nothing CSV-adjacent. Stdlib `csv.DictReader` over a `io.StringIO`-wrapped, BOM-stripped, decoded
file is sufficient for every column shape in section 3. `hashlib.sha256` (stdlib) covers file
hashing and the bundle fingerprint. `uuid.uuid4` (stdlib) covers `import_id`. Pandas is
deliberately not added — nothing in this design needs a dataframe.

## 16. Package/file structure

New package, the first under `dispatch_api.connectors`:

```
apps/api/src/dispatch_api/connectors/__init__.py
apps/api/src/dispatch_api/connectors/csv/__init__.py
apps/api/src/dispatch_api/connectors/csv/types.py       # CsvImportResult, CsvRowError,
                                                          # CsvImportError, ImportProvenance,
                                                          # RowProvenance, error-code constants
apps/api/src/dispatch_api/connectors/csv/columns.py      # per-file column-name constants
apps/api/src/dispatch_api/connectors/csv/importer.py     # import_csv_bundle() entry point +
                                                          # per-file structural parsing +
                                                          # canonical-validation integration
```

Entry point:

```python
def import_csv_bundle(
    files: Mapping[str, bytes],
    *,
    now_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
    import_id_fn: Callable[[], str] = lambda: str(uuid.uuid4()),
) -> CsvImportResult: ...
```

`files` keys are the fixed filenames from section 2. `now_fn`/`import_id_fn` are injectable
seams for deterministic tests, mirroring the existing `TravelEstimateCache`-style `now_fn`
pattern already used elsewhere in this codebase — no time-mocking library needed.

The connector is a **pure adapter**: it never calls `services.generate_schedule` or
`services.simulate_schedule`. Its own call to `validation.validate_scheduling_request` (section
10) is the same function `generate_schedule` will call again later — a harmless, intentional
overlap, not a reimplementation. A future caller (API endpoint, CLI, script) is responsible for
wrapping a successful `CsvImportResult.scheduling_request` in a `ScheduleCommand` and invoking the
service layer itself. This mirrors the already-approved decision not to add a combined
`simulate_and_compare` service during the `simulation` stage — same "smallest boundary" principle,
applied consistently.

`import_csv_bundle` never raises for malformed *user* data — every expected failure mode
(sections 7-8) returns as a typed error in `CsvImportResult`. Exceptions are reserved for genuine
internal failures (e.g. an unreadable file object).

## 17. Persistence decision

**Approved (Q2): typed result only this stage — no new table, no schema change (Option A).**
BUILD_PLAN's "preserve... for later reconciliation" is satisfied by `import_csv_bundle` returning a
fully typed `ImportProvenance` + per-entity `RowProvenance` map; nothing about this stage's scope
requires those to survive past the caller's own process. There is no caller wired into this stage
(no HTTP endpoint — see section 18) and no `csv_imports`-style table exists today, so persisting
provenance now would mean persisting data nothing in production actually produces yet. This stage
establishes the **provenance contract** (the typed shape a future persistence layer must store); it
does not invent persistence without a caller, and durable provenance persistence is **not** marked
complete by this stage.

**Documented future requirement (binding on whichever stage adds it, not built now):** the first
persistent CSV upload/import workflow — whatever stage wires an actual caller (HTTP endpoint, CLI,
or otherwise) to `import_csv_bundle` — must durably preserve the connector-produced
`ImportProvenance` and `RowProvenance` (or a lossless equivalent) rather than dropping them before
reconciliation becomes operational. That stage owns deciding the minimal persisted shape, informed
by what its caller actually needs to look up later; this spec only obligates that it not be
skipped.

## 18. API-integration decision

**No HTTP endpoint this stage.** BUILD_PLAN's `csv-import` scope statement does not mention
upload/HTTP at all — only "implement CSV import as the first inbound connector," "map... columns,"
and "preserve... provenance." `import_csv_bundle` is a plain importable Python function; a future
API/UI stage can add `POST /v1/imports/csv` (or similar) as a thin controller over it, following
the same "controllers never contain scheduling/business logic" pattern already enforced for
`dispatch_api.api`.

## 19. Testing plan

New tests in `apps/api/tests/connectors/csv/`, with synthetic fixtures (no real customer/PII data)
under `apps/api/tests/connectors/csv/fixtures/`. Local, file-private builder helpers only —
matching this repo's existing test convention.

Fixture bundles:

- `valid_tiny/` — a minimal valid bundle, values loosely modeled on `sample_data/tiny.py` for
  realism (not copied verbatim, since CSV needs its own file shapes).
- `valid_normal/` — a slightly larger valid bundle, if useful for row-count/ordering assertions.
- `missing_file/` — `pairings.csv` omitted.
- `missing_column/` — `trips.csv` missing `pickup_window_end`.
- `malformed_primitives/` — non-integer `passenger_count`, non-float coordinate, malformed row
  (wrong field count).
- `duplicate_ids/` — two rows in `vehicles.csv` share a `vehicle_id`.
- `broken_references/` — a pairing referencing a `driver_id` not present in `drivers.csv`; a trip
  with a self-referencing `return_trip_id`.
- `invalid_enums/` — an unrecognized `vehicle_type` string.
- `invalid_datetime/` — a naive datetime (no offset) and an unparseable one.
- `canonical_failure/` — structurally clean bundle that fails an IV (e.g. IV7: a driver appearing
  in zero pairings).
- `utf8_bom/` — a bundle whose files are UTF-8 with a leading BOM.
- `compatibility_override/` — includes `vehicle_type_compatibility.csv` and asserts it fully
  replaces the identity default.

Also `invalid_coordinates/` — latitude/longitude values that parse as floats but fall outside
`[-90, 90]`/`[-180, 180]`; and `field_length/` and `size_limits/` fixtures sized just over the
approved limits.

Test cases (`apps/api/tests/connectors/csv/test_csv_import.py`), mapped to the approved 32-item
list:

1. Valid complete bundle → expected `SchedulingRequest` (field-by-field comparison against a
   locally-built expected object).
2. Required-file absence → `MISSING_REQUIRED_FILE`.
3. Missing required column(s) → `MISSING_REQUIRED_COLUMN`, file not row-parsed.
4. Malformed primitive (non-integer, non-float, wrong field count) → `INVALID_INTEGER`/
   `MALFORMED_ROW` with correct row context.
5. Invalid latitude (unparseable and out-of-range) → `INVALID_COORDINATE`.
6. Invalid longitude (unparseable and out-of-range) → `INVALID_COORDINATE`.
7. Duplicate source IDs (each entity file) → `DUPLICATE_SOURCE_ID`, both rows reported.
8. Unknown driver/vehicle/pairing references → `UNKNOWN_REFERENCE`.
9. Invalid enum (`vehicle_type`, `required_vehicle_type`, `qualifications`,
   `qualified_vehicle_types`) → `INVALID_ENUM`.
10. Valid vs. naive datetime — offset-bearing strings accepted; a naive (no-offset) string →
    `INVALID_DATETIME`, never silently coerced.
11. Correct CSV row numbers on every row-level error (1-indexed, header = row 1).
12. Source IDs and provenance preserved — `RowProvenance.source_entity_id` matches the raw CSV
    value for every accepted entity.
13. Canonical validation error mapping — a structurally clean bundle that fails an IV is reported
    as `CANONICAL_VALIDATION_FAILED`, attached to the correct source row via the id→provenance map,
    with the underlying IV code preserved.
14. Request-level canonical error without fake row provenance — documented as currently
    unreachable (every `InputValidationError` branch carries an id today per section 7); the test
    asserts this invariant directly against `validation.py`'s error shapes rather than skipping the
    requirement.
15. Multiple malformed rows accumulate errors — one call returns all of them, not just the first.
16. Any structural or canonical error prevents a successful `SchedulingRequest` —
    `scheduling_request is None` whenever `success is False`, for every failure category above.
17. Deterministic error ordering — repeated runs against the same bundle produce errors in the same
    order (file order, then row order).
18. UTF-8 input accepted.
19. UTF-8 BOM accepted and stripped.
20. Content/file/bundle fingerprint stability — `file_hashes` and `bundle_fingerprint` are stable
    for byte-identical input and differ for any byte change.
21. Repeated identical bytes preserve content identity (`bundle_fingerprint`,
    `SchedulingRequest` content) while `import_id`/`imported_at` may differ across calls (injected
    via `now_fn`/`import_id_fn` for determinism).
22. Absent `vehicle_type_compatibility.csv` → identity-only compatibility, derived from
    `vehicles.csv`'s distinct `vehicle_type` values.
23. Provided `vehicle_type_compatibility.csv` → complete replacement (never unioned with the
    identity default), directional as specified in section 3.6.
24. Unknown compatibility type (either column) → `INVALID_ENUM`, rejected.
25. No CSV object/row dict leaks into the canonical model — a static tripwire test asserts no
    CSV-specific value (row dict, column-name string, line-number concept) is reachable from any
    field of a returned `Trip`/`Vehicle`/`Driver`/`DriverVehiclePairing`/`SchedulingRequest`,
    matching the existing tripwire pattern used for the API layer's optimizer-isolation guarantee.
26. Importer never invokes the optimizer — asserted the same way the existing controller tripwire
    test checks its own boundary (no import of `optimizer`/`services.generate_schedule`/
    `services.simulate_schedule` inside the connector module).
27. Importer never invokes an LLM — mechanically true (no LLM dependency exists in this package),
    asserted explicitly for future-proofing.
28. File-size limit (`FILE_TOO_LARGE`) enforced with a fixture just over 5 MB.
29. Row-count limit (`TOO_MANY_ROWS`) enforced with a fixture just over 5,000 data rows.
30. Field-length limit enforced with a fixture field just over 2,000 characters (truncated only in
    the error message, not the parsed data).
31. Direct source IDs map exactly to canonical IDs — `Trip.trip_id == <csv trip_id value>` (and
    equivalently for vehicle/driver ids), proving section 4's passthrough strategy.
32. Source-ID collisions within the same entity file fail rather than overwrite — the *last*
    duplicate row's values never silently win; both rows are reported, and the bundle fails
    entirely (no partial acceptance of the first-seen row either).

## 20. Allowed paths

- New: `apps/api/src/dispatch_api/connectors/__init__.py`
- New: `apps/api/src/dispatch_api/connectors/csv/__init__.py`
- New: `apps/api/src/dispatch_api/connectors/csv/types.py`
- New: `apps/api/src/dispatch_api/connectors/csv/columns.py`
- New: `apps/api/src/dispatch_api/connectors/csv/importer.py`
- New: `apps/api/tests/connectors/csv/test_csv_import.py`
- New: `apps/api/tests/connectors/csv/fixtures/**` (synthetic CSV fixtures only)
- This file: `docs/specs/csv-import.md`
- No changes to `dispatch_api/models.py`, `dispatch_api/validation.py`, `dispatch_api/optimizer.py`,
  `dispatch_api/constraints.py`, `dispatch_api/services/*`, `dispatch_api/api/*`,
  `dispatch_api/production_travel/*`, `sample_data/*`, `apps/api/migrations/*`, or `pyproject.toml`.

## 21. Verification commands

```bash
cd apps/api && uv run ruff format --check .
cd apps/api && uv run ruff check .
cd apps/api && uv run mypy
cd apps/api && uv run pytest
```

No `live_db`/`live_provider`/`benchmark`-marked tests are added by this stage — the connector has
no database or network dependency.

## 22. Approved decisions (formerly "approval questions" — all resolved)

- **Q1 — Datetime input format. APPROVED as proposed.** Full ISO-8601 with an explicit UTC offset
  for every datetime column (section 13); e.g. `2026-08-28T09:30:00-04:00` or
  `2026-08-28T13:30:00Z`. Ambiguous locale formats (`08/28/2026 9:30 AM`, `01/02/26`) and naive
  timestamps are rejected, never interpreted. No timezone is ever inferred from host machine,
  operator locale, `operating_day`, filename, or deployment environment. Maps into the existing
  canonical datetime semantics unchanged (`_to_aware_utc` still runs at `Trip`/`Vehicle`/`Driver`
  construction; the connector's own tzinfo check exists so a bad value is reported as
  `INVALID_DATETIME`, not an unhandled `ValueError`).
- **Q2 — Persistence scope. APPROVED as proposed (Option A).** Typed `ImportProvenance`/
  `RowProvenance` only this stage; no table, no schema change. See section 17 for the documented
  future requirement binding whichever stage adds a real caller.
- **Q3 — Source-id-as-canonical-id strategy. APPROVED as proposed**, with explicit scope
  documentation added (section 4): these ids are identities within one imported bundle only, never
  claimed as globally unique across operators/imports/days, and never claimed as durable
  cross-system identities. No hashing, UUID-wrapping, or namespacing is added merely for
  future-proofing. A future multi-operator reconciliation model requiring globally namespaced
  identity is out of scope and would need its own separately approved change.
- **Q4 — Coordinate range validation. MODIFIED — range validation added.** `INVALID_COORDINATE` now
  covers both a float-parse failure and an out-of-range value (`-90.0..90.0` latitude,
  `-180.0..180.0` longitude) — see section 3. Deterministic, connector-owned, primitive geographic
  validity only; no geocoding, address validation, road-network validation, country bounding boxes,
  zero-coordinate rejection, or GPS-precision rule. Core domain/optimizer validation is unchanged —
  this check lives entirely in the CSV connector. Noted for the record, not acted on this stage:
  non-CSV ingestion paths (a future vendor connector) may eventually need the same coordinate-
  boundary check for consistency; that is a future connector's own scope, not built here.
- **Q5 — File/row limit defaults. APPROVED as proposed.** 5 MB per file, 5,000 rows per file, 2,000
  characters per field (section 14), enforced as plain connector-owned constants — no environment
  variable or config-file infrastructure added solely for these limits. A limit violation fails the
  whole import with a typed error, never a partial success.
- **Q6 — CSV formula-injection handling. APPROVED as proposed.** No mutation of inbound cell values
  beginning with `=`, `+`, `-`, `@` — CSV import does not execute spreadsheet formulas, so there is
  nothing to protect against on the inbound side. Documented as an export/rendering concern: any
  future CSV/XLSX export intended for spreadsheet opening must explicitly mitigate formula
  injection at that boundary, not here.
- **Q7 — `vehicle_type_compatibility.csv` default. APPROVED as proposed**, with exact directionality
  now documented (section 3.6): identity-only when absent (each vehicle type compatible only with
  itself, matching every existing sample dataset); when present, a complete, non-symmetric
  replacement of the default, keyed by the vehicle's actual type mapping to the set of
  `required_vehicle_type` values it may serve (verified against
  `constraints.check_hc3_vehicle_type_compatibility`'s exact contract) — never silently unioned or
  mirrored. Malformed, duplicate, or unknown mappings each produce a deterministic import/row
  error (`INVALID_ENUM`, `DUPLICATE_SOURCE_ID`).

## 23. What would over-engineer this stage (explicitly not built)

XLSX support; a ZIP/bundle upload format; an HTTP upload endpoint; a frontend uploader; fuzzy or
AI-assisted column mapping; a user-configurable column-mapping UI; a generic connector
plugin/registry framework; vendor API connectors; dispatch-system write-back or export; formula-
injection neutralization (belongs to a future export stage); authentication/authorization; an
approval workflow around imports; any agent/MCP surface; background/async import jobs; object
storage; a job queue; OCR; any optimizer, constraint, or objective change; a persisted
import/provenance table without a real caller to populate it; geocoding, address validation,
road-network validation, country bounding boxes, zero-coordinate rejection, or GPS-precision rules
(coordinate validation stays limited to the parse + physical-range check added by Q4); a
local-time-of-day datetime convenience format; deterministic internal-id generation via hashing
(source ids are used directly instead — see Q3); configurable (env/config-file) infrastructure for
the file/row/field limits (plain connector-owned constants only, per Q5).

**Recorded for a future stage, not acted on now:** non-CSV inbound connectors (a future vendor API
adapter) may eventually need the same coordinate-boundary validation this stage adds for CSV, for
consistency across connectors. That is that future connector's own scope decision.
