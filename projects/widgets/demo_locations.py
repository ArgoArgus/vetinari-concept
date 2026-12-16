"""DEMO: widgets on the demo set's made-up locations in Centurion (docs/demo-plan.md).

All four are tenant-safe: a tenant sees the locations whose region and type it is granted (the scope
kind demo_location, widgets/scopes_demo.py), and every figure is computed within that. The data: the
source `demo` (locations, features, pictures) and the sandbox schema demo (location_measurement, from
the pipeline demo_location_measurement). Removed with the demo set (playgroundctl demo-remove).

    from playground_helpers import check
    check("~/projects/widgets/demo_locations.py")
"""

from itertools import product

from playground_helpers.widgets import (UUID, Carousel, Chart, Empty, Kpi, Map, Param, Table, Text, Tiles, query,
                                        scope, widget)

CATEGORY = "Demo"
TYPES = ["shop", "kiosk", "depot", "station"]
REGIONS = ["north", "south", "east", "west", "central"]
METRICS = {"visits": "Visits", "unique_visitors": "Unique visitors", "avg_dwell_minutes": "Average dwell (min)"}
CENTURION = (28.185, -25.862)    # lon, lat
TYPE_COLOURS = {"shop": "#2f7d5b", "kiosk": "#d97706", "depot": "#475569", "station": "#b91c1c"}
TILES = "demo-tiles"             # Martin, the demo's private tile server


def layers(**asked) -> list[dict]:
    """The tile filters to draw: one layer per granted combination of the dimensions asked for (a tenant's tiles
    must name one value of each; the widget server checks them against its grants). A value asked for (the
    widget's own Type or Region choice) narrows it; outside a tenant, one layer with what was asked."""
    s = scope()
    if s is None:
        return [{k: v for k, v in asked.items() if v}]
    choices = []
    for dim, want in asked.items():
        granted = s.values(dim)
        if "*" in granted:
            choices.append([want])                     # anything: the page's choice, or no filter
        elif want:
            choices.append([want] if want in granted else [])
        else:
            choices.append(list(granted))
    return [{k: v for k, v in zip(asked, combo) if v} for combo in product(*choices)]


REGION_COLOURS = {"north": "#1EAFFB", "south": "#03DAC5", "east": "#FF8007", "west": "#A4E83A", "central": "#FF3902"}


def ward_layers(region=None) -> list[Tiles]:
    """The made-up wards, one layer per granted region: outlines tinted by region; click one to select it."""
    return [Tiles(TILES, "demo_wards", kind="fill", filters=f, color="region", colors=REGION_COLOURS, opacity=0.16, name="Wards",
                  label="name", popup=["region"], emit={"ward_id": "ward_id"})
            for f in layers(region=region)]


def location_layers(location_type=None, region=None, **style) -> list[Tiles]:
    return [Tiles(TILES, "demo_locations", filters=f, color="location_type", colors=TYPE_COLOURS, label="name",
                  name="Your locations",
                  popup=["location_type", "region"], emit={"location_id": "location_id"}, **style)
            for f in layers(region=region, location_type=location_type)]


def within(alias: str = "l") -> tuple[str, dict]:
    """SQL (and params) keeping a query to the tenant's regions and location types; nothing outside a tenant."""
    s = scope()
    if s is None:
        return "", {}
    sql, params = "", {}
    for dim, col in (("region", "region"), ("location_type", "location_type")):
        granted = s.values(dim)
        if "*" in granted:
            continue
        sql += f" and {alias}.{col} = any(%({dim}s)s)"
        params[f"{dim}s"] = list(granted)          # no grant: an empty list, so nothing matches
    return sql, params


def narrowed(alias: str = "l", location_type=None, region=None) -> tuple[str, dict]:
    """within(), and the page's own Type and Region choices (a dashboard's filters): SQL and params."""
    sql, params = within(alias)
    if location_type:
        sql, params = sql + f" and {alias}.location_type = %(want_type)s", {**params, "want_type": location_type}
    if region:
        sql, params = sql + f" and {alias}.region = %(want_region)s", {**params, "want_region": region}
    return sql, params


