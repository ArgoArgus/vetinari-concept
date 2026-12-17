"""Demo fleet against visits: a demo location widget on the tenant's own file (Summit Logistics' fleet.csv, which
the demo uploads to its folder of the tenants bucket). What the location widgets share is in _locations.py.

    check("~/projects/widgets/demo/locations/fleet_coverage.py")      # as a tenant: run(..., tenant="demo:summit-logistics")
"""

from playground_helpers.widgets import Chart, Empty, Kpi, Table, query, scope, tenant_file, widget

from .._common import CATEGORY, region_param, type_param
from ._locations import narrowed, weekly_visits


@widget(title="Demo fleet against visits", category=CATEGORY, kind="summary", tags=["demo", "tenant-files"],
        tenant=True, tenant_files=["fleet.csv"], emits=["location_id"], columns=1,
        params={"location_type": type_param(), "region": region_param()})
def demo_fleet_coverage(location_type=None, region=None):
    """Your own fleet list (fleet.csv: vehicles and drivers per depot or station) joined with the visits we
    measure there: visits a week per vehicle, where vehicles are short and where they stand idle. Click a
    location to pick it."""
    if scope() is None:
        return Empty("This reads a customer's own fleet list: open it as a tenant that has fleet.csv.")
    fleet = query("duckdb", f"""
        select location_id::varchar as location_id, depot_code, vehicles::int as vehicles, drivers::int as drivers
        from read_csv('{tenant_file("fleet.csv")}', header = true, all_varchar = true)""")
    w, p = narrowed("l", location_type, region)
    locs = query("demo", f"""select l.location_id::text as location_id, l.name, l.location_type, l.region
                             from locations l where l.location_id::text = any(%(ids)s){w}""",
                 ids=list(fleet.location_id), **p)
    df = locs.merge(fleet, on="location_id").merge(weekly_visits(list(locs.location_id)), on="location_id", how="left")
    if df.empty:
        return Empty("None of the locations in your fleet list is in this selection.")
    df = df.fillna({"visits_per_week": 0})
    df["per_vehicle"] = (df.visits_per_week / df.vehicles.where(df.vehicles > 0)).round(1)
    total = {"vehicles": int(df.vehicles.sum()), "drivers": int(df.drivers.sum()),
             "per_vehicle": round(df.visits_per_week.sum() / max(df.vehicles.sum(), 1), 1)}
    by_region = (df.groupby("region", as_index=False).agg(Vehicles=("vehicles", "sum"),
                                                           v=("visits_per_week", "sum"))
                 .rename(columns={"v": "Visits a week"}))
    busiest = df.sort_values("per_vehicle", ascending=False).head(12)
    return [
        Kpi(total, value=["vehicles", "drivers", "per_vehicle"],
            label=["Vehicles", "Drivers", "Visits a week per vehicle"], caption=["from your fleet list", None, None]),
        Chart(by_region, kind="bar", x="region", y=["Vehicles", "Visits a week"], title="Fleet and visits by region",
              height=220),
        Table(busiest, title="Busiest per vehicle", emit={"location_id": "location_id"},
              columns={"name": "Location", "depot_code": "Your code", "visits_per_week": "Visits a week",
                       "per_vehicle": "Per vehicle"},
              format={"visits_per_week": "int"}),
    ]
