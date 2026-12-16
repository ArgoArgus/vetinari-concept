"""Demo market in an area: one of the demo's market widgets. What they share is in _market.py and ../_common.py.

    check("~/projects/widgets/demo/market/market_area.py")
"""

from __future__ import annotations

from playground_helpers.widgets import Empty, Kpi, List, Table, Text, query, widget

from .._common import CATEGORY, MONEY
from ._market import FILTERS, SELECTION, chosen, locations, movement_regions, narrowed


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
