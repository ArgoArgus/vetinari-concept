"""DEMO: every demo location with its owner's contact, for the team only (docs/demo-plan.md).

Not tenant-safe (no tenant=True): customers' pages can't show it. It shows what the tenant widgets
keep back: every region and type, and owner_contact, a governed column. Removed with the demo set.
"""

from playground_helpers.widgets import Empty, Param, Table, query, widget


@widget(title="Demo locations (team)", category="Demo", kind="summary", tags=["demo", "internal"], columns=1,
        emits=["location_id"],
        params={"region": Param(str, label="Region", required=False,
                                choices=["north", "south", "east", "west", "central"])})
def demo_locations_admin(region=None):
    """All demo locations with their survey details and the owner's contact (internal)."""
    df = query("demo", """
        select l.name, l.location_type, l.region, f.size_sqm, f.staff_count, f.survey_date, f.owner_contact,
               l.location_id::text as location_id
        from locations l join location_features f using (location_id)
        where %(r)s::text is null or l.region = %(r)s order by l.region, l.name""", r=region)
    if df.empty:
        return Empty("No demo locations.")
    return Table(df, columns={"name": "Name", "location_type": "Type", "region": "Region", "size_sqm": "Size (m²)",
                              "staff_count": "Staff", "survey_date": "Surveyed", "owner_contact": "Owner contact"},
                 emit={"location_id": "location_id"}, page_size=15, span="full")
