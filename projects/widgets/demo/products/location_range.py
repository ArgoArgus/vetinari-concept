"""Demo location range: one of the demo's product widgets. What they share is in _products.py and ../_common.py.

    check("~/projects/widgets/demo/products/location_range.py")
"""

from __future__ import annotations

import pandas as pd

from playground_helpers.widgets import Chart, Empty, Kpi, List, Text, query, widget

from .._common import CATEGORY, MONEY
from ._products import LOCATION, PLURAL, catalogue, change, within


@widget(title="Demo location range", category=CATEGORY, kind="detail", tags=["demo", "products"], tenant=True,
        emits=["subcategory"], columns=2, params={"location_id": LOCATION})
def demo_location_range(location_id):
    """One location's range against its peers (your locations of the same type): its revenue and two years'
    trend, how much of the range its peers carry it carries too, its mix by category against theirs, and the
    lines it doesn't sell that most of them do, with what one could take."""
    loc = query("demo", """select l.name, l.location_type, l.region from locations l where l.location_id = %(id)s""",
                id=str(location_id))
    if loc.empty:
        return Empty("No such demo location.")
    r = loc.iloc[0]
    w, p = within()
    cat = catalogue()
    sales = query("demo", f"""
        with last as (select max(month) as m from product_sales)
        select s.location_id::text = %(id)s as mine, s.location_id::text as location_id, s.category, s.subcategory,
               sum(s.revenue)::float8 as revenue, sum(s.oos_days)::float8 as oos, count(*)::int as months
        from product_sales s join locations l using (location_id)
        where l.location_type = %(t)s and s.month > (select m from last) - interval '12 months'{w}
        group by 1, 2, 3, 4""", id=str(location_id), t=r.location_type, **p)
    trend = query("demo", """
        select month, category, sum(revenue)::float8 as revenue from product_sales where location_id = %(id)s
        group by 1, 2 order by 1""", id=str(location_id))
    price = query("demo", """select (avg(price_index))::float8 as p, count(*)::int as n from location_products
                             where location_id = %(id)s and dropped_on is null""", id=str(location_id))
    mine = sales[sales.mine]
    peers = sales[~sales.mine]
    n_peers = peers.location_id.nunique()
    if mine.empty:
        return Empty(f"{r['name']} has no sales in the last 12 months.")
    share = peers.groupby("subcategory").location_id.nunique() / max(n_peers, 1)
    common = set(share[share >= 0.5].index)
    sells = set(mine.subcategory)
    done = len(common & sells) / len(common) if common else 1.0
    # Mix: each category's share of revenue, this location against its peers' (all of them together).
    labels = dict(zip(cat.category, cat.category_label))
    mix = pd.DataFrame({"This location": mine.groupby("category").revenue.sum() / mine.revenue.sum(),
                        f"Your {PLURAL[r.location_type]}": peers.groupby("category").revenue.sum() / max(peers.revenue.sum(), 1)}
                       ).fillna(0).reset_index().rename(columns={"index": "category"})
    mix["category"] = mix.category.map(labels)
    # Gaps: lines most peers sell and it doesn't; what one of them typically takes, scaled to this location.
    per = peers.groupby(["location_id", "subcategory"], as_index=False).revenue.sum()
    per["share"] = per.revenue / per.location_id.map(peers.groupby("location_id").revenue.sum())
    typical = per.groupby("subcategory").share.median()
    gaps_ = pd.DataFrame({"subcategory": sorted(common - sells)})
    gaps_["could_take"] = gaps_.subcategory.map(typical).fillna(0) * mine.revenue.sum() / 12
    gaps_["peers"] = gaps_.subcategory.map(share).map(lambda x: f"{x:.0%} of peers")
    gaps_ = gaps_.merge(cat, on="subcategory").sort_values("could_take", ascending=False).head(8)
    monthly_total = trend.groupby("month").revenue.sum()
    yoy = change(monthly_total.iloc[-12:].sum(), monthly_total.iloc[-24:-12].sum()) if len(monthly_total) >= 24 else None
    figures = {"revenue": mine.revenue.sum(), "yoy": yoy, "spark": list(monthly_total),
               "lines": len(sells), "avail": 1 - mine.oos.sum() / (mine.months.sum() * 30),
               "price": price.p.iat[0] if len(price) else None}
    trend["month"] = pd.to_datetime(trend.month).dt.strftime("%Y-%m")
    trend = trend.merge(cat.drop_duplicates("category")[["category", "category_label"]], on="category")
    blocks = [
        Text(f"**{r['name']}** · a {r.location_type} in the {r.region}: it carries **{len(common & sells)} of the "
             f"{len(common)} lines** most of your {n_peers} other {PLURAL[r.location_type]} sell."
             if n_peers else f"**{r['name']}** · a {r.location_type} in the {r.region}.", span="full"),
        Kpi(figures, value=["revenue", "lines", "avail", "price"], delta=["yoy", None, None, None],
            spark=["spark", None, None, None], label=["Revenue, 12 months", "Lines sold", "On the shelf", "Price index"],
            caption=["vs the 12 before", None, "of days", "market = 100"],
            format=[MONEY, "int", "percent:1", "decimal:0"], span="full"),
        Chart({"range": round(done * 100)}, kind="gauge", value="range", format="int", max=100, height=190,
              title="Range against peers (%)", colors={"range": "#0284c7"}, span=1),
        Chart(mix, kind="radar", x="category", y=list(mix.columns[1:]), format="percent:0", height=230,
              title="Mix by category", colors={"This location": "#ea580c"}, span=1),
    ]
    if len(gaps_):
        blocks.append(List(gaps_, label="subcategory_label", subtitle="peers", value="could_take", bar=True,
                           color="colour", format=MONEY, title="Gaps: lines its peers sell (what it could take a month)",
                           emit={"subcategory": "subcategory"}, span="full", limit=8))
    blocks.append(Chart(trend, kind="bar", x="month", y="revenue", series="category", stack=True, format=MONEY,
                        height=220, title="Revenue by month", labels={"category": "category_label"},
                        colors=dict(zip(cat.category_label, cat.colour)), span="full"))
    return blocks
