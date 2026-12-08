"""Radar: every outlet in a country as a dot (the curated parquets <cc>_poi_master, from the pipeline assets of
those names): Tanzania, Kenya or South Africa.

The dots come as vector tiles that the widget server cuts from the parquet, so none is dropped or clustered at any
zoom. All are bright magenta, to stand out on the basemap; a click says what the outlet is. Optionally the
warehouse's verified locations in the country are drawn over them in light blue (the warehouse_locations parquet).

A third option draws Martin's movement heatmap under the dots, zoomed in: phones standing still, for one part of
the day.

Internal: the datasets have no tenant scope, so tenant embeds refuse them.
"""

import datetime as dt

from playground_helpers.widgets import Empty, Kpi, Map, Param, Text, Tiles, available, query, widget

DOT = "#FF00FF"     # bright magenta
WAREHOUSE_DOT = "#5CCBFF"     # light blue: stands out on the dark map, and from magenta for colour-blind viewers too
# Outlined in the widgets' default blue to be readable on the light map, but only zoomed in, where dots are apart:
# in a dense area outlines would cover the light blue.
WAREHOUSE_OUTLINE = {"circle-stroke-color": "#007BC2",
                     "circle-stroke-width": ["interpolate", ["linear"], ["zoom"], 11, 0, 14, 1]}
DAY_PARTS = ["Early Morning", "Morning", "Midday", "Afternoon", "Early Evening", "Late Night"]
# The h3-heat layer of Martin's movement-h3-<part>-heatmap styles (the same in all of them, light and dark).
HEAT_FROM = 10     # zoom
HEAT = {
    "heatmap-color": ["interpolate", ["linear"], ["heatmap-density"], 0, "rgba(37, 52, 148, 0)",
                      0.12, "rgba(37, 52, 148, 0.3)", 0.25, "rgba(44, 123, 182, 0.75)", 0.4, "#00ccbc",
                      0.55, "#90eb9d", 0.7, "#ffff8c", 0.85, "#f29e2e", 1, "#d7191c"],
    "heatmap-intensity": ["interpolate", ["linear"], ["zoom"], 10, 0.02, 11, 0.05, 12, 0.15, 14, 0.6, 16, 1.2],
    "heatmap-opacity": 0.55,
    "heatmap-radius": ["interpolate", ["linear"], ["zoom"], 10, 14, 12, 18, 14, 28, 16, 44],
    "heatmap-weight": ["interpolate", ["linear"], ["coalesce", ["get", "avg_daily_unique_devices"], 0],
                       0, 0, 1, 0.05, 2, 0.2, 3, 0.35, 5, 0.55, 10, 0.8, 25, 1],
}
WAREHOUSE = "s3://curated/warehouse_locations/warehouse_locations.parquet"

# ISO code -> name, dataset (registered in datasets.py; also the parquet's folder and file name).
COUNTRIES = {
    "TZ": ("Tanzania", "tz_poi_master"),
    "KE": ("Kenya", "ke_poi_master"),
    "ZA": ("South Africa", "za_poi_master"),
}


def _parquet(country: str) -> str:
    dataset = COUNTRIES[country][1]
    return f"s3://curated/{dataset}/{dataset}.parquet"


def _written(parquet: str) -> bool:
    """Has the pipeline asset written its parquet yet?"""
    folder = parquet.rsplit("/", 1)[0]
    return bool(query("duckdb", f"select count(*) as n from glob('{folder}/*.parquet')").iloc[0]["n"])


def _ready(country: str) -> bool:
    return _written(_parquet(country))


def _movement(country: str, day_part: str):
    """(overlays, note): Martin's movement heatmap for the part of the day; no overlay for a country without any."""
    place = COUNTRIES[country][0]
    if not (available("martin") and available("warehouse")):
        return [], "Movement isn't available: the tile server or the warehouse isn't connected."
    table = f"h3_r10_{DAY_PARTS[DAY_PARTS.index(day_part)].lower().replace(' ', '_')}_mv"
    days = query("warehouse", f"""select min(first_event_date)::text as first, max(last_event_date)::text as last
                                  from movement.{table} where country = %(c)s""", c=country).iloc[0]
    if not days["last"]:
        return [], f"There is no movement data for {place}."
    first, last = dt.date.fromisoformat(days["first"]), dt.date.fromisoformat(days["last"])
    return ([Tiles("martin", table, kind="heatmap", minzoom=HEAT_FROM, paint=HEAT)],
            f"Heatmap: phones standing still, {day_part.lower()}, daily average {first:%b %Y} to {last:%b %Y}. "
            "Zoom in to a city to see it.")


