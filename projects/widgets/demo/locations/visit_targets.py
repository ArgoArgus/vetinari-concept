"""Demo visits against your targets: a demo location widget on the tenant's own file (Harbor Foods' targets.csv,
which the demo uploads to its folder of the tenants bucket). What the location widgets share is in _locations.py.

    check("~/projects/widgets/demo/locations/visit_targets.py")      # as a tenant: run(..., tenant="demo:harbor-foods")
"""

from playground_helpers.widgets import Chart, Empty, Kpi, Table, query, scope, tenant_file, widget

from .._common import CATEGORY, region_param, type_param
from ._locations import narrowed, weekly_visits


@widget(title="Demo visits against your targets", category=CATEGORY, kind="summary", tags=["demo", "tenant-files"],
        tenant=True, tenant_files=["targets.csv"], emits=["location_id"], columns=1,
        params={"location_type": type_param(), "region": region_param()})
def demo_visit_targets(location_type=None, region=None):
    """Your own weekly visit targets (targets.csv, a target per shop or kiosk) against the visits we measure
    there: how many locations are on target, and the ones furthest behind. Click a location to pick it."""
    if scope() is None:
        return Empty("This reads a customer's own targets: open it as a tenant that has targets.csv.")
    targets = query("duckdb", f"""
        select location_id::varchar as location_id, store_code, weekly_visit_target::int as target
        from read_csv('{tenant_file("targets.csv")}', header = true, all_varchar = true)""")
    w, p = narrowed("l", location_type, region)
    locs = query("demo", f"""select l.location_id::text as location_id, l.name, l.location_type, l.region
                             from locations l where l.location_id::text = any(%(ids)s){w}""",
                 ids=list(targets.location_id), **p)
    df = locs.merge(targets, on="location_id").merge(weekly_visits(list(locs.location_id)), on="location_id",
                                                     how="left")
    if df.empty:
        return Empty("None of the locations with a target is in this selection.")
    df = df.fillna({"visits_per_week": 0})
    df["of_target"] = df.visits_per_week / df.target.where(df.target > 0)
    on = int((df.of_target >= 1).sum())
    total = {"on": f"{on} of {len(df)}", "of_target": df.visits_per_week.sum() / max(df.target.sum(), 1)}
    behind = df.sort_values("of_target").head(12)
    return [
        Kpi(total, value=["on", "of_target"], label=["On target", "Visits against target"],
            caption=["locations, last four weeks", "all your locations"], format=[None, "percent:0"]),
        Chart(behind.assign(pct=(behind.of_target * 100).round()), kind="bar", x="name", y="pct",
              title="Furthest behind (% of weekly target)", height=240),
        Table(behind, title="Furthest behind", emit={"location_id": "location_id"},
              columns={"name": "Location", "store_code": "Your code", "target": "Target a week",
                       "visits_per_week": "Visits a week", "of_target": "Of target"},
              format={"visits_per_week": "int", "of_target": "percent:0"}),
    ]
