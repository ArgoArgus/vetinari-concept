"""Demo category mix: one of the demo's product widgets. What they share is in _products.py and ../_common.py.

    check("~/projects/widgets/demo/products/category_mix.py")
"""

from __future__ import annotations

from playground_helpers.widgets import Chart, Empty, Param, Text, widget

from .._common import CATEGORY, MONEY
from ._products import catalogue, monthly, params, periods


@widget(title="Demo category mix", category=CATEGORY, kind="picker", tags=["demo", "products"], tenant=True,
        emits=["category", "subcategory"], columns=1,
        params=params("location_type", "region", "category", "months",
                      view=Param(str, label="View", required=False, default="treemap",
                                 choices={"treemap": "Treemap", "sunburst": "Sunburst"})))
def demo_category_mix(location_type=None, region=None, category=None, months=12, view="treemap"):
    """Where the money is: revenue by category and line over the months chosen, as a treemap or a sunburst.
    Click a category or a line to select it. With a Category chosen, its lines only."""
    m = monthly(location_type, region, category, None)
    if m.empty:
        return Empty("No sales for this selection in your locations.")
    now, _, _ = periods(m, months)
    cat = catalogue()
    mix = m[now].groupby(["category", "subcategory"], as_index=False).revenue.sum().merge(cat, on=["category", "subcategory"])
    total = mix.revenue.sum()
    top = mix.groupby("category_label").revenue.sum().sort_values(ascending=False)
    line = mix.sort_values("revenue", ascending=False).iloc[0]
    note = (f"**{top.index[0]}** is {top.iloc[0] / total:.0%} of what you sell" if not category else
            f"**{line.subcategory_label}** is {line.revenue / total:.0%} of {line.category_label}")
    colours = dict(zip(cat.category, cat.colour))
    path = ["subcategory"] if category else ["category", "subcategory"]
    return [
        Text(note, kind="finding"),
        Chart(mix, kind=view, path=path, value="revenue", format=MONEY, height=330, colors=colours,
              labels={"category": "category_label", "subcategory": "subcategory_label"},
              emit={"category": "category", "subcategory": "subcategory"} if not category else {"subcategory": "subcategory"}),
    ]
