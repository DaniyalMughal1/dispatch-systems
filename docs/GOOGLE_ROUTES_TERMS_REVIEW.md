# Google Routes terms: open compliance question

Status: **open, not legal advice.** Recorded 2026-11-29 while designing the public demo. No code was
changed in response; this note exists so the question is decided deliberately.

## What the terms say

Google Maps Platform Service Specific Terms, section 20 (Routes API), page last modified
24 November 2026 (<https://cloud.google.com/maps-platform/terms/maps-service-terms>):

* §20.2 *No use with a non-Google map*: the customer "must not use Google Maps Content from the
  Routes API in conjunction with a non-Google map."
* §20.3 *Caching*: the customer "may temporarily cache latitude (lat) and longitude (lng) values
  from the Routes API for up to 30 consecutive calendar days". No other caching of Routes content
  is described there. General Service Terms §3 also allow caching Google IDs such as `place_id`.

## Where the product keeps Routes content

| Place | What is kept | How long |
|---|---|---|
| `production_travel/cache.py` | Durations and distances from Compute Route Matrix, in memory | `DISPATCH_TRAVEL_PROVIDER_CACHE_TTL_SECONDS`, default 86,400 s |
| `routing_snapshots` table (`services/routing_snapshot.py`, migration `0005`) | Every resolved travel leg a proposal used, for replay | Permanent by design |
| Exports and reports | Scheduled times derived from those durations | Files the operator keeps |

The routing snapshot is what makes proposals replayable and approvals auditable, so the question is
material, not cosmetic.

## Options to evaluate

1. Confirm with Google (or counsel) whether durations stored for an audit trail of an operator's own
   decisions fall under an exception or a separate agreement.
2. Bound retention: purge Google-sourced legs after an allowed period and keep only fingerprints,
   accepting that older proposals become `ROUTING_SNAPSHOT_UNAVAILABLE` for replay.
3. Use a provider whose terms allow storage (for example a self-hosted OSRM or Valhalla router over
   OpenStreetMap, as the public demo does) for persisted, replayable runs.

## What the public demo does

The demo uses no Google data at all: travel times and road geometry come from a self-hosted OSRM
router over an OpenStreetMap extract (ODbL), recorded once in `apps/api/demo_site/data/`, and the map
uses OpenStreetMap-based tiles. See `docs/specs/public-demo.md`.
