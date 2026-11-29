"""Synthetic places for the demo city (Toronto).

Depots, facilities and rider homes are invented for the demo. Facilities are placed in areas with
public medical or commercial sites, and they carry generic labels ("Hospital · Midtown") rather
than an institution's name. Homes are random points inside residential neighbourhoods; the build
snaps every point to the nearest routable road with OSRM, so a stop is a point on a street, never
an address. No real rider, patient or private address is represented.
"""

import random
from dataclasses import dataclass

HOME_SEED = 20261208


@dataclass(frozen=True)
class RawPlace:
    stop_id: str
    kind: str  # "home" | "facility" | "depot"
    label: str
    area: str
    lat: float
    lng: float


DEPOTS: tuple[RawPlace, ...] = (
    RawPlace("dep-etobicoke", "depot", "Depot · Etobicoke", "Etobicoke", 43.6215, -79.5185),
    RawPlace("dep-downsview", "depot", "Depot · Downsview", "North York", 43.7560, -79.4790),
    RawPlace("dep-scarborough", "depot", "Depot · Scarborough", "Scarborough", 43.7735, -79.2570),
)

FACILITIES: tuple[RawPlace, ...] = (
    RawPlace("fac-downtown", "facility", "Hospital · Downtown", "Downtown", 43.6588, -79.3887),
    RawPlace("fac-midtown", "facility", "Hospital · Midtown", "Midtown", 43.7222, -79.3755),
    RawPlace("fac-northyork", "facility", "Hospital · North York", "North York", 43.7693, -79.3627),
    RawPlace(
        "fac-scarborough", "facility", "Hospital · Scarborough", "Scarborough", 43.7549, -79.2472
    ),
    RawPlace("fac-northwest", "facility", "Hospital · Northwest", "North York", 43.7246, -79.4884),
    RawPlace("fac-eastyork", "facility", "Hospital · East York", "East York", 43.6902, -79.3252),
    RawPlace("fac-lakeshore", "facility", "Hospital · Lakeshore", "Parkdale", 43.6403, -79.4502),
    RawPlace(
        "fac-dialysis-west",
        "facility",
        "Dialysis clinic · Etobicoke",
        "Etobicoke",
        43.6125,
        -79.5560,
    ),
    RawPlace(
        "fac-dayprogram-east",
        "facility",
        "Day program · Scarborough",
        "Scarborough",
        43.7766,
        -79.2318,
    ),
)

# (area, centre lat, centre lng) of residential neighbourhoods. Homes are sampled around these.
NEIGHBOURHOODS: tuple[tuple[str, float, float], ...] = (
    ("Rexdale", 43.7335, -79.5640),
    ("Etobicoke Centre", 43.6470, -79.5260),
    ("Mimico", 43.6165, -79.4985),
    ("Parkdale", 43.6405, -79.4355),
    ("The Junction", 43.6655, -79.4695),
    ("Weston", 43.7005, -79.5155),
    ("Downsview", 43.7395, -79.4850),
    ("Willowdale", 43.7705, -79.4150),
    ("Don Mills", 43.7345, -79.3425),
    ("Thorncliffe Park", 43.7050, -79.3495),
    ("East York", 43.6955, -79.3300),
    ("Leslieville", 43.6655, -79.3305),
    ("St. James Town", 43.6700, -79.3735),
    ("The Annex", 43.6700, -79.4055),
    ("Scarborough Village", 43.7400, -79.2150),
    ("Malvern", 43.8050, -79.2200),
    ("Agincourt", 43.7850, -79.2800),
    ("Wexford", 43.7500, -79.2950),
    ("Birchcliff", 43.6950, -79.2650),
    ("Lawrence Heights", 43.7200, -79.4350),
    ("Davisville", 43.7005, -79.3920),
    ("Bloor West Village", 43.6505, -79.4840),
)

HOMES_PER_NEIGHBOURHOOD = 3


def raw_places() -> list[RawPlace]:
    """Every demo place before road snapping, in a fixed order. Deterministic."""
    rng = random.Random(HOME_SEED)
    homes: list[RawPlace] = []
    for area, lat, lng in NEIGHBOURHOODS:
        for _ in range(HOMES_PER_NEIGHBOURHOOD):
            # About +/-700 m around the neighbourhood centre.
            homes.append(
                RawPlace(
                    stop_id=f"home-{len(homes) + 1:02d}",
                    kind="home",
                    label=f"Rider home · {area}",
                    area=area,
                    lat=round(lat + rng.uniform(-0.0065, 0.0065), 6),
                    lng=round(lng + rng.uniform(-0.0090, 0.0090), 6),
                )
            )
    return [*DEPOTS, *FACILITIES, *homes]


def homes_in(area: str, places: list[RawPlace]) -> list[str]:
    return [p.stop_id for p in places if p.kind == "home" and p.area == area]
