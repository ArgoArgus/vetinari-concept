"""Demo locations map: one of the demo's location widgets. What they share is in _locations.py and ../_common.py.

    check("~/projects/widgets/demo/locations/location_map.py")
"""

from playground_helpers.widgets import Empty, Map, widget

from .._common import CATEGORY, CENTURION, region_param, type_param
from ._locations import location_layers, ward_layers


@widget(title="Demo locations map", category=CATEGORY, kind="picker", tags=["demo", "map"], tenant=True,
        emits=["location_id", "ward_id", "area"], columns=1, params={"location_type": type_param(),
                                                                       "region": region_param()})
def demo_location_map(location_type=None, region=None):
    """The demo locations in Centurion, coloured by type, over made-up wards, as vector tiles from Martin. Click a
    location to pick it, click a ward to select it, or draw an area (the pencil) to select what's inside."""
    overlays = location_layers(location_type, region)
    if not overlays:
        return Empty("No demo locations to show.")
    return Map(overlays=[*ward_layers(region), *overlays], center=CENTURION, zoom=11.5, height=420, draw="area",
               span="full")
