"""DEMO: the market on the map: where people are, where your locations are, and what they sell there.

The map comes first; the product categories are a way to slice it. Pick a category or a line and the map shows
which of your locations sell it (sized by what it takes there), which don't, and the busy places where people
are (the movement data) but none of your locations sells it nearby. A ward or a drawn area gets its own
breakdown: what sells there against Centurion as a whole, and how busy it is for the locations serving it.

All three are tenant-safe: a tenant sees its own locations (its granted regions and types) and the movement in
its regions. They take the same Type, Region, Category and Subcategory parameters as the other demo widgets, so
one dashboard filter narrows them all (dashboard demo-market-map).

    from playground_helpers import check
    check("~/projects/widgets/demo_market.py")
"""

from __future__ import annotations

from itertools import product

import pandas as pd

from playground_helpers.widgets import Chart, Empty, Kpi, List, Map, Param, Table, Text, Tiles, query, scope, widget

CATEGORY = "Demo"
TYPES = ["shop", "kiosk", "depot", "station"]
REGIONS = ["north", "south", "east", "west", "central"]
TYPE_COLOURS = {"shop": "#2f7d5b", "kiosk": "#d97706", "depot": "#475569", "station": "#b91c1c"}
REGION_COLOURS = {"north": "#1EAFFB", "south": "#03DAC5", "east": "#FF8007", "west": "#A4E83A", "central": "#FF3902"}
CENTURION = (28.185, -25.862)
TILES = "demo-tiles"
MONEY = "currency:ZAR:compact"
CELL = 0.004          # degrees: the busy-place grid (~400 m)
NEAR = 0.006          # degrees: "nearby" (~600 m)
STATUS_COLOURS = {"sells it": "#16a34a", "doesn't sell it": "#94a3b8", "busy, none of yours nearby": "#f97316"}


# --- scope: the same rules as demo_locations.py (each widget file loads on its own) -----------------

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
    """Tile filters: one layer per granted combination of the dimensions asked for (as demo_locations.py)."""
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


# --- parameters: the same as demo_products.py's (a dashboard filter binds both) ----------------------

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


def unserved(sellers: pd.DataFrame, region=None, limit: int = 40) -> pd.DataFrame:
    """The busiest ~400 m places (pings, last 7 days, in the regions you may see) with none of `sellers` within
    ~600 m, and the ward each is in: lat, lon (the cell's corner), pings, ward_id, ward."""
    regions = movement_regions(region)
    if regions == []:
        return pd.DataFrame(columns=["lat", "lon", "pings", "ward_id", "ward"])
    return query("demo", f"""
        with recent as (select geom, pings from movement_density
                        where day > (select max(day) from movement_density) - 7
                          {"and region = any(%(regions)s)" if regions is not None else ""}),
             cells as (select ST_SnapToGrid(geom, {CELL}) as g, sum(pings)::int as pings from recent group by 1),
             mine as (select geom from locations where location_id::text = any(%(ids)s))
        select ST_Y(c.g) as lat, ST_X(c.g) as lon, c.pings, w.ward_id, w.name as ward
        from cells c left join wards w on ST_Contains(w.geom, ST_Centroid(ST_Expand(c.g, {CELL / 2})))
          {"and w.region = any(%(regions)s)" if regions is not None else ""}
        where not exists (select 1 from mine m where ST_DWithin(m.geom, c.g, {NEAR}))
        order by c.pings desc limit %(n)s""", ids=list(sellers.location_id), n=limit,
                 **({"regions": regions} if regions is not None else {}))


def cell_shape(lat: float, lon: float) -> dict:
    return {"type": "Polygon", "coordinates": [[[lon, lat], [lon + CELL, lat], [lon + CELL, lat + CELL],
                                                [lon, lat + CELL], [lon, lat]]]}


def money(v) -> str:
    v = float(v or 0)
    for div, unit in ((1e6, "M"), (1e3, "K")):
        if abs(v) >= div:
            return f"R {v / div:.1f}{unit}"
    return f"R {v:.0f}"


