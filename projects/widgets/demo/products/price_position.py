"""Demo price position: one of the demo's product widgets. What they share is in _products.py and ../_common.py.

    check("~/projects/widgets/demo/products/price_position.py")
"""

from __future__ import annotations

from playground_helpers.widgets import Chart, Empty, Text, widget

from .._common import CATEGORY, TYPES, TYPE_COLOURS
from ._products import PLURAL, catalogue, params, pct, per_location, selection_label


@widget(title="Demo price position", category=CATEGORY, kind="summary", tags=["demo", "products"], tenant=True,
        emits=["location_id"], columns=1, params=params("location_type", "region", "category", "subcategory", "months"))
def demo_price_position(location_type=None, region=None, category=None, subcategory=None, months=12):
    """Price against takings: each location's prices against the market (100) and its revenue per m² a month,
    a bubble per location sized by revenue and coloured by type. Click one to pick it."""
    cat = catalogue()
    df = per_location(location_type, region, category, subcategory, months)
    df = df[(df.revenue > 0) & df.price_index.notna() & (df.size_sqm > 0)].copy()
    if df.empty:
        return Empty("No sales for this selection in your locations.")
    df["per_sqm"] = df.revenue / df.size_sqm
    names = {t: PLURAL[t].capitalize() for t in TYPES}
    for t in TYPES:
        df[names[t]] = df.per_sqm.where(df.location_type == t)
    shown = [names[t] for t in TYPES if (df.location_type == t).any()]
    # Within each type, what 10 points dearer goes with: the slope of revenue per m² on price (a least-squares fit).
    slopes = []
    for t, d in df.groupby("location_type"):
        if len(d) >= 8 and d.price_index.std() > 0:
            b = ((d.price_index - d.price_index.mean()) * (d.per_sqm - d.per_sqm.mean())).sum() / \
                ((d.price_index - d.price_index.mean()) ** 2).sum()
            slopes.append((t, 10 * b / d.per_sqm.mean()))
    note = ""
    counts = df.location_type.value_counts()
    slopes = sorted(slopes, key=lambda x: -counts.get(x[0], 0))
    if slopes and abs(slopes[0][1]) < 0.6:          # the type with the most locations, if the fit says anything
        t, s = slopes[0]
        what = "" if not (category or subcategory) else f" for {selection_label(cat, category, subcategory)}"
        note = f"{PLURAL[t].capitalize()} 10 points above the market take **{pct(s)}** per m²{what}"
    chart = Chart(df.rename(columns={"price_index": "Price index"}), kind="scatter", x="Price index", y=shown,
                  size="revenue", label="name", format="currency:ZAR", height=330,
                  colors={names[t]: c for t, c in TYPE_COLOURS.items()}, emit={"location_id": "location_id"},
                  option={"yAxis": {"name": "Revenue per m², a month", "nameTextStyle": {"align": "left"}},
                          "series": [{"markLine": {"silent": True, "symbol": "none", "data": [{"xAxis": 100}],
                                                   "label": {"formatter": "market price", "position": "insideStartTop",
                                                             "color": "#94a3b8"},
                                                   "lineStyle": {"type": "dashed", "color": "#94a3b8"}}}]})
    return [Text(note, kind="finding"), chart] if note else chart
