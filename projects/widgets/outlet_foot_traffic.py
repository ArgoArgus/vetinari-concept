"""Foot traffic at an outlet: phone motion events in its H3 cell (resolution
10) over the latest days the motion store has.

Reads two outside sources live: the `warehouse` database (where the outlet is)
and the `motion` store (anonymised h3_motion_day_parts parquet files, about
8 files and 84 MB per country per day). A one-day window renders in about a
second, seven days in about seven; the result is cached for six hours, since
the data changes daily.
"""

import pandas as pd

from playground_helpers import store_path
from playground_helpers.widgets import Chart, Empty, Kpi, Map, Param, Text, UUID, query, scope, widget

INDEX = "_index/h3_motion_day_parts"
DAY_PARTS = ["Early Morning", "Morning", "Midday", "Afternoon", "Early Evening", "Late Night"]


def _within():
    """For a tenant's picker: only its countries (and provinces), so the names it lists are ones it may see."""
    s = scope()
    if s is None or "*" in s.countries:
        return "", {}
    return (" and split_part(g.iso3166_2, '-', 1) = any(%(cc)s)" + (" and g.admin_1 = any(%(a1)s)" if s.admin_1 else ""),
            {"cc": list(s.countries), "a1": list(s.admin_1)})


def outlets(q: str, limit: int):
    w, extra = _within()
    return query("warehouse", f"""
        select l.id::text, l.name || coalesce(' · ' || g.admin_2, '')
        from warehouse.locations l
        left join warehouse.location_geometry g on g.location_id = l.id
        where l.h3_l10 is not null and l.name ilike %(q)s{w}
        order by l.name limit %(n)s""", q=f"%{q}%", n=limit, **extra)


def _key(s3_key: str) -> str:
    """Keys in the motion index start with the bucket name ("lake/...")."""
    return store_path("motion", s3_key.split("/", 1)[1])


def latest_files(country: str, days: int) -> dict:
    """{day: [parquet files]} for the latest `days` days with data (resolution 10)."""
    months = query("duckdb", "select month, manifest_key from read_csv(%(p)s) order by month desc limit 2",
                   p=store_path("motion", f"{INDEX}/country={country}/CURRENT.csv"), stores=["motion"])
    out: dict = {}
    for key in months["manifest_key"]:
        rows = query("duckdb", "select day::date as d, s3_key from read_csv(%(p)s) where h3_resolution = 10",
                     p=_key(key), stores=["motion"])
        for d, k in rows.itertuples(index=False):
            out.setdefault(d, []).append(_key(k))
        if len(out) >= days:
            break
    return {d: out[d] for d in sorted(out, reverse=True)[:days]}


@widget(title="Foot traffic", category="Outlets", kind="detail", tags=["warehouse", "motion", "live"], cache=21600,
        timeout=60, requires=["warehouse", "motion"], columns=2, tenant=True, params={
    # Scoped: a tenant only gets motion for the cell of an outlet it may see.
    "location_id": Param(UUID, label="Outlet", lookup=outlets, example="019e725e-6607-70c7-b94e-0199184c269b",
                         help="A warehouse location id (GUID)", scope="location"),
    "days": Param(int, default=3, choices=[1, 3, 7, 14], label="Days", help="The latest days with motion data")})
def outlet_foot_traffic(location_id: str, days: int = 3):
    """Motion events and devices around an outlet by time of day, over the latest days with data."""
    loc = query("warehouse", """
        select l.name, l.h3_l10 as cell, l.start_latitude as lat, l.start_longitude as lon,
               split_part(g.iso3166_2, '-', 1) as country
        from warehouse.locations l left join warehouse.location_geometry g on g.location_id = l.id
        where l.id = %(id)s""", id=location_id)
    if loc.empty:
        return Text(f"The warehouse has no location `{location_id}`.")
    place = loc.iloc[0]
    if not place["cell"] or not place["country"]:
        return Empty(f"**{place['name']}** has no H3 cell or country in the warehouse, so there's no motion to show.")
    files = latest_files(place["country"], days)
    if not files:
        return Empty(f"The motion store has no data for {place['country']}.")
    by_file = {f: d for d, fs in files.items() for f in fs}
    rows = query("duckdb", """
        select filename, day_part, motion, sum(event_count) as events, sum(unique_devices) as devices,
               sum(total_duration_minutes) as minutes
        from read_parquet(%(files)s, filename = true)
        where h3_index = %(cell)s
        group by all""", files=list(by_file), cell=place["cell"], stores=["motion"])
    period = f"{min(files):%d %b} – {max(files):%d %b %Y}" if len(files) > 1 else f"{max(files):%d %b %Y}"
    if rows.empty:
        return [Text(f"No phone motion was seen in **{place['name']}**'s cell ({place['cell']}) on {period}."),
                Map(loc, lat="lat", lon="lon", label="name", zoom=15, height=200, span="full")]
    rows["day"] = rows["filename"].map(by_file)
    rows["motion"] = rows["motion"].str.capitalize()
    totals = pd.DataFrame([{"events": rows["events"].sum(), "devices": rows["devices"].sum(),
                            "minutes": rows["minutes"].sum(), "period": period}])
    parts = (rows.groupby(["day_part", "motion"], as_index=False)["events"].sum()
             .assign(order=lambda d: d["day_part"].map({p: i for i, p in enumerate(DAY_PARTS)}).fillna(99))
             .sort_values(["order", "motion"]))
    daily = rows.groupby(["day", "motion"], as_index=False)["events"].sum().sort_values("day")
    return [
        Kpi(totals, value=["events", "devices", "minutes"], label=["Motion events", "Devices (daily, summed)", "Minutes"],
            caption=["period", None, None], format="int", span="full"),
        Chart(parts, kind="bar", x="day_part", y="events", series="motion", stack=True, format="int",
              title="By time of day"),
        Chart(daily, kind="line", x="day", y="events", series="motion", format="int", title="By day")
        if len(files) > 1 else Map(loc, lat="lat", lon="lon", label="name", zoom=15, height=240),
    ] + ([Map(loc, lat="lat", lon="lon", label="name", zoom=15, height=220, span="full")] if len(files) > 1 else [])
