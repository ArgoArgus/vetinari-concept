"""Demo selection: one of the demo's location widgets. What they share is in _locations.py and ../_common.py.

    check("~/projects/widgets/demo/locations/area_summary.py")
"""

from playground_helpers.widgets import Chart, Empty, Kpi, Param, Table, Text, query, widget

from .._common import CATEGORY, region_param, type_param
from ._locations import area_wkt, narrowed, pick_ward


@widget(title="Demo selection", category=CATEGORY, kind="summary", tags=["demo", "map", "selection"], tenant=True,
        emits=["location_id"], columns=1, params={
            "ward_id": Param(str, label="Ward", required=False, lookup=pick_ward, scope="demo_ward",
                             help="A made-up ward (W01 to W24)"),
            "area": Param(str, label="Area", required=False, max_length=4000,
                          help="An area drawn on the map: lon lat,lon lat,..."),
            "location_type": type_param(), "region": region_param(),
        })
def demo_area_summary(ward_id=None, area=None, location_type=None, region=None):
    """What is in a selection on the map, a ward or a drawn area, within your locations (and the Type and Region
    chosen): how many of each type, their visits and sophistication, and the busiest ones (click one to pick it)."""
    w, p = narrowed("l", location_type, region)
    if ward_id:
        title = query("demo", "select name || ' · ' || region as t, round((ST_Area(geom::geography) / 1e6)::numeric, 1)"
                              " as km2 from wards where ward_id = %(w)s", w=ward_id)
        if title.empty:
            return Empty("No such ward.")
        where, p = "ST_Contains((select geom from wards where ward_id = %(sel)s), l.geom)", {**p, "sel": ward_id}
        heading = f"**{title.t.iat[0]}** · {title.km2.iat[0]} km² (a made-up ward)"
    elif area:
        try:
            wkt = area_wkt(area)
        except ValueError:
            return Empty("That drawn area can't be read; draw it again.")
        where, p = "ST_Contains(ST_GeomFromText(%(sel)s, 4326), l.geom)", {**p, "sel": wkt}
        km2 = query("demo", "select round((ST_Area(ST_GeomFromText(%(a)s, 4326)::geography) / 1e6)::numeric, 1) as k",
                    a=wkt).k.iat[0]
        heading = f"**The area you drew** · {km2} km²"
    else:
        return Empty("Select a ward or draw an area on the map.")
    locs = query("demo", f"""select l.location_id::text as location_id, l.name, l.location_type
                             from locations l where {where}{w}""", **p)
    if locs.empty:
        return [Text(heading), Empty("None of your locations is in it.")]
    ids = list(locs.location_id)
    m = query("curated", """
        select location_id::text as location_id,
               sum(value) filter (where metric = 'visits' and period = 'day' and period_start >
                   (select max(period_start) from demo.location_measurement where period = 'day') - 7) as visits,
               avg(value) filter (where metric = 'sophistication_index' and period = 'month' and period_start =
                   (select max(period_start) from demo.location_measurement where period = 'month')) as sophistication
        from demo.location_measurement where location_id::text = any(%(ids)s) group by 1""", ids=ids)
    df = locs.merge(m, on="location_id", how="left").fillna({"visits": 0})
    by_type = df.groupby("location_type", as_index=False).agg(locations=("location_id", "size"))
    top = df.sort_values("visits", ascending=False).head(8)
    return [
        Text(heading),
        Kpi({"n": len(df), "visits": df.visits.sum(), "soph": df.sophistication.mean()}, value=["n", "visits", "soph"],
            label=["Locations", "Visits (7 days)", "Sophistication"], caption=[None, None, "average, of 10"],
            format=["int", "int", "decimal:1"]),
        Chart(by_type, kind="bar", x="location_type", y="locations", title="Locations by type", height=180),
        Table(top[["name", "location_type", "visits", "location_id"]],
              columns={"name": "Busiest", "location_type": "Type", "visits": "Visits"}, format={"visits": "int"},
              emit={"location_id": "location_id"}, title="Busiest, last 7 days", page_size=8),
    ]
