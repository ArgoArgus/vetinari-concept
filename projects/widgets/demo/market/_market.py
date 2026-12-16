"""DEMO: the market on the map: where people are, where your locations are, and what they sell there.

The map comes first; the product categories are a way to slice it. Pick a category or a line and the map shows
which of your locations sell it (sized by what it takes there), which don't, and the busy places where people
are (the movement data) but none of your locations sells it nearby. A ward or a drawn area gets its own
breakdown: what sells there against Centurion as a whole, and how busy it is for the locations serving it.

All three are tenant-safe: a tenant sees its own locations (its granted regions and types) and the movement in
its regions. They take the same Type, Region, Category and Subcategory parameters as the other demo widgets, so
one dashboard filter narrows them all (dashboard demo-market-map).

What the market widgets (one per file here) share; the demo's own types, regions and colours are in
../_common.py."""

from __future__ import annotations

import pandas as pd
from itertools import product

from playground_helpers.widgets import Param, Tiles, query, scope

from .._common import REGIONS, REGION_COLOURS, TILES, TYPES


CELL = 0.004          # degrees: the busy-place grid (~400 m)
NEAR = 0.006          # degrees: "nearby" (~600 m)
PERIODS = {1: "Last day", 7: "Last 7 days", 30: "Last 30 days", 90: "Last 90 days"}
STATUS_COLOURS = {"sells it": "#16a34a", "doesn't sell it": "#94a3b8", "busy, none of yours nearby": "#f97316"}


# --- scope: like the location widgets' (locations/_locations.py), for these tables -----------------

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
        params[f"{dim}s"] = list(granted)
    return sql, params


def narrowed(alias: str = "l", location_type=None, region=None) -> tuple[str, dict]:
    sql, params = within(alias)
    if location_type:
        sql, params = sql + f" and {alias}.location_type = %(want_type)s", {**params, "want_type": location_type}
    if region:
        sql, params = sql + f" and {alias}.region = %(want_region)s", {**params, "want_region": region}
    return sql, params


def movement_regions(region=None) -> list[str] | None:
    """The regions whose movement may be shown: the tenant's granted ones (narrowed to Region); None: all."""
    s = scope()
    granted = None if s is None or "*" in s.values("region") else list(s.values("region"))
    if region:
        return [region] if granted is None or region in granted else []
    return granted


def layers(**asked) -> list[dict]:
    """Tile filters: one layer per granted combination of the dimensions asked for (as locations/_locations.py)."""
    s = scope()
    if s is None:
        return [{k: v for k, v in asked.items() if v}]
    choices = []
    for dim, want in asked.items():
        granted = s.values(dim)
        if "*" in granted:
            choices.append([want])
        elif want:
            choices.append([want] if want in granted else [])
        else:
            choices.append(list(granted))
    return [{k: v for k, v in zip(asked, combo) if v} for combo in product(*choices)]


# --- parameters: the same as the product widgets' (products/_products.py: a dashboard filter binds both)

def pick_category(q: str, limit: int):
    """The categories your locations sell."""
    w, p = within()
    return query("demo", f"""
        select c.category as value, min(c.category_label) as label from product_categories c
        where c.category_label ilike %(q)s and exists (
          select 1 from location_products lp join locations l using (location_id) where lp.category = c.category{w})
        group by c.category order by min(c.category_label) limit %(n)s""", q=f"%{q}%", n=limit, **p)


def pick_subcategory(q: str, limit: int, category=None):
    """The lines your locations sell: within the Category chosen, if one is."""
    w, p = within()
    return query("demo", f"""
        select c.subcategory as value, c.subcategory_label as label from product_categories c
        where c.subcategory_label ilike %(q)s and (%(cat)s::text is null or c.category = %(cat)s) and exists (
          select 1 from location_products lp join locations l using (location_id) where lp.subcategory = c.subcategory{w})
        order by c.category_label, c.subcategory_label limit %(n)s""", q=f"%{q}%", n=limit, cat=category, **p)


def pick_ward(q: str, limit: int):
    return query("demo", """select ward_id as value, name || ' · ' || region as label from wards
                            where name ilike %(q)s order by fid limit %(n)s""", q=f"%{q}%", n=limit)