def countries(q: str, limit: int):
    """The countries that have data, by name or ISO code."""
    found = [(c, f"{name} · {c}") for c, (name, _) in COUNTRIES.items()
             if q.lower() in f"{name} {c}".lower() and _ready(c)]
    return found[:limit]


def outlet_types(q: str, limit: int):
    """Outlet types, most outlets first, with the countries that have them (a lookup can't see the country picked)."""
    ready = [c for c in COUNTRIES if _ready(c)]
    if not ready:
        return []
    every = " union all ".join(
        f"select outlet_type, '{c}' as country, count(*) as n from '{_parquet(c)}' group by outlet_type" for c in ready)
    return query("duckdb", f"""
        select outlet_type, outlet_type || ' · ' || string_agg(country || ' ' || n, ', ' order by n desc)
        from ({every}) where outlet_type ilike %(q)s group by outlet_type order by sum(n) desc limit %(n)s""",
                 q=f"%{q}%", n=limit)


@widget(title="Radar", category="Outlets", kind="picker", tags=["curated", "map", "tanzania", "kenya", "south-africa"],
        emits=["poi_id", "location_id"], cache=900, columns=1, params={
            "country": Param(str, default="TZ", lookup=countries, label="Country", help="ISO country code"),
            "outlet_type": Param(str, required=False, lookup=outlet_types, label="Outlet type",
                                 help="Empty: every outlet"),
            "warehouse": Param(bool, default=False, label="Warehouse locations",
                               help="Also show our verified warehouse locations, in light blue (of every type)"),
            "movement": Param(bool, default=False, label="Movement",
                              help="Also show a heatmap of where phones stand still (zoom in to a city)"),
            "day_part": Param(str, default="Midday", choices=DAY_PARTS, label="Part of the day", help="For movement"),
        })
def radar(country: str = "TZ", outlet_type: str | None = None, warehouse: bool = False, movement: bool = False,
          day_part: str = "Midday"):
    """Every outlet in a country as a dot, at every zoom. Click a dot for its type; pick a type to show only those.
    Optionally with our warehouse locations, in light blue, and a heatmap of movement."""
    country = country.upper()
    if country not in COUNTRIES:
        return Empty(f"No outlets for {country}: Radar has {', '.join(COUNTRIES)}.")
    place, dataset = COUNTRIES[country]
    if not _ready(country):
        return Empty(f"No data for {place} yet: the {dataset} pipeline asset hasn't been materialised in Dagster.")
    totals = query("duckdb", f"""
        select count(*) as outlets, min(lon) as w, min(lat) as s, max(lon) as e, max(lat) as n
        from '{_parquet(country)}' where %(t)s::varchar is null or outlet_type = %(t)s""", t=outlet_type)
    r = totals.iloc[0]
    if not r["outlets"]:
        return Empty(f"No outlets of type {outlet_type} in {place}.")
    pad = 0.05     # degrees, so a type with a single outlet still has an area to frame
    overlays = [Tiles("curated", dataset, filters={"outlet_type": outlet_type}, color=DOT, label="outlet_type",
                      popup=["channel", "location_confidence"], emit={"poi_id": "poi_id"})]
    figures = [("outlets", f"Outlets in {place}", outlet_type or "Every type")]
    note = []
    if movement:
        heat, about = _movement(country, day_part)
        overlays = heat + overlays     # under the dots
        note.append(Text(about))
    if warehouse and _written(WAREHOUSE):
        totals["warehouse"] = query("duckdb", f"""
            select count(*) as n from '{WAREHOUSE}'
            where country = %(c)s and verification_status = 'Verified'""", c=country).iloc[0]["n"]
        figures = [("outlets", f"Outlets in {place}", f"Magenta dots · {outlet_type or 'every type'}"),
                   ("warehouse", "Warehouse locations", "Light blue dots · verified")]
        overlays.append(Tiles("curated", "warehouse_locations", color=WAREHOUSE_DOT,
                              paint=WAREHOUSE_OUTLINE,
                              filters={"country": country, "verification_status": "Verified"}, label="name",
                              popup=["location_type"], emit={"location_id": "location_id"}))
    elif warehouse:
        note.append(Text("No warehouse locations yet: the warehouse_locations pipeline asset hasn't been materialised "
                         "in Dagster."))
    values, labels, captions = (list(x) for x in zip(*figures))
    return [
        Kpi(totals, value=values, label=labels, caption=captions, format="int", span="full"),
        *note,
        Map(overlays=overlays, bounds=(r["w"] - pad, r["s"] - pad, r["e"] + pad, r["n"] + pad), height=520,
            span="full"),
    ]
