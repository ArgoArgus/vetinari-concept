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


def location_layers(location_type=None, region=None, **style) -> list[Tiles]:
    return [Tiles(TILES, "demo_locations", filters=f, color="location_type", colors=TYPE_COLOURS, label="name",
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
        emits=["location_id"], columns=1, params={
            "location_type": Param(str, label="Type", required=False, choices=TYPES),
            "region": Param(str, label="Region", required=False, choices=REGIONS)})
def demo_location_map(location_type=None, region=None):
    """The demo locations in Centurion, coloured by type, as vector tiles from Martin; click one to pick it."""
    overlays = location_layers(location_type, region)
    if not overlays:
        return Empty("No demo locations to show.")
    return Map(overlays=overlays, center=CENTURION, zoom=11.5, height=420, span="full")


@widget(title="Demo movement heatmap", category=CATEGORY, kind="summary", tags=["demo", "movement", "map"],
        tenant=True, emits=["location_id"], columns=1, params={
            "days": Param(int, label="Days", required=False, default=7, choices=[1, 7, 30, 90])})
def demo_movement_heatmap(days=7):
    """Where people are: device pings per ~100 m cell over the last days (Martin's demo_movement), with the demo
    locations over it. A tenant sees the movement in its regions and its own locations."""
    heat = [Tiles(TILES, "demo_movement", kind="heatmap", weight="pings", filters={**f, "days": days}, opacity=0.8)
            for f in layers(region=None)]
    if not heat:
        return Empty("No movement to show.")
    return Map(overlays=[*heat, *location_layers()], center=CENTURION, zoom=11.5, height=460, span="full")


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
        Text(f"## {r['name']}\n{r['location_type'].capitalize()} in the {r['region']} of Centurion "
             "(made-up demo data)", span="full"),
        Carousel(pics, src="url", caption="caption", height=260, fit="contain", span=1) if not pics.empty
        else Empty("No pictures."),
        Kpi(figures, value=list(figures), label=["Visits, last 7 days", "Sophistication (0-10)", "Size (0-10)"],
            format=["0,0", "0.0", "0.0"], span=1),
        Table(details, columns={"field": "Survey", "value": ""}, span="full", page_size=12),
    ]


@widget(title="Demo visits over time", category=CATEGORY, kind="detail", tags=["demo", "movement"], tenant=True,
        columns=1, params={"location_id": LOCATION,
                           "metric": Param(str, label="Measure", required=False, default="visits",
                                           choices=list(METRICS))})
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


@widget(title="Demo summary", category=CATEGORY, kind="summary", tags=["demo"], tenant=True, columns=1, params={})
def demo_region_summary():
    """Figures for the demo locations in scope: how many, visits this week against last week, the average
    sophistication, and visits by type over the last 30 days."""
    w, p = within()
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
            label=["Locations", "Visits, last 7 days", "Against the 7 before", "Average sophistication"],
            format=["0,0", "0,0", "+0.0%", "0.0"], span="full"),
        Chart(by_type, kind="bar", x="location_type", y="visits", title="Visits by type, last 30 days", span="full"),
    ]
