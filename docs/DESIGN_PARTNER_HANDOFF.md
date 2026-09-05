# Dispatch Systems — First Design-Partner Shadow Pilot

This page is for the operator and dispatcher taking part in the first shadow pilot. It describes
only what the product does today. Where something is not built, it says so.

## A. What Dispatch Systems does in this pilot

This is a **shadow evaluation**. Nothing about your operation changes.

- It does **not** control vehicles, talk to drivers, or send anything to anyone.
- It does **not** replace your dispatch system. Your system stays the system of record.
- You give us **one operating day** as a small set of CSV files (below).
- We run that day through the scheduler and get back a **schedule proposal**: for every trip,
  either which driver/vehicle would take it and when, or a plain statement of why it could not
  be scheduled with confidence.
- Every proposal is checked a second time by an **independent validator** that re-verifies every
  hard rule (capacity, qualifications, time windows, reachability, ride-time limits). A proposal
  that fails that check is never shown as a result.
- The same day run twice produces the **same proposal**, so anything you see can be reproduced.
- Your dispatcher reviews the result with us and we **compare it against the schedule you
  actually ran** that day.

What we are trying to learn is where the proposal matches what an experienced dispatcher would
do, where it does not, and which of your rules it does not know about yet.

## B. Data request

One operating day, one folder, UTF-8 CSV files with a header row exactly as named below. Column
names are case-sensitive and there are no aliases, so please use them verbatim. The folder from a
rehearsal run (`apps/api/shadow-runs/<run>/csv-bundle/`) is a complete worked example of every
file.

Formats used throughout:

- **Datetimes**: full ISO 8601 with an explicit UTC offset, e.g. `2026-03-12T08:00:00-04:00`.
  A time without an offset is rejected; nothing is inferred from the machine's locale.
- **Coordinates**: decimal degrees (`43.6453`, `-79.3806`). The product needs coordinates, not
  street addresses, and has no geocoding today. If you only have addresses, geocode them on your
  side before building the files.
- **Lists inside a cell** (`qualifications`, `qualified_vehicle_types`,
  `required_driver_qualifications`): separate values with `;`.
- **Limits**: each file at most 5 MB and 5,000 data rows; any single cell at most 2,000 characters.

### `metadata.csv` (exactly one row)

| Column | Required | Meaning |
|---|---|---|
| `operating_day` | yes | `YYYY-MM-DD` |
| `operating_day_timezone` | yes | IANA zone, e.g. `America/Toronto`. Recorded with the day; every timestamp still carries its own offset |
| `schema_version` | yes | `1` |

### `trips.csv` (one row per trip)

| Column | Required | Meaning |
|---|---|---|
| `trip_id` | yes | Your identifier, pseudonymized (see section C). Unique within the file |
| `pickup_latitude`, `pickup_longitude` | yes | Pickup point |
| `dropoff_latitude`, `dropoff_longitude` | yes | Drop-off point |
| `pickup_window_start`, `pickup_window_end` | yes | Earliest and latest acceptable pickup |
| `passenger_count` | yes | Everyone riding, **including** any wheelchair passengers |
| `wheelchair_passenger_count` | yes | How many of `passenger_count` travel in a wheelchair (0 if none). Must not exceed `passenger_count` |
| `required_vehicle_type` | yes | `ambulatory` or `wheelchair` (see "Vocabulary" below) |
| `required_driver_qualifications` | yes (may be empty) | `wheelchair_service`, or leave the cell empty |
| `pickup_label`, `dropoff_label` | no | Short site description for the review session, e.g. `Dialysis clinic B`. No street addresses, no names |
| `appointment_time` | no | When the passenger must be at the drop-off. Lateness against this is minimized, not forbidden |
| `dropoff_window_start`, `dropoff_window_end` | no, but both or neither | A hard window the drop-off must fall inside |
| `max_ride_minutes` | no | Hard limit on this trip's own pickup-to-drop-off time |
| `dwell_time_minutes` | no | Extra loading time at pickup added to the trip's own leg (e.g. lift loading) |
| `return_trip_id` | no | The `trip_id` of the matching return leg. Validated and recorded; **not** used as a scheduling rule today |

### `vehicles.csv` (one row per vehicle in service that day)

