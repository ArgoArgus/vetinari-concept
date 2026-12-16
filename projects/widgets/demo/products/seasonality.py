"""Demo seasonality: one of the demo's product widgets. What they share is in _products.py and ../_common.py.

    check("~/projects/widgets/demo/products/seasonality.py")
"""

from __future__ import annotations

import pandas as pd

from playground_helpers.widgets import Chart, Empty, Text, widget

from .._common import CATEGORY
from ._products import MONTHS_LONG, MONTH_NAMES, catalogue, monthly, params, pct


@widget(title="Demo seasonality", category=CATEGORY, kind="summary", tags=["demo", "products"], tenant=True,
        emits=["subcategory"], columns=1, params=params("location_type", "region", "category"))
def demo_seasonality(location_type=None, region=None, category=None):
    """When each line sells: every calendar month against the line's average month (two years of sales), the
    most seasonal lines first (or every line of the Category chosen). Click a cell to select the line."""
    cat = catalogue()
    m = monthly(location_type, region, category, None)
    if m.empty:
        return Empty("No sales for this selection in your locations.")
    m["moy"] = m.month.dt.month
    by = m.groupby(["subcategory", "moy"]).revenue.mean().unstack()
    idx = by.div(by.mean(axis=1), axis=0) - 1
    swing = (idx.max(axis=1) - idx.min(axis=1)).sort_values(ascending=False)
    keep = swing.index if category else swing.index[:12]
    cells = idx.loc[keep].stack().rename("vs_average").reset_index()
    cells["month"] = cells.moy.map(lambda k: MONTH_NAMES[int(k) - 1])
    cells = cells.merge(cat[["subcategory", "subcategory_label"]], on="subcategory")
    cells["subcategory"] = pd.Categorical(cells.subcategory, categories=list(keep), ordered=True)
    cells = cells.sort_values(["subcategory", "moy"])
    cells["subcategory"] = cells.subcategory.astype(str)
    k = m.month.max().month % 12 + 1
    upcoming = idx.loc[keep][k].sort_values()
    lab = dict(zip(cat.subcategory, cat.subcategory_label))
    hi = upcoming.index[-1]
    return [
        Text(f"**{MONTHS_LONG[k - 1]}:** stock up on {lab[hi]} ({pct(upcoming[hi])} on its usual month)", kind="finding"),
        Chart(cells, kind="heatmap", x="month", y="subcategory", value="vs_average", format="percent:0",
              labels={"subcategory": "subcategory_label"}, height=28 + 24 * len(keep) + 50,
              colors={"low": "#2563eb", "mid": "#e2e8f0", "high": "#ea580c"}, emit={"subcategory": "subcategory"}),
    ]
