"""Demo market overview: one of the demo's market widgets. What they share is in _market.py and ../_common.py.

    check("~/projects/widgets/demo/market/market_overview.py")
"""

from __future__ import annotations

from playground_helpers.widgets import Empty, Kpi, List, query, widget

from .._common import CATEGORY, MONEY
from ._market import FILTERS, STATUS_COLOURS, chosen, locations, movement_regions, narrowed, sales_sql, unserved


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
    regions = movement_regions(region)      # a ward is in scope by its own region (demo/scopes.py)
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