# The filters every widget on the locations takes, with the same names, types and choices, so one dashboard
# filter narrows them all (docs: "Widgets in dashboards").
def type_param():
    return Param(str, label="Type", required=False, choices=TYPES)


def region_param():
    return Param(str, label="Region", required=False, choices=REGIONS)


def pick_location(q: str, limit: int):
    """Demo locations whose name matches (the platform keeps a tenant's list to its scope)."""
    w, p = within()
    return query("demo", f"""
        select l.location_id::text as value, l.name || ' · ' || l.location_type || ', ' || l.region as label
        from locations l where l.name ilike %(q)s{w} order by l.name limit %(n)s""", q=f"%{q}%", n=limit, **p)


LOCATION = Param(UUID, label="Location", lookup=pick_location, scope="demo_location",
                 example="5c9ae3dd-07e3-5f9d-952a-56181a2fe9b8", help="A demo location (pick by name)")


def visits_7d() -> "dict[str, float]":
    """Visits per location over the last 7 days of data: {location_id: visits}."""
    df = query("curated", """
        select location_id::text as location_id, sum(value) as visits
        from demo.location_measurement
        where metric = 'visits' and period = 'day'
          and period_start > (select max(period_start) from demo.location_measurement where period = 'day') - 7
        group by 1""")
    return dict(zip(df.location_id, df.visits))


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


def pick_ward(q: str, limit: int):
    """Made-up wards whose name matches (a tenant's list is kept to its scope)."""
    return query("demo", """select ward_id as value, name || ' · ' || region as label from wards
                            where name ilike %(q)s order by fid limit %(n)s""", q=f"%{q}%", n=limit)


def area_wkt(area: str) -> str:
    """A drawn area ("lon lat,lon lat,...", as the map emits it) as a closed WKT polygon; ValueError if it isn't."""
    pts = [tuple(float(v) for v in p.split()) for p in area.split(",") if p.strip()]
    if len(pts) < 3 or any(len(p) != 2 or not (-180 <= p[0] <= 180 and -90 <= p[1] <= 90) for p in pts):
        raise ValueError("an area is at least three 'lon lat' points")
    if pts[0] != pts[-1]:
        pts.append(pts[0])
    return "POLYGON((" + ", ".join(f"{lon} {lat}" for lon, lat in pts) + "))"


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


@widget(title="Demo location", category=CATEGORY, kind="detail", tags=["demo", "survey", "photos"], tenant=True,
        columns=2, params={"location_id": LOCATION})
def demo_location_card(location_id):
    """One demo location: its pictures, latest survey indices, visits and survey details. The owner's contact
    is a governed column: tenants without that grant see it empty."""
    loc = query("demo", """
        select l.name, l.location_type, l.region, l.opened_on, f.size_sqm, f.opening_hours, f.has_parking,
               f.staff_count, f.survey_date, f.owner_contact
        from locations l join location_features f using (location_id)
        where l.location_id = %(id)s""", id=str(location_id))
    if loc.empty:
        return Empty("No such demo location.")
    pics = query("demo", "select url, caption from location_images where location_id = %(id)s order by position",
                 id=str(location_id))
    latest = query("curated", """
        select metric, value from (
          select metric, value, row_number() over (partition by metric order by period_start desc) as n
          from demo.location_measurement where location_id = %(id)s
            and metric in ('sophistication_index', 'size_index')) x where n = 1""", id=str(location_id))
    idx = dict(zip(latest.metric, latest.value))
    v = visits_7d().get(str(location_id), 0)
    r = loc.iloc[0]
    figures = {"visits_last_7_days": int(v), "sophistication_index": idx.get("sophistication_index"),
               "size_index": idx.get("size_index")}
    details = loc.drop(columns=["name"]).T.reset_index()
    details.columns = ["field", "value"]
    details["field"] = details.field.str.replace("_", " ").str.capitalize()
    return [
        Text(f"**{r['name']}** · {r['location_type']} in the {r['region']} of Centurion (made-up demo data)",
             span="full"),
        Carousel(pics, src="url", caption="caption", height=260, fit="contain", span=1) if not pics.empty
        else Empty("No pictures."),
        Kpi(figures, value=list(figures), label=["Visits (7 days)", "Sophistication", "Size"],
            caption=[None, "of 10", "of 10"], format=["int", "decimal:1", "decimal:1"], span=1),
        Table(details, columns={"field": "Survey", "value": ""}, span="full", page_size=12),
    ]


