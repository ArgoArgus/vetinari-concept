"""DEMO: the demo set's scope kinds (docs/demo-plan.md); removed with it (playgroundctl demo-remove).

A demo location (location_id) is in a tenant's scope when the tenant is granted both its `region`
(north, south, east, west, central) and its `location_type` (shop, kiosk, depot, station).
"""

from playground_helpers.widgets import query, scope_kind, tile_scope


def _demo_location(ids):
    """Each id's region and location_type, from the demo database (the source `demo`)."""
    return query("demo", """
        select location_id::text as id, region, location_type
        from locations where location_id::text = any(%(ids)s)""", ids=[str(i) for i in ids])


demo_location = scope_kind("demo_location", resolve=_demo_location, params=["location_id"],
                           description="A demo location: its region and location_type must both be granted")


# Martin's sources (the private tile server demo-tiles), for tenant maps: the widget server sends Martin a tenant's
# own region and location type, whatever the page asks, and the functions filter on exactly these in the database.
# A tenant granted several values gets one map layer per value (the widgets draw a layer per granted pair).
tile_scope("demo-tiles", "demo_locations", force={"region": "region", "location_type": "location_type"})
tile_scope("demo-tiles", "demo_movement", params=["days"], force={"region": "region"})
