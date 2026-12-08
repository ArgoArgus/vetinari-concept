"""Outlets on a map, from the Martin tile server: a density heatmap
(locations_heatmap_tile) that hands over to one dot per outlet
(locations_tile) when you zoom in. Clicking an outlet selects it
(pg-widget:select carries its location id), so a page can show its profile.

The tiles come straight from Martin to the viewer's browser (register the
server with `task ctl -- add-tiles martin --url ...`); the widget server only
says which tiles to draw. Martin filters them by the query parameters below.
Nothing about places or categories is written into the widget: provinces and
outlet categories are looked up in the warehouse (and, for a tenant, limited
to its area and location types), and the map is framed on the boundary shape
of the country or province shown.
"""

import pandas as pd

from playground_helpers.widgets import UUID, Map, Param, Tiles, available, query, scope, widget

POINTS_FROM = 14   # one dot per outlet from here (a z13 tile of a city is ~0.5 MB)


def _countries():
    """ISO codes to keep pickers to: the tenant's, or (internal) none."""
    s = scope()
    return list(s.countries) if s is not None and "*" not in s.countries else None


def provinces(q: str, limit: int):
    """Provinces with outlets, biggest first (a tenant's: only in its countries and provinces)."""
    s = scope()
    return query("warehouse", """
        select admin_1, admin_1 || ' · ' || mode() within group (order by split_part(iso3166_2, '-', 1)) || ' · ' || count(*) || ' outlets'
        from warehouse.location_geometry
        where admin_1 is not null and admin_1 ilike %(q)s
          and (%(c)s::text[] is null or split_part(iso3166_2, '-', 1) = any(%(c)s))
          and (%(a)s::text[] is null or admin_1 = any(%(a)s))
        group by admin_1 order by count(*) desc limit %(n)s""",
                 q=f"%{q}%", c=_countries(), a=list(s.admin_1) if s is not None and s.admin_1 else None, n=limit)


def categories(q: str, limit: int):
    """Outlet categories (as Martin's outlet_category): a tenant's are those of its location types."""
    s = scope()
    types = list(s.location_types) if s is not None and "*" not in s.location_types else None
    return query("warehouse", """
        select distinct location_market_segment, location_market_segment from warehouse.location_segmentation
        where location_market_segment is not null and location_market_segment ilike %(q)s
          and (%(t)s::text[] is null or id::text = any(%(t)s))
        order by 1 limit %(n)s""", q=f"%{q}%", t=types, n=limit)


def frame(countries: list[str], province: str | None):
    """(west, south, east, north) of the province, or of the countries, from their boundary shapes."""
    if not available("warehouse"):
        return None
    b = query("warehouse", """
        select st_xmin(e) as w, st_ymin(e) as s, st_xmax(e) as e, st_ymax(e) as n from (
            select st_extent(geom) as e from warehouse.boundaries_africa
            where admin_level = %(level)s and (%(p)s::text is null or name = %(p)s)
              and (%(c)s::text[] is null or country = any(%(c)s))) x""",
              level=1 if province else 0, p=province, c=countries or None)
    r = b.iloc[0]
    return None if pd.isna(r["w"]) else (float(r["w"]), float(r["s"]), float(r["e"]), float(r["n"]))


def _busiest_country() -> list[str]:
    """Internal maps (no tenant) open on the country with the most outlets."""
    if not available("warehouse"):
        return []
    b = query("warehouse", """select admin_0 from warehouse.location_geometry where admin_0 is not null
                              group by 1 order by count(*) desc limit 1""")
    return [b.iloc[0, 0]] if len(b) else []


@widget(title="Outlets map", category="Outlets", kind="picker", tags=["martin", "map"], emits=["location_id"],
        cache=3600, columns=1, requires=["martin"], tenant=True, params={
    "province": Param(str, required=False, lookup=provinces, label="Province", scope="admin_1",
                      help="Empty: the whole country (a tenant's whole area)"),
    "category": Param(str, required=False, lookup=categories, label="Outlet category", tenant_lookup=True),
    "verified": Param(bool, default=True, label="Verified only", help="Martin shows unverified outlets otherwise"),
    "location_id": Param(UUID, required=False, label="Highlight outlet", help="A location id to centre on",
                         scope="location"),
    "hexagons": Param(bool, default=False, label="Hexagons",
                      help="H3 hexagons coloured by the number of outlets, instead of a heatmap"),
})
def outlet_map(province: str | None = None, category: str | None = None, verified: bool = True,
               location_id: str | None = None, hexagons: bool = False):
    """Where outlets are, as a heatmap (or hexagons) that becomes one dot per outlet when you zoom in. Click an
    outlet to select it; with hexagons, click a hexagon for its count.

    For a tenant the tiles come through the widget server's tile gateway, which keeps them to the tenant's
    country and provinces whatever the page asks for."""
    filters = {"admin_1": province, "outlet_category": category,
               "verification_status": "Verified" if verified else "Unverified"}
    s = scope()
    names = ([s.country_names.get(c, c) for c in s.countries] if s is not None and "*" not in s.countries
             else _busiest_country() if not province else [])
    density = (
        # The H3 cells Martin counts outlets into, drawn as hexagons, until the dots take over.
        Tiles("martin", "locations_heatmap_tile", kind="hexagons", filters=filters, weight="count", maxzoom=POINTS_FROM)
        if hexagons else
        # Fades out as the dots take over, and stops loading tiles once it is gone.
        Tiles("martin", "locations_heatmap_tile", kind="heatmap", filters=filters, weight="count", maxzoom=POINTS_FROM + 1,
              paint={"heatmap-opacity": ["interpolate", ["linear"], ["zoom"], POINTS_FROM - 1.5, 0.85,
                                         POINTS_FROM + 0.5, 0.1, POINTS_FROM + 1, 0]}))
    overlays = [
        density,
        Tiles("martin", "locations_tile", kind="points", filters=filters, minzoom=POINTS_FROM,
              color="outlet_consumption_type", colors={"On Premise": "#F59E0B", "Off Premise": "#007BC2"},
              label="name", popup=["outlet_type", "outlet_category", "admin_2"], emit={"location_id": "id"}),
    ]
    here = None
    if location_id and available("warehouse"):
        here = query("warehouse", """select name, start_latitude as lat, start_longitude as lon
                                     from warehouse.locations where id = %(id)s""", id=location_id)
    place = province or ", ".join(names) or "Africa"
    title = " · ".join(x for x in [place, category, "verified" if verified else "unverified"] if x)
    if here is not None and len(here):
        return Map(here, lat="lat", lon="lon", label="name", overlays=overlays, zoom=16, height=440, span="full",
                   title=title)
    return Map(overlays=overlays, bounds=frame(names, province), center=(25.0, -29.0), zoom=4.8, height=440,
               span="full", title=title)
