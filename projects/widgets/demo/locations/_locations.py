"""DEMO: widgets on the demo set's made-up locations in Centurion (docs/demo-plan.md).

They are tenant-safe (all but locations_admin, the team's own list): a tenant sees the locations whose region and type it is granted (the scope
kind demo_location, demo/scopes.py), and every figure is computed within that. The data: the
source `demo` (locations, features, pictures) and the sandbox schema demo (location_measurement, from
the pipeline demo_location_measurement). Removed with the demo set (playgroundctl demo-remove).

What the location widgets (one per file here) share; the demo's own types, regions and colours are in
../_common.py."""

from itertools import product

from playground_helpers.widgets import Param, Tiles, UUID, query, scope

from .._common import REGION_COLOURS, TILES, TYPE_COLOURS


METRICS = {"visits": "Visits", "unique_visitors": "Unique visitors", "avg_dwell_minutes": "Average dwell (min)"}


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


def weekly_visits(ids: list[str]):
    """Visits a week at these locations: their daily visits over the last four weeks measured, divided by four
    (location_id, visits_per_week)."""
    return query("curated", """
        select location_id::text as location_id, sum(value) / 4.0 as visits_per_week
        from demo.location_measurement
        where metric = 'visits' and period = 'day' and location_id::text = any(%(ids)s)
          and period_start > (select max(period_start) from demo.location_measurement where period = 'day') - 28
        group by 1""", ids=list(ids))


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
