"""The curated parquets that widgets draw with Tiles("curated", <name>): one registration each.

Assign each dataset(...) to a name: the widget server finds datasets among this module's variables, so a bare
call works in a notebook but not there.
"""

from playground_helpers.widgets import dataset


def _poi_master(name: str, country: str):
    """A country's outlets, from the pipeline asset of that name. No tenant_scope: internal pages only."""
    return dataset(
        name, f"{name}/{name}.parquet",
        id="poi_id", lat="lat", lon="lon",
        properties=["outlet_type", "channel", "location_confidence", "location_spread_m"],
        filters=["outlet_type", "channel"],
        description=f"Type and location of every outlet in {country} (team/{name[:2].upper()}_poi_master)",
    )


TZ_POI_MASTER = _poi_master("tz_poi_master", "Tanzania")
KE_POI_MASTER = _poi_master("ke_poi_master", "Kenya")
ZA_POI_MASTER = _poi_master("za_poi_master", "South Africa")

# The warehouse's own locations in those countries, from the pipeline asset of that name; internal pages only too.
WAREHOUSE_LOCATIONS = dataset(
    "warehouse_locations", "warehouse_locations/warehouse_locations.parquet",
    id="location_id", lat="lat", lon="lon",
    properties=["name", "location_type", "country", "verification_status"],
    filters=["country", "verification_status"],
    description="Enabled warehouse locations in Tanzania, Kenya and South Africa",
)
