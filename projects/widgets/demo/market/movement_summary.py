"""Demo movement summary: one of the demo's market widgets. What they share is in _market.py and ../_common.py.

    check("~/projects/widgets/demo/market/movement_summary.py")
"""

from __future__ import annotations

import pandas as pd

from playground_helpers.widgets import Empty, Kpi, List, widget

from .._common import CATEGORY
from ._market import FILTERS, PERIOD, PERIODS, STATUS_COLOURS, chosen, locations, unserved, ward_movement


@widget(title="Demo movement summary", category=CATEGORY, kind="summary", tags=["demo", "movement", "products"],
        tenant=True, emits=["ward_id"], columns=1, params={"days": PERIOD, **FILTERS})
def demo_movement_summary(days=7, location_type=None, region=None, category=None, subcategory=None):
    """How busy it is over the period chosen against the period before, the busiest wards (click one for its
    market), and with a category or line chosen, the busy wards with nowhere of yours to buy it."""
    wards = ward_movement(days, region)
    if wards.empty:
        return Empty("No movement to show.")
    now, before = wards.now.sum(), wards.before.sum() if wards.before.notna().any() else None
    period = PERIODS.get(int(days), f"Last {days} days").lower()
    out = [Kpi({"pings": now, "change": (now - before) / before if before else None, "busiest": wards.ward.iat[0]},
               value=["pings", "busiest"], delta=["change", None], label=[f"Pings, {period}", "Busiest ward"],
               caption=[f"on the {days} day{'s' if days > 1 else ''} before" if before else "no period before to compare",
                        None], format=["compact", None])]
    top = wards.head(8).copy()
    def against(n, b):
        if pd.isna(b) or not b:
            return "no period before to compare"
        c = (n - b) / b
        return "level with the period before" if abs(c) < 0.005 else f"{c:+.0%} on the period before"
    top["note"] = [against(n, b) for n, b in zip(top.now, top.before)]
    out.append(List(top, title="Busiest wards", label="ward", subtitle="note", value="now", format="compact", bar=True,
                    emit={"ward_id": "ward_id"}))
    what = chosen(category, subcategory)
    if what:
        locs = locations(location_type, region, category, subcategory)
        gaps = unserved(locs[locs.sells], region, limit=200, days=days)
        by_ward = (gaps.dropna(subset=["ward_id"]).groupby(["ward_id", "ward"], as_index=False)
                   .agg(pings=("pings", "sum"), places=("pings", "size")).sort_values("pings", ascending=False).head(5))
        if len(by_ward):
            by_ward["note"] = by_ward.places.map(lambda n: f"{n} busy place{'s' if n > 1 else ''} with nowhere to buy it")
            by_ward["colour"] = STATUS_COLOURS["busy, none of yours nearby"]
            out.append(List(by_ward, title=f"Busy, but nowhere to buy {what}", label="ward", subtitle="note",
                            value="pings", format="compact", bar=True, color="colour", emit={"ward_id": "ward_id"}))
    return out