def movement_tiles(region=None) -> list[Tiles]:
    return [Tiles(TILES, "demo_movement", kind="heatmap", weight="pings", filters={**f, "days": 7}, opacity=0.55)
            for f in layers(region=region)]


def ward_tiles(region=None) -> list[Tiles]:
    return [Tiles(TILES, "demo_wards", kind="fill", filters=f, color="region", colors=REGION_COLOURS, opacity=0.08,
                  label="name", popup=["region"], emit={"ward_id": "ward_id"}) for f in layers(region=region)]


# --- the widgets -----------------------------------------------------------------------------------

@widget(title="Demo market map", category=CATEGORY, kind="picker", tags=["demo", "map", "movement", "products"],
        tenant=True, emits=["location_id", "ward_id", "area"], columns=1, params=dict(FILTERS))
def demo_market_map(location_type=None, region=None, category=None, subcategory=None):
    """Where people are (last week's movement, as heat) and your locations over it, sized by what they take a
    month. Choose a category or a line: the locations that sell it, the ones that don't, and the busy places with
    none of yours selling it within ~600 m (orange squares). Click a location or a ward; draw an area."""
    locs = locations(location_type, region, category, subcategory)
    if locs.empty:
        return Empty("No locations to show.")
    overlays = [*movement_tiles(region), *ward_tiles(region)]
    rows = locs.assign(geometry=[{"type": "Point", "coordinates": [lo, la]} for lo, la in zip(locs.lon, locs.lat)],
                       a_month=locs.revenue.round(0), visits_7_days=locs.visits.astype(int))
    if not (category or subcategory):
        rows["status"] = rows.location_type
        return Map(rows, geometry="geometry", color="status", colors=TYPE_COLOURS, size="revenue", label="name",
                   popup=["location_type", "region", "a_month", "visits_7_days"], format=MONEY,
                   emit={"location_id": "location_id"}, overlays=overlays, center=CENTURION, zoom=11.5, height=520,
                   draw="area", span="full")
    rows["status"] = rows.sells.map({True: "sells it", False: "doesn't sell it"})
    rows["size"] = rows.revenue.where(rows.sells)
    gaps = unserved(rows[rows.sells], region, limit=30)
    if len(gaps):
        gaps = gaps.assign(geometry=[cell_shape(a, o) for a, o in zip(gaps.lat, gaps.lon)],
                           status="busy, none of yours nearby", name=gaps.ward.fillna("Centurion"),
                           pings_7_days=gaps.pings, location_id=None, size=None)
    shown = pd.concat([gaps, rows], ignore_index=True) if len(gaps) else rows
    return Map(shown, geometry="geometry", color="status", colors=STATUS_COLOURS, size="size", label="name",
               popup=[c for c in ("location_type", "a_month", "visits_7_days", "pings_7_days") if c in shown],
               format=MONEY, emit={"location_id": "location_id"}, overlays=overlays, center=CENTURION, zoom=11.5,
               height=520, draw="area", span="full")


@widget(title="Demo market overview", category=CATEGORY, kind="summary", tags=["demo", "movement", "products"],
        tenant=True, emits=["category", "ward_id", "location_id"], columns=1, params=dict(FILTERS))
