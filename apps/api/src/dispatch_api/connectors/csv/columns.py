"""Fixed V1 filenames and column names (docs/specs/csv-import.md section 3).

Column names are exact-match, case-sensitive. No fuzzy matching, no aliases, no user-configurable
mapping — see the spec for why.
"""

METADATA_FILE = "metadata.csv"
TRIPS_FILE = "trips.csv"
VEHICLES_FILE = "vehicles.csv"
DRIVERS_FILE = "drivers.csv"
PAIRINGS_FILE = "pairings.csv"
COMPATIBILITY_FILE = "vehicle_type_compatibility.csv"

REQUIRED_FILES = (METADATA_FILE, TRIPS_FILE, VEHICLES_FILE, DRIVERS_FILE, PAIRINGS_FILE)
OPTIONAL_FILES = (COMPATIBILITY_FILE,)

METADATA_COLUMNS = ("operating_day", "operating_day_timezone", "schema_version")

TRIPS_REQUIRED_COLUMNS = (
    "trip_id",
    "pickup_latitude",
    "pickup_longitude",
    "dropoff_latitude",
    "dropoff_longitude",
    "pickup_window_start",
    "pickup_window_end",
    "passenger_count",
    "wheelchair_passenger_count",
    "required_vehicle_type",
    "required_driver_qualifications",
)
TRIPS_OPTIONAL_COLUMNS = (
    "pickup_label",
    "dropoff_label",
    "appointment_time",
    "dropoff_window_start",
    "dropoff_window_end",
    "max_ride_minutes",
    "dwell_time_minutes",
    "return_trip_id",
)

VEHICLES_REQUIRED_COLUMNS = (
    "vehicle_id",
    "vehicle_type",
    "seat_capacity",
    "wheelchair_capacity",
    "availability_window_start",
    "availability_window_end",
)
VEHICLES_OPTIONAL_COLUMNS: tuple[str, ...] = ()

DRIVERS_REQUIRED_COLUMNS = (
    "driver_id",
    "shift_start",
    "shift_end",
    "qualifications",
    "qualified_vehicle_types",
)
DRIVERS_OPTIONAL_COLUMNS: tuple[str, ...] = ()

PAIRINGS_REQUIRED_COLUMNS = (
    "driver_id",
    "vehicle_id",
    "start_latitude",
    "start_longitude",
)
PAIRINGS_OPTIONAL_COLUMNS = (
    "start_label",
    "end_latitude",
    "end_longitude",
    "end_label",
)

COMPATIBILITY_REQUIRED_COLUMNS = ("vehicle_type", "compatible_with_vehicle_type")
COMPATIBILITY_OPTIONAL_COLUMNS: tuple[str, ...] = ()

# Intra-cell delimiter for set[...] fields (required_driver_qualifications, qualifications,
# qualified_vehicle_types) — see section 3.
SET_DELIMITER = ";"

# --- File limits (approved decision Q5, docs/specs/csv-import.md section 14) ----------------

MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024
MAX_DATA_ROWS = 5_000
MAX_FIELD_LENGTH = 2_000