| Column | Required | Meaning |
|---|---|---|
| `vehicle_id` | yes | Pseudonymized identifier, unique within the file |
| `vehicle_type` | yes | `ambulatory` or `wheelchair` |
| `seat_capacity` | yes | Total passenger positions, counting wheelchair positions as seats too |
| `wheelchair_capacity` | yes | Wheelchair positions (0 for an ambulatory vehicle) |
| `availability_window_start`, `availability_window_end` | yes | When the vehicle can be in service |

### `drivers.csv` (one row per driver on shift that day)

| Column | Required | Meaning |
|---|---|---|
| `driver_id` | yes | Pseudonymized identifier, unique within the file |
| `shift_start`, `shift_end` | yes | Shift window |
| `qualifications` | yes (may be empty) | `wheelchair_service`, or empty |
| `qualified_vehicle_types` | yes | Which vehicle types the driver may operate, e.g. `ambulatory;wheelchair` |

### `pairings.csv` (one row per driver-vehicle pairing for the day)

| Column | Required | Meaning |
|---|---|---|
| `driver_id`, `vehicle_id` | yes | Must match rows in `drivers.csv` and `vehicles.csv` |
| `start_latitude`, `start_longitude` | yes | Where the pairing starts the day (depot, driver's start point) |
| `start_label` | no | Short description |
| `end_latitude`, `end_longitude` | no, but both or neither | Where the pairing must finish the day. Leave empty if there is no fixed end point |
| `end_label` | no | Short description |

Pairing rules the product enforces: **every driver appears in exactly one pairing**, **a vehicle
appears in at most one pairing**, and the pairing is fixed for the whole day. If your dispatcher
swaps a driver between vehicles mid-day, that day cannot be expressed exactly; tell us and we
will record it as a model gap rather than approximate it.

### `vehicle_type_compatibility.csv` (optional)

| Column | Required | Meaning |
|---|---|---|
| `vehicle_type` | yes | The trip's required type |
| `compatible_with_vehicle_type` | yes | A vehicle type that may serve it |

Omit the file to use the default: each type serves itself only. Include it if, for example, a
wheelchair vehicle may also take ambulatory trips (`ambulatory,wheelchair`).

### Vocabulary

The pilot uses a deliberately small vocabulary: two vehicle types (`ambulatory`, `wheelchair`) and
one qualification (`wheelchair_service`). Map your fleet onto these for the pilot day. If you run
types this cannot express (stretcher, bariatric, oxygen, child seat), note which trips and
vehicles were affected in the review; extending the vocabulary is a decision we make with you,
not something we guess at.

### What the scheduler enforces and what it does not

Hard rules, each of which yields a written reason when it fails: seat capacity, wheelchair
capacity, vehicle-type compatibility, driver-vehicle qualification, trip-driver qualification,
pickup window, drop-off window, reachable from the start of day, reachable between consecutive
trips, reachable to the end point, driver shift and vehicle availability, consistent travel
duration, and maximum ride time.

The objective is to schedule as many trips as possible, then minimize appointment lateness.
The scheduler does **not** optimize driver-vehicle pairings, pool passengers from different trips
into one vehicle, minimize mileage, or re-plan mid-day. Any rule your operation applies beyond
the list above is exactly what the review session is for.

### Size for the first day

The evidenced working range is roughly 20 to 45 trips with 5 to 10 pairings per day. A busier
day is welcome as a second sample once the first one has been reviewed.

## C. Privacy and pseudonymization

Before sharing, remove or replace anything that identifies a person. The scheduler never needs
it. Concretely:

- **Replace** every trip, driver, and vehicle identifier with a pseudonym (`T-0417`, `D-03`,
  `V-12`). Keep your own mapping; we never need it.
- **Do not include** passenger names, phone numbers, health cards, diagnoses, mobility notes,
  funding programs, or any free-text about a passenger. There is no column for them and we do
  not want them in a label.
- **Labels** (`pickup_label`, `dropoff_label`, `start_label`, `end_label`) are optional. If you
  use them, keep them to a site type or facility nickname (`Clinic B`, `Depot north`), not a
  street address and never a person's home.
- **Coordinates** of pickups and drop-offs are required and are the most sensitive thing in the
  bundle, since a home pickup is a home. Rounding to four decimal places (about 10 m) is fine.
  If a trip's exact point must not leave your organization, a nearby cross-street works and we
  will note that precision in the review.
- Files travel over a channel you approve. Nothing you send is committed to a code repository,
  and the review artifacts we return contain only what was in your bundle plus the schedule.

## D. Your existing schedule for the same day

To compare the proposal against what your dispatcher actually did, send one extra file that the
product does not import. We read it by hand in the review session.

`actual_assignments.csv`, one row per trip on the day:

| Column | Meaning |
|---|---|
| `trip_id` | Same pseudonym as in `trips.csv` |
| `driver_id`, `vehicle_id` | Who actually took it, same pseudonyms as in the bundle. Leave empty if the trip was not served |
| `actual_pickup_time`, `actual_dropoff_time` | As they happened, same datetime format. Planned times are acceptable if actuals are not recorded; say which |
| `notes` | Anything handled by hand: late cancellation, no-show, vehicle swap, driver reassignment, an appointment moved |

Please also tell us, in a sentence, how the day was planned (the night before, morning of,
adjusted live) so we compare like with like.

## E. Dispatcher review session

After the run we sit down with the dispatcher, the proposal, and your actual schedule, and go
through, trip by trip where needed:

1. **Assignments you disagree with**: a driver or vehicle you would not have chosen, and why.
2. **Unresolved trips**: each one carries a written reason. Is the reason right, and would you
   have found a way anyway?
3. **Rules we missed**: anything you apply that is not in the list in section B (regular
   driver-passenger matches, geographic zones, break rules, facility-specific waits, escort
   requirements, and so on).
4. **Feasible but undesirable**: assignments that break no rule but that you would never run
   (excessive deadhead, an unfamiliar driver on a sensitive route, a route order that looks
   wrong on the ground).
5. **Manual changes you would make**: during the session we can apply a change and re-run the
   day as a simulation, then compare the two proposals side by side. Supported changes today:
   a trip's pickup window, drop-off window, appointment time, required vehicle type, passenger
   count, or wheelchair passenger count; excluding a trip; a vehicle's availability window; a
   driver's shift. Anything else (forcing a specific driver onto a trip, reordering a route,
   changing a pairing) is not supported yet and is recorded as a request.

