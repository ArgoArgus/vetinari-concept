"""Demo category insights: one of the demo's product widgets. What they share is in _products.py and ../_common.py.

    check("~/projects/widgets/demo/products/category_insights.py")
"""

from __future__ import annotations

import pandas as pd

from playground_helpers.widgets import Empty, List, Text, widget

from .._common import CATEGORY, MONEY
from ._products import MONTHS_LONG, PLURAL, catalogue, gaps, money, monthly, params, pct, per_location, periods


@widget(title="Demo category insights", category=CATEGORY, kind="summary", tags=["demo", "products"], tenant=True,
        emits=["subcategory"], columns=1, params=params("location_type", "region", "category", "subcategory", "months"))
def demo_category_insights(location_type=None, region=None, category=None, subcategory=None, months=12):
    """What to do, ranked by what it is worth a month, worked out afresh for what is chosen: lines most of a
    location's peers sell and it doesn't, stock-outs to fix, the season to stock up for, and lines falling on a
    year before. Click one to look at its line across the page."""
    cat = catalogue()
    lab = dict(zip(cat.subcategory, cat.subcategory_label))
    colour = dict(zip(cat.subcategory, cat.colour))
    m = monthly(location_type, region, category, subcategory, by=("location_type", "subcategory"))
    if m.empty:
        return Empty("No sales for this selection in your locations.")
    now, before, last = periods(m, months)
    acts = []

    def act(action, reason, value, sub):
        acts.append({"action": action, "reason": reason, "value": float(value), "subcategory": sub,
                     "colour": colour.get(sub, "#94a3b8")})

    # Gaps: lines most of a location's peers sell and it doesn't, at what the peers take.
    g = pd.DataFrame({"now": m[now].groupby("subcategory").revenue.sum(),
                      "before": m[before].groupby("subcategory").revenue.sum()}).dropna()
    for sub in (g.sort_values("now", ascending=False).index[:8] if not subcategory else [subcategory]):
        d = gaps(per_location(location_type, region, None, sub, months))
        opp = d[d.opportunity > 0]
        if len(opp):
            act(f"Add {lab[sub]} at {len(opp)} location{'s' if len(opp) > 1 else ''}", "most of their peers sell it",
                opp.opportunity.sum(), sub)
    # Stock-outs: what they cost a month, by line and type.
    lost = m[now].groupby(["subcategory", "location_type"]).lost.sum().sort_values(ascending=False) / months
    for (sub, t), v in lost.head(2).items():
        if v > 0:
            act(f"Keep {lab[sub]} in stock at {PLURAL[t]}", "lost to empty shelves", v, sub)
    # The season ahead: next month against its line's usual month, as extra takings.
    m["moy"] = m.month.dt.month
    month_rev = m.groupby(["subcategory", "moy"]).revenue.sum().unstack()
    years = max(1, m.month.dt.year.nunique() - 1)
    uplift = month_rev.div(month_rev.mean(axis=1), axis=0) - 1
    nxt = (last.month % 12) + 1
    if nxt in uplift.columns and len(uplift):
        hot = uplift[nxt].idxmax()
        if uplift[nxt][hot] > 0.08:
            extra = month_rev.loc[hot].mean() / years * uplift[nxt][hot]
            act(f"Stock up on {lab[hot]} for {MONTHS_LONG[nxt - 1]}", f"{pct(uplift[nxt][hot])} on its usual month",
                extra, hot)
    # Falling lines: what the fall costs a month against a year before.
    g = g[g.before > 0].assign(growth=lambda d: d.now / d.before - 1)
    for sub, r in g[g.growth < -0.05].sort_values("growth").head(2).iterrows():
        act(f"Look into {lab[sub]}", f"{pct(r.growth)} on last year", (r.before - r.now) / months, sub)
    if not acts:
        return Empty("Nothing stands out for this selection.")
    # At most three of one kind (gaps can outweigh everything else), so the list says more than one thing.
    df = pd.DataFrame(acts).assign(kind=lambda d: d.action.str.split().str[0])
    df = (df.sort_values("value", ascending=False).drop_duplicates("action").groupby("kind").head(3)
          .head(6).drop(columns="kind"))
    return [Text(f"About **{money(df.value.sum())} a month** to go after", kind="finding"),
            List(df, label="action", subtitle="reason", value="value", format=MONEY, bar=True, color="colour",
                 emit={"subcategory": "subcategory"})]
