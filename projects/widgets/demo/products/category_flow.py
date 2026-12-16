"""Demo category flow: one of the demo's product widgets. What they share is in _products.py and ../_common.py.

    check("~/projects/widgets/demo/products/category_flow.py")
"""

from __future__ import annotations

import pandas as pd

from playground_helpers.widgets import Chart, Empty, widget

from .._common import CATEGORY, MONEY, REGIONS, REGION_COLOURS, TYPES, TYPE_COLOURS
from ._products import PLURAL, catalogue, monthly, params, periods


@widget(title="Demo category flow", category=CATEGORY, kind="summary", tags=["demo", "products"], tenant=True,
        emits=["region", "location_type", "category", "subcategory"], columns=1,
        params=params("location_type", "region", "category", "months"))
def demo_category_flow(location_type=None, region=None, category=None, months=12):
    """How revenue flows from regions through location types to categories (or, with a Category chosen, to its
    lines). Click a region, a type or a category to select it."""
    cat = catalogue()
    # Only the levels drawn (categories, or a chosen category's lines): every region, type and line by month is
    # more rows than a widget may read once a viewer sees all the regions (staff).
    last = "subcategory" if category else "category"
    m = monthly(location_type, region, category, None, by=("region", "location_type", last))
    if m.empty:
        return Empty("No sales for this selection in your locations.")
    now, _, _ = periods(m, months)
    a = m[now]
    links = pd.concat([
        a.groupby(["region", "location_type"], as_index=False).revenue.sum().set_axis(["source", "target", "revenue"], axis=1),
        a.groupby(["location_type", last], as_index=False).revenue.sum().set_axis(["source", "target", "revenue"], axis=1),
    ])
    links = links[links.revenue > 0]
    nodes = pd.concat([
        pd.DataFrame({"node": sorted(a.region.unique()), "kind": "region"}),
        pd.DataFrame({"node": sorted(a.location_type.unique()), "kind": "location_type"}),
        pd.DataFrame({"node": sorted(a[last].unique()), "kind": last}),
    ], ignore_index=True)
    names = {**dict(zip(cat.category, cat.category_label)), **dict(zip(cat.subcategory, cat.subcategory_label)),
             **{r: r.capitalize() for r in REGIONS}, **{t: PLURAL[t].capitalize() for t in TYPES}}
    nodes["label"] = nodes.node.map(names)
    for k in ("region", "location_type", "category", "subcategory"):
        nodes[k] = nodes.node.where(nodes.kind == k)
    if category:
        nodes["category"] = nodes.category.where(nodes.kind != "subcategory", category)
    colours = {**REGION_COLOURS, **TYPE_COLOURS, **dict(zip(cat.category, cat.colour))}
    return Chart(links, kind="sankey", source="source", target="target", value="revenue", format=MONEY, height=380,
                 nodes=nodes[["node", "label", "region", "location_type", "category", "subcategory"]], node="node",
                 labels={"node": "label"}, colors=colours,
                 emit={"region": "region", "location_type": "location_type", "category": "category",
                       "subcategory": "subcategory"})
