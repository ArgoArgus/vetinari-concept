"""Demo market map: one of the demo's market widgets. What they share is in _market.py and ../_common.py.

    check("~/projects/widgets/demo/market/market_map.py")
"""

from __future__ import annotations

import pandas as pd

from playground_helpers.widgets import Empty, Map, widget

from .._common import CATEGORY, CENTURION, MONEY, TYPE_COLOURS
from ._market import (CHOSEN, FILTERS, SELECTION, STATUS_COLOURS, cell_shape, locations, movement_tiles, unserved,
                      ward_focus, ward_tiles)


@widget(title="Demo market map", category=CATEGORY, kind="picker", tags=["demo", "map", "movement", "products"],
        tenant=True, emits=["location_id", "ward_id", "area"], columns=1,
        params={**FILTERS, "ward_id": SELECTION["ward_id"]})
def demo_market_map(location_type=None, region=None, category=None, subcategory=None, ward_id=None):
    """Where people are (last week's movement, as heat) and your locations over it, sized by what they take a
    month. Choose a category or a line: the locations that sell it, the ones that don't, and the busy places with
    none of yours selling it within ~600 m (orange squares). Click a location or a ward; draw an area. A ward
    chosen elsewhere (`ward_id`: the sidebar's lists) is outlined and zoomed to."""
    locs = locations(location_type, region, category, subcategory)
    if locs.empty:
        return Empty("No locations to show.")
    overlays = [*movement_tiles(region), *ward_tiles(region)]
    focus, chosen_ward = ward_focus(ward_id)
    rows = locs.assign(geometry=[{"type": "Point", "coordinates": [lo, la]} for lo, la in zip(locs.lon, locs.lat)],
                       a_month=locs.revenue.round(0), visits_7_days=locs.visits.astype(int))
    if not (category or subcategory):
        rows["status"] = rows.location_type
        return Map(pd.concat([chosen_ward, rows], ignore_index=True), geometry="geometry", color="status",
                   colors={**TYPE_COLOURS, **CHOSEN}, size="revenue", label="name", name="Your locations",
                   popup=["location_type", "region", "a_month", "visits_7_days"], format=MONEY,
                   emit={"location_id": "location_id"}, overlays=overlays, center=CENTURION, zoom=11.5, height=520,
                   draw="area", focus=focus, span="full")
    rows["status"] = rows.sells.map({True: "sells it", False: "doesn't sell it"})
    rows["size"] = rows.revenue.where(rows.sells)
    gaps = unserved(rows[rows.sells], region, limit=30)
    if len(gaps):
        gaps = gaps.assign(geometry=[cell_shape(a, o) for a, o in zip(gaps.lat, gaps.lon)],
                           status="busy, none of yours nearby", name=gaps.ward.fillna("Centurion"),
                           pings_7_days=gaps.pings, location_id=None, size=None)
    shown = pd.concat([chosen_ward, *([gaps] if len(gaps) else []), rows], ignore_index=True)
    return Map(shown, geometry="geometry", color="status", colors={**STATUS_COLOURS, **CHOSEN}, size="size", label="name",
               name="Your locations", popup=[c for c in ("location_type", "a_month", "visits_7_days", "pings_7_days") if c in shown],
               format=MONEY, emit={"location_id": "location_id"}, overlays=overlays, center=CENTURION, zoom=11.5,
               height=520, draw="area", focus=focus, span="full")
