from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class Buoy:
    station_id: str
    name: str
    latitude: float
    longitude: float
    region: str


# Three preselected NDBC buoys with directional wave data.
# Coordinates and station names can be adjusted for your teaching goals.
BUOYS: List[Buoy] = [
    Buoy(
        station_id="44011",
        name="Georges Bank",
        latitude=41.088,
        longitude=-66.546,
        region="North Atlantic",
    ),
    Buoy(
        station_id="42060",
        name="Caribbean Valley",
        latitude=16.434,
        longitude=-63.329,
        region="Caribbean",
    ),
    Buoy(
        station_id="46029",
        name="Columbia River Bar",
        latitude=46.148,
        longitude=-124.508,
        region="NE Pacific",
    ),
]


BUOYS_BY_ID: Dict[str, Buoy] = {buoy.station_id: buoy for buoy in BUOYS}
