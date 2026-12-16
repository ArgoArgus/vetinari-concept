"""Demo category trend: one of the demo's product widgets. What they share is in _products.py and ../_common.py.

    check("~/projects/widgets/demo/products/category_trend.py")
"""

from __future__ import annotations

import pandas as pd

from playground_helpers.widgets import Chart, Empty, Text, widget

from .._common import CATEGORY, MONEY
from ._products import MONTH_NAMES, catalogue, change, monthly, params, pct, selection_label


@widget(title="Demo category trend", category=CATEGORY, kind="summary", tags=["demo", "products"], tenant=True,
        emits=["category", "subcategory"], columns=1,
        params=params("location_type", "region", "category", "subcategory"))
def demo_category_trend(location_type=None, region=None, category=None, subcategory=None):
    """Two years of monthly revenue, stacked by category (or by line, with a Category chosen); with a
    Subcategory, this year against last, month by month. Click a band to select it."""
    cat = catalogue()
    m = monthly(location_type, region, category, subcategory)
    if m.empty:
        return Empty("No sales for this selection in your locations.")
    if subcategory:
        s = m.groupby("month", as_index=False).revenue.sum()
        last = s.month.max()
        s["year"] = (s.month > last - pd.DateOffset(months=12)).map({True: "Last 12 months", False: "The 12 before"})
        s["at"] = s.month.dt.month.map(lambda k: MONTH_NAMES[k - 1])
        order = [MONTH_NAMES[(last.month + k) % 12] for k in range(12)]
        s["at"] = pd.Categorical(s["at"], categories=order, ordered=True)
        s = s.sort_values("at")
        s["at"] = s["at"].astype(str)
        label = selection_label(cat, category, subcategory)
        yoy = change(s[s.year == "Last 12 months"].revenue.sum(), s[s.year == "The 12 before"].revenue.sum())
        return [Text(f"**{label}** is {pct(yoy)} on last year", kind="finding"),
                Chart(s, kind="line", x="at", y="revenue", series="year", format=MONEY, height=290,
                      colors={"Last 12 months": "#0284c7", "The 12 before": "#94a3b8"},
                      option={"series": [{"lineStyle": {"width": 3}}, {"lineStyle": {"type": "dashed"}}]})]
    level = "subcategory" if category else "category"
    shown = f"{level}_label"
    labels = cat.drop_duplicates(level)[[level, shown]]
    s = m.groupby(["month", level], as_index=False).revenue.sum().merge(labels, on=level)
    s["month"] = s.month.dt.strftime("%Y-%m")
    colours = dict(zip(cat.category_label, cat.colour)) if level == "category" else None
    by = m.assign(at=m.month).groupby(["at", level]).revenue.sum().unstack(fill_value=0)
    last = by.index.max()
    now_, before_ = by[by.index > last - pd.DateOffset(months=12)].sum(), \
        by[(by.index <= last - pd.DateOffset(months=12)) & (by.index > last - pd.DateOffset(months=24))].sum()
    grew = ((now_ - before_) / before_.where(before_ > 0)).dropna()
    yoy = change(now_.sum(), before_.sum())
    names = dict(zip(labels[level], labels[shown]))
    finding = (f"Up **{pct(yoy, signed=False)}** on last year; **{names.get(grew.idxmax(), grew.idxmax())}** grew most"
               if yoy is not None and yoy >= 0 and len(grew) else
               f"**{pct(yoy)}** on last year" if yoy is not None else "")
    chart = Chart(s, kind="area", x="month", y="revenue", series=level, stack=True, format=MONEY, height=320,
                  labels={level: shown}, colors=colours, emit={level: level})
    return [Text(finding, kind="finding"), chart] if finding else chart
