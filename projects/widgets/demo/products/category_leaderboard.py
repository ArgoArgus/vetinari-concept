"""Demo category leaders: one of the demo's product widgets. What they share is in _products.py and ../_common.py.

    check("~/projects/widgets/demo/products/category_leaderboard.py")
"""

from __future__ import annotations

from playground_helpers.widgets import Empty, Table, widget

from .._common import CATEGORY
from ._products import params, per_location


@widget(title="Demo category leaders", category=CATEGORY, kind="summary", tags=["demo", "products"], tenant=True,
        emits=["location_id"], columns=1, params=params("location_type", "region", "category", "subcategory", "months"))
def demo_category_leaderboard(location_type=None, region=None, category=None, subcategory=None, months=12):
    """Your locations ranked by what they take for what is chosen (a month): growth on a year before, its share
    of the location's revenue, prices against the market and stock-out days. Click one to pick it."""
    df = per_location(location_type, region, category, subcategory, months)
    df = df[df.revenue > 0].sort_values("revenue", ascending=False).head(60).copy()
    if df.empty:
        return Empty("No sales for this selection in your locations.")
    df["share"] = df.revenue / df.all_revenue.where(df.all_revenue > 0)
    df["where"] = df.location_type + ", " + df.region
    columns = {"name": "Location", "where": "Type, region", "revenue": "A month", "growth": "On last year",
               "share": "Of its revenue", "price_index": "Price", "oos": "Out of stock (days)"}
    if not (category or subcategory):
        del columns["share"]                     # everything they sell: always 100%
    return Table(df, columns=columns,
                 format={"revenue": "currency:ZAR", "growth": "percent:0", "share": "percent:0", "price_index": "decimal:0",
                         "oos": "decimal:1"}, emit={"location_id": "location_id"}, page_size=8)
