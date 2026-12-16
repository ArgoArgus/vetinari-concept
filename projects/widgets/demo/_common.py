"""What every demo widget shares: the demo's location types and regions, their colours, its tile server, and the
two filters every group takes (location type, region)."""

from playground_helpers.widgets import Param

CATEGORY = "Demo"
TYPES = ["shop", "kiosk", "depot", "station"]
REGIONS = ["north", "south", "east", "west", "central"]
CENTURION = (28.185, -25.862)    # lon, lat
TYPE_COLOURS = {"shop": "#2f7d5b", "kiosk": "#d97706", "depot": "#475569", "station": "#b91c1c"}
REGION_COLOURS = {"north": "#1EAFFB", "south": "#03DAC5", "east": "#FF8007", "west": "#A4E83A", "central": "#FF3902"}
TILES = "demo-tiles"             # Martin, the demo's private tile server
MONEY = "currency:ZAR:compact"


# The filters every widget on the locations takes, with the same names, types and choices, so one dashboard
# filter narrows them all (docs: "Widgets in dashboards").
def type_param():
    return Param(str, label="Type", required=False, choices=TYPES)


def region_param():
    return Param(str, label="Region", required=False, choices=REGIONS)