FILTERS = {
    "location_type": Param(str, label="Type", required=False, choices=TYPES),
    "region": Param(str, label="Region", required=False, choices=REGIONS),
    "category": Param(str, label="Category", required=False, lookup=pick_category, tenant_lookup=True,
                      pattern=r"[a-z_]{1,40}", help="A product category (groceries, beverages, ...)"),
    "subcategory": Param(str, label="Subcategory", required=False, lookup=pick_subcategory, tenant_lookup=True,
                         pattern=r"[a-z_]{1,40}", help="A line within a category (soft_drinks, airtime, ...)"),
}
PERIOD = Param(int, label="Period", required=False, default=7, choices=PERIODS)   # as the location widgets' days
SELECTION = {
    "ward_id": Param(str, label="Ward", required=False, lookup=pick_ward, scope="demo_ward",
                     help="A made-up ward (W01 to W24)"),
    "area": Param(str, label="Area", required=False, max_length=4000,
                  help="An area drawn on the map: lon lat,lon lat,..."),
}


# --- data ------------------------------------------------------------------------------------------

def chosen(category=None, subcategory=None) -> str:
    """What is chosen, by name: 'Ice cream', 'Snacks', or ''."""
    if subcategory:
        r = query("demo", "select subcategory_label as l from product_categories where subcategory = %(s)s", s=subcategory)
    elif category:
        r = query("demo", "select min(category_label) as l from product_categories where category = %(c)s", c=category)
    else:
        return ""
    return r.l.iat[0] if len(r) and r.l.iat[0] else (subcategory or category)


def sales_sql(category=None, subcategory=None) -> tuple[str, dict]:
    """Revenue a month per location over the last 3 complete months, for what is chosen (all lines if nothing)."""
    sql = """select s.location_id, sum(s.revenue)::float8 / 3 as revenue from product_sales s
             where s.month > (select max(month) from product_sales) - interval '3 months'"""
    p = {}
    if category:
        sql, p = sql + " and s.category = %(cat)s", {**p, "cat": category}
    if subcategory:
        sql, p = sql + " and s.subcategory = %(sub)s", {**p, "sub": subcategory}
    return sql + " group by 1", p


def locations(location_type=None, region=None, category=None, subcategory=None) -> pd.DataFrame:
    """Your locations (within scope and Type/Region): where they are, what they take a month for what is chosen,
    whether they sell it, and their visits over the last 7 days."""
    w, p = narrowed("l", location_type, region)
    s, sp = sales_sql(category, subcategory)
    df = query("demo", f"""
        select l.location_id::text as location_id, l.name, l.location_type, l.region, l.lat, l.lon,
               coalesce(x.revenue, 0) as revenue, x.location_id is not null as sells
        from locations l left join ({s}) x using (location_id) where true{w}""", **p, **sp)
    if df.empty:
        return df.assign(visits=[])
    v = query("curated", """
        select location_id::text as location_id, sum(value)::float8 as visits from demo.location_measurement
        where metric = 'visits' and period = 'day'
          and period_start > (select max(period_start) from demo.location_measurement where period = 'day') - 7
          and location_id::text = any(%(ids)s) group by 1""", ids=list(df.location_id))
    return df.merge(v, on="location_id", how="left").fillna({"visits": 0})


def unserved(sellers: pd.DataFrame, region=None, limit: int = 40, days: int = 7) -> pd.DataFrame:
    """The busiest ~400 m places (pings, last 7 days, in the regions you may see) with none of `sellers` within
    ~600 m, and the ward each is in: lat, lon (the cell's corner), pings, ward_id, ward."""
    regions = movement_regions(region)
    if regions == []:
        return pd.DataFrame(columns=["lat", "lon", "pings", "ward_id", "ward"])
    return query("demo", f"""
        with recent as (select geom, pings from movement_density
                        where day > (select max(day) from movement_density) - %(days)s
                          {"and region = any(%(regions)s)" if regions is not None else ""}),
             cells as (select ST_SnapToGrid(geom, {CELL}) as g, sum(pings)::int as pings from recent group by 1),
             mine as (select geom from locations where location_id::text = any(%(ids)s))
        select ST_Y(c.g) as lat, ST_X(c.g) as lon, c.pings, w.ward_id, w.name as ward
        from cells c left join wards w on ST_Contains(w.geom, ST_Centroid(ST_Expand(c.g, {CELL / 2})))
          {"and w.region = any(%(regions)s)" if regions is not None else ""}
        where not exists (select 1 from mine m where ST_DWithin(m.geom, c.g, {NEAR}))
        order by c.pings desc limit %(n)s""", ids=list(sellers.location_id), n=limit, days=int(days),
                 **({"regions": regions} if regions is not None else {}))