@widget(title="Demo visits over time", category=CATEGORY, kind="detail", tags=["demo", "movement"], tenant=True,
        columns=1, params={"location_id": LOCATION,
                           "metric": Param(str, label="Measure", required=False, default="visits",
                                           choices=METRICS)})
def demo_visits_trend(location_id, metric="visits"):
    """A demo location's daily measure from movement (the pipeline's output), with its 7-day average."""
    df = query("curated", """
        select period_start as day, value,
               avg(value) over (order by period_start rows 6 preceding) as seven_day_average
        from demo.location_measurement
        where location_id = %(id)s and metric = %(m)s and period = 'day' order by period_start""",
               id=str(location_id), m=metric)
    if df.empty or df.value.isna().all():
        return Empty("No movement measurements for this location yet.")
    label = METRICS[metric]
    return Chart(df.rename(columns={"value": label, "seven_day_average": "7-day average"}), kind="line", x="day",
                 y=[label, "7-day average"], title=label, height=280, span="full")


@widget(title="Demo summary", category=CATEGORY, kind="summary", tags=["demo"], tenant=True, columns=1,
        params={"location_type": type_param(), "region": region_param()})
def demo_region_summary(location_type=None, region=None):
    """Figures for the demo locations in scope (and the Type and Region chosen): how many, visits this week
    against last week, the average sophistication, and visits by type over the last 30 days."""
    w, p = narrowed("l", location_type, region)
    locs = query("demo", f"select l.location_id::text as location_id, l.location_type from locations l where true{w}",
                 **p)
    if locs.empty:
        return Empty("No demo locations in scope.")
    ids = list(locs.location_id)
    m = query("curated", """
        with last as (select max(period_start) as d from demo.location_measurement where period = 'day')
        select
          sum(value) filter (where metric = 'visits' and period = 'day' and period_start > (select d from last) - 7)
            as this_week,
          sum(value) filter (where metric = 'visits' and period = 'day'
                             and period_start between (select d from last) - 13 and (select d from last) - 7)
            as last_week,
          avg(value) filter (where metric = 'sophistication_index' and period = 'month'
                             and period_start = (select max(period_start) from demo.location_measurement
                                                 where period = 'month')) as sophistication
        from demo.location_measurement where location_id::text = any(%(ids)s)""", ids=ids)
    r = m.iloc[0]
    change = (r.this_week - r.last_week) / r.last_week if r.last_week else None
    by_type = query("curated", """
        select location_id::text as location_id, sum(value) as visits from demo.location_measurement
        where metric = 'visits' and period = 'day' and location_id::text = any(%(ids)s)
          and period_start > (select max(period_start) from demo.location_measurement where period = 'day') - 30
        group by 1""", ids=ids).merge(locs, on="location_id").groupby("location_type", as_index=False).visits.sum()
    return [
        Kpi({"locations": len(locs), "visits": r.this_week, "change": change, "sophistication": r.sophistication},
            value=["locations", "visits", "change", "sophistication"],
            label=["Locations", "Visits (7 days)", "Week on week", "Sophistication"],
            caption=[None, None, None, "average, of 10"], format=["int", "int", "percent:1", "decimal:1"],
            span="full"),
        Chart(by_type, kind="bar", x="location_type", y="visits", title="Visits by type, last 30 days", span="full"),
    ]
