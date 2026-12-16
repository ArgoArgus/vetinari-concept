"""Demo top movers: one of the demo's product widgets. What they share is in _products.py and ../_common.py.

    check("~/projects/widgets/demo/products/top_movers.py")
"""

from __future__ import annotations

import pandas as pd

from playground_helpers.widgets import Empty, List, widget

from .._common import CATEGORY, MONEY, TYPE_COLOURS
from ._products import catalogue, monthly, params, pct, per_location, periods, selection_label


@widget(title="Demo top movers", category=CATEGORY, kind="summary", tags=["demo", "products"], tenant=True,
        emits=["category", "subcategory", "location_id"], columns=2,
        params=params("location_type", "region", "category", "subcategory", "months"))
def demo_top_movers(location_type=None, region=None, category=None, subcategory=None, months=12):
    """What is rising and what is falling on the same months a year before: lines (within the Category chosen),
    or, with a Subcategory, your locations for it. Bars are revenue now; click one to select it."""
    cat = catalogue()
    if subcategory:
        df = per_location(location_type, region, category, subcategory, months)
        df = df[(df.revenue > 0) & (df.revenue_ly > 0)].copy()
        if df.empty:
            return Empty("Nothing sold a year before to compare with.")
        df["badge"] = df.growth.map(pct)
        df["sub"] = df.location_type + ", " + df.region
        df["tone"] = df.growth.map(lambda g: "good" if g > 0 else "bad")
        df["colour"] = df.location_type.map(TYPE_COLOURS)
        common = dict(label="name", subtitle="sub", value="revenue", badge="badge", tone="tone", color="colour",
                      bar=True, format=MONEY, emit={"location_id": "location_id"}, limit=7)
        lab = selection_label(cat, category, subcategory)
        return [List(df.sort_values("growth", ascending=False).head(7), title=f"Rising: {lab}, a month", **common),
                List(df.sort_values("growth").head(7), title=f"Falling: {lab}, a month", **common)]
    m = monthly(location_type, region, category, None)
    if m.empty:
        return Empty("No sales for this selection in your locations.")
    now, before, _ = periods(m, months)
    g = pd.DataFrame({"revenue": m[now].groupby("subcategory").revenue.sum(),
                      "before": m[before].groupby("subcategory").revenue.sum()}).dropna().reset_index()
    g = g[g.before > 0]
    g["growth"] = g.revenue / g.before - 1
    g = g.merge(cat, on="subcategory")
    g["badge"] = g.growth.map(pct)
    g["tone"] = g.growth.map(lambda x: "good" if x > 0 else "bad")
    common = dict(label="subcategory_label", subtitle="category_label", value="revenue", badge="badge", tone="tone",
                  color="colour", bar=True, format=MONEY, emit={"subcategory": "subcategory", "category": "category"},
                  limit=6)
    return [List(g.sort_values("growth", ascending=False).head(6), title="Rising", **common),
            List(g.sort_values("growth").head(6), title="Falling", **common)]
