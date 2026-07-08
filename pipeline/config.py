"""Shared configuration for the drone-buffer-geometry research pipeline.

Step 1 (collection/cleaning) uses this today; steps 2-8 (simulation, ground-truth
labeling, buffer geometries, ROC/statistics) will import REGIONS and the data
paths from here too, so region bounding boxes and directory layout stay defined
in exactly one place.
"""

import os

import pyarrow as pa

TOKEN_URL = (
    "https://auth.opensky-network.org/auth/realms/"
    "opensky-network/protocol/openid-connect/token"
)
STATES_URL = "https://opensky-network.org/api/states/all"

DEFAULT_POLL_INTERVAL_SECONDS = 300  # 5 minutes — safer for long, multi-day runs
TOKEN_REFRESH_MARGIN = 30  # refresh token this many seconds early

REGIONS = {
    "Boston":        (41.9, -71.6, 42.7, -70.5),
    "New York":      (40.3, -74.6, 41.2, -73.3),
    "Los Angeles":   (33.5, -118.9, 34.5, -117.5),
    "Chicago":       (41.5, -88.3, 42.3, -87.3),
    "San Francisco": (37.2, -122.7, 38.1, -121.7),
    "Seattle":       (47.2, -122.8, 48.0, -121.8),
    "Miami":         (25.4, -80.6, 26.3, -80.0),
    "Dallas":        (32.4, -97.4, 33.2, -96.3),
    "Atlanta":       (33.3, -84.9, 34.1, -83.9),
    "Denver":        (39.4, -105.4, 40.2, -104.3),
    "London":        (51.1, -0.9, 51.9, 0.6),
    "Custom (enter your own bounding box)": None,
}

DATA_DIR = "data"
RAW_DIR = os.path.join(DATA_DIR, "raw")
CLEAN_DIR = os.path.join(DATA_DIR, "clean")
STATE_FILE = os.path.join(DATA_DIR, "opensky_logger_state.json")
LEGACY_STATE_FILE = "opensky_logger_state.json"  # pre-upgrade location, at repo root

# Pinned schema for every raw AND clean Parquet write. Pinning this once avoids
# pyarrow inferring a different dtype per file (e.g. an all-null column in a
# poll with zero aircraft), which would otherwise silently break merges across
# thousands of raw poll files at compaction time.
CLEAN_SCHEMA = pa.schema([
    pa.field("query_timestamp_utc", pa.timestamp("us", tz="UTC")),
    pa.field("icao24", pa.string()),
    pa.field("callsign", pa.string()),
    pa.field("origin_country", pa.string()),
    pa.field("time_position", pa.int64()),
    pa.field("last_contact", pa.int64()),
    pa.field("longitude", pa.float64()),
    pa.field("latitude", pa.float64()),
    pa.field("baro_altitude", pa.float64()),
    pa.field("on_ground", pa.bool_()),
    pa.field("velocity", pa.float64()),
    pa.field("true_track", pa.float64()),
    pa.field("vertical_rate", pa.float64()),
    pa.field("sensors", pa.list_(pa.int64())),
    pa.field("geo_altitude", pa.float64()),
    pa.field("squawk", pa.string()),
    pa.field("spi", pa.bool_()),
    pa.field("position_source", pa.int8()),
])


def region_slug(region_name):
    return region_name.lower().replace(" ", "_")
