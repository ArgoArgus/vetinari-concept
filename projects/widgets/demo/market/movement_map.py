"""Demo movement map: one of the demo's market widgets. What they share is in _market.py and ../_common.py.

    check("~/projects/widgets/demo/market/movement_map.py")
"""

from __future__ import annotations

import pandas as pd

from playground_helpers.widgets import Empty, Map, widget

from .._common import CATEGORY, CENTURION, TYPE_COLOURS
from ._market import (CHOSEN, FILTERS, PERIOD, SELECTION, STATUS_COLOURS, locations, movement_tiles, ward_focus,
                      ward_tiles)


@widget(title="Demo movement map", category=CATEGORY, kind="picker", tags=["demo", "map", "movement", "products"],
        tenant=True, emits=["location_id", "ward_id", "area"], columns=1,
        params={"days": PERIOD, **FILTERS, "ward_id": SELECTION["ward_id"]})
def demo_movement_map(days=7, location_type=None, region=None, category=None, subcategory=None, ward_id=None):
    """Where people are over the period chosen (the movement, as heat) and your locations in it. Choose a
    category or a line to see which of them sell it. A ward chosen in the sidebar is outlined and zoomed to."""
    locs = locations(location_type, region, category, subcategory)
    if locs.empty:
        return Empty("No locations to show.")
    focus, chosen_ward = ward_focus(ward_id)
    rows = locs.assign(geometry=[{"type": "Point", "coordinates": [lo, la]} for lo, la in zip(locs.lon, locs.lat)],
                       visits_7_days=locs.visits.astype(int))
    if category or subcategory:
        rows["status"] = rows.sells.map({True: "sells it", False: "doesn't sell it"})
        colours = {k: v for k, v in STATUS_COLOURS.items() if k != "busy, none of yours nearby"}
    else:
        rows["status"], colours = rows.location_type, TYPE_COLOURS
    return Map(pd.concat([chosen_ward, rows], ignore_index=True), geometry="geometry", color="status",
               colors={**colours, **CHOSEN}, label="name", name="Your locations",
               popup=["location_type", "region", "visits_7_days"], emit={"location_id": "location_id"},
               overlays=[*movement_tiles(region, days), *ward_tiles(region)], center=CENTURION, zoom=11.5, height=520,
               draw="area", focus=focus, span="full")
