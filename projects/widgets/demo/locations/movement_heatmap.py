"""Demo movement heatmap: one of the demo's location widgets. What they share is in _locations.py and ../_common.py.

    check("~/projects/widgets/demo/locations/movement_heatmap.py")
"""

from playground_helpers.widgets import Empty, Map, Param, Tiles, widget

from .._common import CATEGORY, CENTURION, TILES, region_param, type_param
from ._locations import layers, location_layers


@widget(title="Demo movement heatmap", category=CATEGORY, kind="summary", tags=["demo", "movement", "map"],
        tenant=True, emits=["location_id"], columns=1, params={
            "days": Param(int, label="Period", required=False, default=7,
                          choices={1: "Last day", 7: "Last 7 days", 30: "Last 30 days", 90: "Last 90 days"}),
            "location_type": type_param(), "region": region_param()})
def demo_movement_heatmap(days=7, location_type=None, region=None):
    """Where people are: device pings per ~100 m cell over the last days (Martin's demo_movement), with the demo
    locations over it. A tenant sees the movement in its regions and its own locations; Region narrows both,
    Type the locations."""
    heat = [Tiles(TILES, "demo_movement", kind="heatmap", weight="pings", filters={**f, "days": days}, opacity=0.8,
                  name="Movement")
            for f in layers(region=region)]
    if not heat:
        return Empty("No movement to show.")
    return Map(overlays=[*heat, *location_layers(location_type, region)], center=CENTURION, zoom=11.5, height=460,
               span="full")
