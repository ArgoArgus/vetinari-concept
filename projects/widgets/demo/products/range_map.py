"""Demo range map: one of the demo's product widgets. What they share is in _products.py and ../_common.py.

    check("~/projects/widgets/demo/products/range_map.py")
"""

from __future__ import annotations

from playground_helpers.widgets import Empty, Map, Param, Text, Tiles, widget

from .._common import CATEGORY, CENTURION, MONEY, REGION_COLOURS, TILES, TYPE_COLOURS
from ._products import catalogue, gaps, money, params, pct, per_location, selection_label, span_label, ward_filters


@widget(title="Demo range map", category=CATEGORY, kind="picker", tags=["demo", "products", "map"], tenant=True,
        emits=["location_id", "ward_id"], columns=1,
        params=params("location_type", "region", "category", "subcategory", "months",
                      show=Param(str, label="Show", required=False, default="revenue",
                                 choices={"revenue": "What they take", "growth": "Growth on last year",
                                          "gaps": "Gaps in the range"})))
def demo_range_map(location_type=None, region=None, category=None, subcategory=None, months=12, show="revenue"):
    """Your locations on the map for what is chosen: bubbles by revenue (coloured by type), by growth on a year
    before, or the gaps: locations that don't sell it though most of their peers (the same type, same region)
    do, sized by what a peer of their size takes for it. Click a location to pick it, a ward to select it."""
    cat = catalogue()
    df = per_location(location_type, region, category, subcategory, months)
    if df.empty:
        return Empty("No demo locations to show.")
    label = selection_label(cat, category, subcategory)
    wards = [Tiles(TILES, "demo_wards", kind="fill", filters=f, color="region", colors=REGION_COLOURS, opacity=0.07, name="Wards",
                   label="name", popup=["region"], emit={"ward_id": "ward_id"}) for f in ward_filters(region)]
    base = dict(lat="lat", lon="lon", label="name", emit={"location_id": "location_id"}, overlays=wards, name="Your locations",
                center=CENTURION, zoom=11.3, height=470, span="full", format=MONEY)
    df["type"] = df.location_type
    df["a_month"] = df.revenue.map(money)
    df["vs_last_year"] = df.growth.map(pct)
    if show == "gaps":
        if not (category or subcategory):
            return Empty("Pick a category or a line to see which of your locations don't sell it yet, though most of "
                         "their peers do.")
        g = gaps(df)
        g["status"] = g.sells.map({True: "Sells it"}).where(g.sells, g.opportunity.gt(0).map(
            {True: "Gap: most peers sell it", False: "Rarely sold by its kind"}))
        g["size"] = g.revenue.where(g.sells, g.opportunity)
        g["could_take"] = g.opportunity.map(lambda v: f"{money(v)} a month" if v else "")
        opp = g[g.opportunity > 0]
        head = (f"**{len(opp)} locations** could add {label}: about **{money(opp.opportunity.sum())} a month**"
                if len(opp) else f"Every location whose peers sell {label} sells it too")
        return [Text(head, kind="finding"), Map(g, color="status", size="size", popup=["type", "status", "a_month", "could_take"],
                                colors={"Sells it": "#0284c7", "Gap: most peers sell it": "#f97316",
                                        "Rarely sold by its kind": "#94a3b8"}, **base)]
    sold = df[df.revenue > 0].copy()
    if sold.empty:
        return Empty(f"None of your locations sold {label} in the {span_label(months)}.")
    if show == "growth":
        sold["growth_capped"] = sold.growth.clip(-0.5, 0.5)
        up = (sold.growth > 0).mean()
        head = f"**{up:.0%}** of the locations selling {label} grew on last year"
        return [Text(head, kind="finding"), Map(sold, shade="growth_capped", size="revenue", popup=["type", "a_month", "vs_last_year"],
                                shade_colors=["#dc2626", "#16a34a"], **{**base, "format": "percent:0"})]
    top = sold.sort_values("revenue", ascending=False).iloc[0]
    head = f"**{top['name']}** takes the most: {money(top.revenue)} a month"
    return [Text(head, kind="finding"), Map(sold, color="type", size="revenue", popup=["region", "a_month", "vs_last_year"],
                            colors=TYPE_COLOURS, **base)]
