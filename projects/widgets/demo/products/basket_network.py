"""Demo bought together: one of the demo's product widgets. What they share is in _products.py and ../_common.py.

    check("~/projects/widgets/demo/products/basket_network.py")
"""

from __future__ import annotations

from playground_helpers.widgets import Chart, Empty, List, Text, query, widget

from .._common import CATEGORY
from ._products import catalogue, monthly, params, periods, where


@widget(title="Demo bought together", category=CATEGORY, kind="summary", tags=["demo", "products"], tenant=True,
        emits=["subcategory"], columns=1, params=params("location_type", "region", "category", "subcategory"))
def demo_basket_network(location_type=None, region=None, category=None, subcategory=None):
    """Which lines are bought together: a network of the strongest pairs (lift: how much more often than by
    chance), each line sized by its revenue and coloured by its category. With a Subcategory, what goes with it."""
    cat = catalogue()
    w, p = where(location_type, region, l="a")
    pairs = query("demo", f"""
        select a.subcategory_a, a.subcategory_b, sum(a.baskets)::float8 as baskets,
               (sum(a.lift * a.baskets) / nullif(sum(a.baskets), 0))::float8 as lift
        from product_affinity a where true{w} group by 1, 2""", **p)
    if pairs.empty:
        return Empty("No baskets for this selection in your locations.")
    m = monthly(location_type, region, None, None)
    now, _, _ = periods(m, 12)
    size = m[now].groupby("subcategory").revenue.sum()
    lab = dict(zip(cat.subcategory, cat.subcategory_label))
    inside = set(cat[cat.category == category].subcategory) if category else None
    if subcategory:
        mine = pairs[(pairs.subcategory_a == subcategory) | (pairs.subcategory_b == subcategory)].copy()
        mine["other"] = mine.subcategory_b.where(mine.subcategory_a == subcategory, mine.subcategory_a)
        near = set(mine.sort_values("lift", ascending=False).other.head(8))
        edges = pairs[pairs.subcategory_a.isin(near | {subcategory}) & pairs.subcategory_b.isin(near | {subcategory})]
        edges = edges[(edges.lift >= 1.25) | edges.subcategory_a.eq(subcategory) | edges.subcategory_b.eq(subcategory)]
    else:
        edges = pairs[pairs.lift >= 1.3]
        if inside:
            edges = edges[edges.subcategory_a.isin(inside) | edges.subcategory_b.isin(inside)]
        edges = edges.assign(score=edges.lift * edges.baskets ** 0.5).sort_values("score", ascending=False).head(48)
    used = sorted(set(edges.subcategory_a) | set(edges.subcategory_b))
    nodes = cat[cat.subcategory.isin(used)].assign(revenue=lambda d: d.subcategory.map(size).fillna(0))
    colours = dict(zip(cat.category_label, cat.colour))
    graph = Chart(edges, kind="graph", source="subcategory_a", target="subcategory_b", value="lift", format="decimal:1",
                  nodes=nodes[["subcategory", "subcategory_label", "category_label", "revenue"]], node="subcategory",
                  size="revenue", group="category_label", labels={"subcategory": "subcategory_label"},
                  colors=colours, height=400, emit={"subcategory": "subcategory"})
    if not subcategory:
        best = edges.sort_values("lift", ascending=False).iloc[0]
        return [Text(f"**{lab[best.subcategory_a]}** and **{lab[best.subcategory_b]}** sell together "
                     f"{best.lift:.1f}× more than chance", kind="finding"), graph]
    mine = mine.sort_values("lift", ascending=False).head(8).merge(
        cat[["subcategory", "subcategory_label", "colour"]], left_on="other", right_on="subcategory")
    mine["badge"] = mine.lift.map(lambda x: f"×{x:.1f}")
    return [*([Text(f"**{mine.subcategory_label.iat[0]}** goes best with {lab.get(subcategory, subcategory)}",
                    kind="finding")] if len(mine) else []), graph, List(mine, label="subcategory_label", value="baskets", badge="badge", bar=True, color="colour",
                        format="compact", title=f"Bought with {lab.get(subcategory, subcategory)} (baskets, last 3 months)",
                        emit={"subcategory": "other"})]