CHOSEN = {"the ward chosen": "#e11d48"}


def ward_focus(ward_id=None) -> tuple:
    """A ward chosen in the sidebar: (its bounds to zoom to, a one-row frame with its outline), or (None, empty)."""
    none = pd.DataFrame(columns=["geometry", "status", "name"])
    if not ward_id:
        return None, none
    w = query("demo", """select name, ST_AsGeoJSON(geom) as gj, ST_XMin(geom) as w, ST_YMin(geom) as s,
                                ST_XMax(geom) as e, ST_YMax(geom) as n from wards where ward_id = %(w)s""", w=ward_id)
    if w.empty:
        return None, none
    import json
    r = w.iloc[0]
    return ((float(r.w), float(r.s), float(r.e), float(r.n)),
            pd.DataFrame([{"geometry": json.loads(r.gj), "status": "the ward chosen", "name": r["name"]}]))


def cell_shape(lat: float, lon: float) -> dict:
    return {"type": "Polygon", "coordinates": [[[lon, lat], [lon + CELL, lat], [lon + CELL, lat + CELL],
                                                [lon, lat + CELL], [lon, lat]]]}


def money(v) -> str:
    v = float(v or 0)
    for div, unit in ((1e6, "M"), (1e3, "K")):
        if abs(v) >= div:
            return f"R {v / div:.1f}{unit}"
    return f"R {v:.0f}"


def movement_tiles(region=None, days: int = 7) -> list[Tiles]:
    return [Tiles(TILES, "demo_movement", kind="heatmap", weight="pings", filters={**f, "days": days}, opacity=0.55,
                  name=f"Movement, {PERIODS.get(days, f'last {days} days').lower()}")
            for f in layers(region=region)]


def ward_tiles(region=None) -> list[Tiles]:
    return [Tiles(TILES, "demo_wards", kind="fill", filters=f, color="region", colors=REGION_COLOURS, opacity=0.08, name="Wards",
                  label="name", popup=["region"], emit={"ward_id": "ward_id"}) for f in layers(region=region)]


# --- the widgets -----------------------------------------------------------------------------------


# --- movement -------------------------------------------------------------------------------------

def ward_movement(days: int = 7, region=None) -> pd.DataFrame:
    """Pings per ward over the last `days` and the `days` before (in the regions you may see): ward_id, ward,
    region, now, before (None where the data doesn't reach that far back)."""
    regions = movement_regions(region)
    if regions == []:
        return pd.DataFrame(columns=["ward_id", "ward", "region", "now", "before"])
    rcond = "and region = any(%(regions)s)" if regions is not None else ""
    wcond = "where w.region = any(%(regions)s)" if regions is not None else ""
    df = query("demo", f"""
        with span as (select max(day) as last, min(day) as first from movement_density),
             cells as (select geom,
                              sum(pings) filter (where day > (select last from span) - %(days)s)::float8 as now,
                              sum(pings) filter (where day <= (select last from span) - %(days)s)::float8 as before
                       from movement_density where day > (select last from span) - 2 * %(days)s {rcond} group by geom)
        select w.ward_id, w.name as ward, w.region, sum(c.now)::float8 as now, sum(c.before)::float8 as before,
               (select last - 2 * %(days)s >= first - 1 from span) as complete
        from cells c join wards w on ST_Contains(w.geom, c.geom) {wcond}
        group by 1, 2, 3 order by now desc nulls last""", days=int(days),
               **({"regions": regions} if regions is not None else {}))
    if len(df):
        df.loc[~df.complete.astype(bool), "before"] = None
    return df.drop(columns=["complete"], errors="ignore")