def demo_market_overview(location_type=None, region=None, category=None, subcategory=None):
    """The market across your locations, for what is chosen: how many sell it and what it takes, where the busy
    places are that no location of yours serves (click one for its ward), and where it sells best. With nothing
    chosen: what your locations sell, by category (click one to choose it)."""
    locs = locations(location_type, region, category, subcategory)
    if locs.empty:
        return Empty("No locations in scope.")
    what = chosen(category, subcategory)
    if not what:
        w, p = narrowed("l", location_type, region)
        mix = query("demo", f"""
            select s.category, min(c.category_label) as label, min(c.colour) as colour, sum(s.revenue)::float8 / 3 as revenue
            from product_sales s join locations l using (location_id)
            join product_categories c on c.subcategory = s.subcategory
            where s.month > (select max(month) from product_sales) - interval '3 months'{w}
            group by 1 order by revenue desc""", **p)
        total = mix.revenue.sum() or 1
        mix["share"] = mix.revenue / total
        return [
            Kpi({"n": len(locs), "visits": locs.visits.sum(), "revenue": locs.revenue.sum()},
                value=["n", "visits", "revenue"], label=["Your locations", "Visits, 7 days", "Sales a month"],
                format=["int", "compact", MONEY]),
            List(mix, title="What they sell", label="label", value="revenue", format=MONEY, bar=True,
                 color="colour", emit={"category": "category"}),
        ]
    sellers = locs[locs.sells]
    gaps = unserved(sellers, region, limit=200)
    by_ward = (gaps.dropna(subset=["ward_id"]).groupby(["ward_id", "ward"], as_index=False)
               .agg(pings=("pings", "sum"), places=("pings", "size")).sort_values("pings", ascending=False).head(5))
    by_ward["note"] = by_ward.places.map(lambda n: f"{n} busy place{'s' if n > 1 else ''}, none of yours within 600 m")
    by_ward["colour"] = STATUS_COLOURS["busy, none of yours nearby"]      # as the squares on the map
    w, p = narrowed("l", location_type, region)
    s, sp = sales_sql(category, subcategory)
    regions = movement_regions(region)      # a ward is in scope by its own region (scopes_demo.py)
    if regions is not None:
        w, p = w + " and wd.region = any(%(ward_regions)s)", {**p, "ward_regions": regions}
    wards = query("demo", f"""
        select wd.ward_id, wd.name as ward, sum(x.revenue)::float8 as revenue, count(*)::int as sellers
        from ({s}) x join locations l using (location_id) join wards wd on ST_Contains(wd.geom, l.geom)
        where true{w} group by 1, 2 order by revenue desc limit 5""", **p, **sp)
    wards["note"] = wards.sellers.map(lambda n: f"{n} location{'s' if n > 1 else ''} sell it")
    out = [Kpi({"sellers": len(sellers), "of": len(sellers) / len(locs), "revenue": sellers.revenue.sum(),
                "visits": sellers.visits.sum()},
               value=["sellers", "revenue", "visits"], label=[f"Selling {what}", "Sales a month",
                                                              "Visits there, 7 days"],
               caption=[f"{len(sellers) / len(locs):.0%} of your {len(locs)}", None, None],
               format=["int", MONEY, "compact"])]
    if len(by_ward):
        out.append(List(by_ward, title=f"Busy, but nowhere to buy {what}", label="ward", subtitle="note",
                        value="pings", format="compact", bar=True, color="colour", emit={"ward_id": "ward_id"}))
    if len(wards):
        out.append(List(wards, title="Where it sells best", label="ward", subtitle="note", value="revenue",
                        format=MONEY, bar=True, emit={"ward_id": "ward_id"}))
    return out


@widget(title="Demo market in an area", category=CATEGORY, kind="summary", tags=["demo", "map", "movement", "products"],
        tenant=True, emits=["category", "location_id"], columns=1, params={**SELECTION, **FILTERS})
