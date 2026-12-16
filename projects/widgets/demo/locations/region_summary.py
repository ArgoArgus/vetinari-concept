"""Demo summary: one of the demo's location widgets. What they share is in _locations.py and ../_common.py.

    check("~/projects/widgets/demo/locations/region_summary.py")
"""

from playground_helpers.widgets import Chart, Empty, Kpi, query, widget

from .._common import CATEGORY, region_param, type_param
from ._locations import narrowed


@widget(title="Demo summary", category=CATEGORY, kind="summary", tags=["demo"], tenant=True, columns=1,
        params={"location_type": type_param(), "region": region_param()})
def demo_region_summary(location_type=None, region=None):
    """Figures for the demo locations in scope (and the Type and Region chosen): how many, visits this week
    against last week, the average sophistication, and visits by type over the last 30 days."""
    w, p = narrowed("l", location_type, region)
    locs = query("demo", f"select l.location_id::text as location_id, l.location_type from locations l where true{w}",
                 **p)
    if locs.empty:
        return Empty("No demo locations in scope.")
    ids = list(locs.location_id)
    m = query("curated", """
        with last as (select max(period_start) as d from demo.location_measurement where period = 'day')
        select
          sum(value) filter (where metric = 'visits' and period = 'day' and period_start > (select d from last) - 7)
            as this_week,
          sum(value) filter (where metric = 'visits' and period = 'day'
                             and period_start between (select d from last) - 13 and (select d from last) - 7)
            as last_week,
          avg(value) filter (where metric = 'sophistication_index' and period = 'month'
                             and period_start = (select max(period_start) from demo.location_measurement
                                                 where period = 'month')) as sophistication
        from demo.location_measurement where location_id::text = any(%(ids)s)""", ids=ids)
    r = m.iloc[0]
    change = (r.this_week - r.last_week) / r.last_week if r.last_week else None
    by_type = query("curated", """
        select location_id::text as location_id, sum(value) as visits from demo.location_measurement
        where metric = 'visits' and period = 'day' and location_id::text = any(%(ids)s)
          and period_start > (select max(period_start) from demo.location_measurement where period = 'day') - 30
        group by 1""", ids=ids).merge(locs, on="location_id").groupby("location_type", as_index=False).visits.sum()
    return [
        Kpi({"locations": len(locs), "visits": r.this_week, "change": change, "sophistication": r.sophistication},
            value=["locations", "visits", "change", "sophistication"],
            label=["Locations", "Visits (7 days)", "Week on week", "Sophistication"],
            caption=[None, None, None, "average, of 10"], format=["int", "int", "percent:1", "decimal:1"],
            span="full"),
        Chart(by_type, kind="bar", x="location_type", y="visits", title="Visits by type, last 30 days", span="full"),
    ]
