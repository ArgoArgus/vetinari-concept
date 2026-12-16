"""Demo location: one of the demo's location widgets. What they share is in _locations.py and ../_common.py.

    check("~/projects/widgets/demo/locations/location_card.py")
"""

from playground_helpers.widgets import Carousel, Empty, Kpi, Table, Text, query, widget

from .._common import CATEGORY
from ._locations import LOCATION, visits_7d


@widget(title="Demo location", category=CATEGORY, kind="detail", tags=["demo", "survey", "photos"], tenant=True,
        columns=2, params={"location_id": LOCATION})
def demo_location_card(location_id):
    """One demo location: its pictures, latest survey indices, visits and survey details. The owner's contact
    is a governed column: tenants without that grant see it empty."""
    loc = query("demo", """
        select l.name, l.location_type, l.region, l.opened_on, f.size_sqm, f.opening_hours, f.has_parking,
               f.staff_count, f.survey_date, f.owner_contact
        from locations l join location_features f using (location_id)
        where l.location_id = %(id)s""", id=str(location_id))
    if loc.empty:
        return Empty("No such demo location.")
    pics = query("demo", "select url, caption from location_images where location_id = %(id)s order by position",
                 id=str(location_id))
    latest = query("curated", """
        select metric, value from (
          select metric, value, row_number() over (partition by metric order by period_start desc) as n
          from demo.location_measurement where location_id = %(id)s
            and metric in ('sophistication_index', 'size_index')) x where n = 1""", id=str(location_id))
    idx = dict(zip(latest.metric, latest.value))
    v = visits_7d().get(str(location_id), 0)
    r = loc.iloc[0]
    figures = {"visits_last_7_days": int(v), "sophistication_index": idx.get("sophistication_index"),
               "size_index": idx.get("size_index")}
    details = loc.drop(columns=["name"]).T.reset_index()
    details.columns = ["field", "value"]
    details["field"] = details.field.str.replace("_", " ").str.capitalize()
    return [
        Text(f"**{r['name']}** · {r['location_type']} in the {r['region']} of Centurion (made-up demo data)",
             span="full"),
        Carousel(pics, src="url", caption="caption", height=260, fit="contain", span=1) if not pics.empty
        else Empty("No pictures."),
        Kpi(figures, value=list(figures), label=["Visits (7 days)", "Sophistication", "Size"],
            caption=[None, "of 10", "of 10"], format=["int", "decimal:1", "decimal:1"], span=1),
        Table(details, columns={"field": "Survey", "value": ""}, span="full", page_size=12),
    ]
