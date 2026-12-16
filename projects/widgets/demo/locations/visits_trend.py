"""Demo visits over time: one of the demo's location widgets. What they share is in _locations.py and ../_common.py.

    check("~/projects/widgets/demo/locations/visits_trend.py")
"""

from playground_helpers.widgets import Chart, Empty, Param, query, widget

from .._common import CATEGORY
from ._locations import LOCATION, METRICS


@widget(title="Demo visits over time", category=CATEGORY, kind="detail", tags=["demo", "movement"], tenant=True,
        columns=1, params={"location_id": LOCATION,
                           "metric": Param(str, label="Measure", required=False, default="visits",
                                           choices=METRICS)})
def demo_visits_trend(location_id, metric="visits"):
    """A demo location's daily measure from movement (the pipeline's output), with its 7-day average."""
    df = query("curated", """
        select period_start as day, value,
               avg(value) over (order by period_start rows 6 preceding) as seven_day_average
        from demo.location_measurement
        where location_id = %(id)s and metric = %(m)s and period = 'day' order by period_start""",
               id=str(location_id), m=metric)
    if df.empty or df.value.isna().all():
        return Empty("No movement measurements for this location yet.")
    label = METRICS[metric]
    return Chart(df.rename(columns={"value": label, "seven_day_average": "7-day average"}), kind="line", x="day",
                 y=[label, "7-day average"], title=label, height=280, span="full")
