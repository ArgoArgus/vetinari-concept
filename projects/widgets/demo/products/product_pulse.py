"""Demo category pulse: one of the demo's product widgets. What they share is in _products.py and ../_common.py.

    check("~/projects/widgets/demo/products/product_pulse.py")
"""

from __future__ import annotations

from playground_helpers.widgets import Empty, Kpi, widget

from .._common import CATEGORY, MONEY
from ._products import change, monthly, params, periods, span_label


@widget(title="Demo category pulse", category=CATEGORY, kind="summary", tags=["demo", "products"], tenant=True,
        columns=1, params=params("location_type", "region", "category", "subcategory", "months"))
def demo_product_pulse(location_type=None, region=None, category=None, subcategory=None, months=12):
    """The headline figures for what is chosen: revenue, revenue per location, units, locations selling,
    availability and what stock-outs cost, each against the same months a year before, with two years' trend."""
    m = monthly(location_type, region, category, subcategory, by=())
    if m.empty:
        return Empty("No sales for this selection in your locations.")
    now, before, _ = periods(m, months)
    a, b = m[now], m[before]
    per_loc = m.revenue / m.locations
    avail = 1 - m.oos_days / (m.lines * 30)
    figures = {
        "revenue": a.revenue.sum(), "d_revenue": change(a.revenue.sum(), b.revenue.sum()),
        "per_loc": (a.revenue / a.locations).mean(),
        "d_per_loc": change((a.revenue / a.locations).mean(), (b.revenue / b.locations).mean()),
        "units": a.units.sum(), "d_units": change(a.units.sum(), b.units.sum()),
        "selling": int(a.locations.iloc[-1]), "d_selling": change(a.locations.iloc[-1], b.locations.iloc[-1] if len(b) else 0),
        "avail": 1 - a.oos_days.sum() / (a.lines.sum() * 30),
        "d_avail": (1 - a.oos_days.sum() / (a.lines.sum() * 30)) - (1 - b.oos_days.sum() / (b.lines.sum() * 30))
        if len(b) else None,
        "lost": a.lost.sum(), "d_lost": change(a.lost.sum(), b.lost.sum()),
        "s_revenue": list(m.revenue), "s_per_loc": list(per_loc), "s_units": list(m.units),
        "s_selling": list(m.locations), "s_avail": list(avail), "s_lost": list(m.lost),
    }
    keys = ["revenue", "per_loc", "units", "selling", "avail", "lost"]
    vs = "on a year ago"                   # short: six tiles share a row (the label says which months)
    return Kpi(figures, value=keys, delta=[f"d_{k}" for k in keys], spark=[f"s_{k}" for k in keys],
               label=[f"Revenue, {span_label(months)}", "Per location, a month", "Units sold",
                      "Locations selling", "On the shelf", "Lost to stock-outs"],
               caption=[vs, vs, vs, vs, "of days, on a year ago", vs],
               format=[MONEY, MONEY, "compact", "int", "percent:1", MONEY],
               delta_format=["percent:1"] * 5 + ["percent:1"], good=["up"] * 5 + ["down"], span="full")