def demo_market_area(ward_id=None, area=None, location_type=None, region=None, category=None, subcategory=None):
    """A ward or a drawn area: how busy it is (movement) and how well your locations there serve it, what sells
    there against Centurion (more or less of each category's share), and its locations, for what is chosen."""
    w, p = narrowed("l", location_type, region)
    if ward_id:
        head = query("demo", "select name || ' · ' || region as t, ST_AsText(geom) as wkt from wards where ward_id = %(w)s",
                     w=ward_id)
        if head.empty:
            return Empty("No such ward.")
        title, wkt = head.t.iat[0], head.wkt.iat[0]
    elif area:
        pts = [p_.split() for p_ in area.split(",") if p_.strip()]
        try:
            coords = [(float(a), float(b)) for a, b in pts]
        except ValueError:
            return Empty("That drawn area can't be read; draw it again.")
        if len(coords) < 3:
            return Empty("Draw at least three points.")
        coords.append(coords[0])
        title, wkt = "The area you drew", "POLYGON((" + ", ".join(f"{a} {b}" for a, b in coords) + "))"
    else:
        return Empty("Select a ward or draw an area on the map.")
    regions = movement_regions(region)
    busy = query("demo", f"""
        select coalesce(sum(pings), 0)::float8 as pings,
               round((ST_Area(ST_GeomFromText(%(wkt)s, 4326)::geography) / 1e6)::numeric, 1)::float8 as km2
        from movement_density where day > (select max(day) from movement_density) - 7
          and ST_Contains(ST_GeomFromText(%(wkt)s, 4326), geom)
          {"and region = any(%(regions)s)" if regions is not None else ""}""",
                 wkt=wkt, **({"regions": regions} if regions is not None else {}))
    pings, km2 = busy.pings.iat[0], busy.km2.iat[0]
    locs = locations(location_type, region, category, subcategory)
    inside = query("demo", f"""select l.location_id::text as location_id from locations l
                              where ST_Contains(ST_GeomFromText(%(wkt)s, 4326), l.geom){w}""", wkt=wkt, **p)
    here = locs[locs.location_id.isin(inside.location_id)]
    what = chosen(category, subcategory)
    serving = here[here.sells] if what else here
    out = [Text(f"**{title}** · {km2} km²"),
           Kpi({"pings": pings, "n": len(serving), "per": pings / len(serving) if len(serving) else None,
                "revenue": serving.revenue.sum()},
               value=["pings", "n", "per", "revenue"],
               label=["Pings, last 7 days", f"Selling {what}" if what else "Your locations", "Pings per location",
                      "Sales a month"],
               caption=[None, None, "none of yours here" if not len(serving) else None, None],
               format=["compact", "int", "compact", MONEY])]
    # What sells here against Centurion: each category's share of sales here, less its share everywhere.
    mix = query("demo", f"""
        with s as (select s.category, sum(s.revenue)::float8 as revenue,
                          bool_or(ST_Contains(ST_GeomFromText(%(wkt)s, 4326), l.geom)) as any_here,
                          sum(s.revenue) filter (where ST_Contains(ST_GeomFromText(%(wkt)s, 4326), l.geom))::float8 as here
                   from product_sales s join locations l using (location_id)
                   where s.month > (select max(month) from product_sales) - interval '3 months'{w} group by 1)
        select s.category, c.label, c.colour, s.here, s.revenue from s
        join (select category, min(category_label) as label, min(colour) as colour from product_categories group by 1) c
          using (category)""", wkt=wkt, **p)
    if mix.here.notna().any():
        mix = mix.fillna({"here": 0})
        mix["vs"] = mix.here / mix.here.sum() - mix.revenue / mix.revenue.sum()
        mix["note"] = mix.vs.map(lambda v: "as in Centurion" if abs(v) < 0.005
                                 else f"{v * 100:+.0f} points against Centurion")
        mix["share"] = mix.here / mix.here.sum()
        out.append(List(mix.sort_values("here", ascending=False), title="What sells here", label="label",
                        subtitle="note", value="share", format="percent:0", bar=True, color="colour",
                        emit={"category": "category"}))
    if len(here):
        t = here.sort_values(["revenue", "visits"], ascending=False).head(10)
        out.append(Table(t, columns={"name": "Location", "location_type": "Type", "revenue": "A month",
                                     "visits": "Visits, 7 days"},
                         format={"revenue": MONEY, "visits": "int"}, emit={"location_id": "location_id"},
                         page_size=10, title=f"Your locations here{' · ' + what if what else ''}"))
    else:
        out.append(Empty("None of your locations is in it."))
    return out