Everything we hear becomes a written finding. Nothing is changed in the scheduler during the
session.

## F. What you receive

Exactly what the current product returns, nothing more:

- **The proposal**: an identifier, a version, and a fingerprint so the same result can be
  reproduced and referred to later.
- **Assignments**: for each scheduled trip, the driver, the vehicle, and the scheduled pickup
  and drop-off times, with the appointment time and computed lateness where an appointment was
  given. Also available as `schedule.csv`.
- **Unresolved trips with structured reasons**: for each trip that was not scheduled, one or
  more reason codes (for example `insufficient_wheelchair_capacity`, `no_feasible_pairing`,
  `global_scheduling_contention`) and the written constraint message behind each, per candidate
  pairing that was checked. Also available as `exceptions.csv` (one row per trip, reason, and
  candidate).
- **Independent validation result**: valid or not, and the count of violations (which must be
  zero for a proposal to be presented at all).
- **Objective and operational metrics**: trips scheduled and unresolved, coverage, trips with
  appointments and how many were late and by how much, and loaded versus deadhead time and
  distance as estimated by the routing provider.
- **Comparison, where valid**: when we simulate a change to the same day (section E, item 5),
  a side-by-side of the two proposals showing assignment, exception, and metric differences.
  The comparison against your `actual_assignments.csv` is done in the review session, not by
  the product.
- **Approved export**: if you choose to record an explicit approval of a specific proposal, a
  ZIP containing `schedule.csv`, `exceptions.csv`, and a `manifest.json` that names the exact
  proposal, its fingerprints, and the approval. The manifest states plainly that the export is
  a human-approved proposal and is not execution-ready.
- **Shadow-pilot report**: a one-page summary of the run (counts, validation, metrics, travel,
  unresolved trips with reasons, the full assignment table, reproducibility check, timings),
  plus the same facts as JSON.

Routing for the run uses Google Routes with traffic-unaware travel times. Every travel estimate
comes from that provider; where it cannot route a pair of points the trip is reported as
unresolved with a `travel_estimate_unavailable` reason rather than guessed.
