"""Pick an area on a map: click an administrative boundary (Martin's
boundaries_africa_tile) or draw one freehand, over the outlet density
heatmap. Clicking a boundary selects it and drills into its sub-areas
(province, district, ward), with a breadcrumb back up.

A reusable picker: it shows no data of its own. Its selection is emitted as
parameters, `boundary_id` for a boundary and `area` ("lon lat,lon lat,...")
for a drawn shape, so any widget that takes them can follow it:

    <pg-widget id="picker" name="area-select"></pg-widget>
    <pg-widget name="product-breakdown" follow="#picker"></pg-widget>

For a tenant, the tiles come through the tile gateway (its country forced,
and its provinces on the heatmap); a tenant limited to one province starts
inside it. A boundary it clicks outside its scope is refused by whatever
follows (product-breakdown answers "not found").
"""

import pandas as pd

from playground_helpers.widgets import Map, Param, Tiles, available, query, scope, widget


def provinces(q: str, limit: int):
    """Provinces to start at, biggest first (a tenant's: only in its countries and provinces)."""
    s = scope()
    countries = list(s.countries) if s is not None and "*" not in s.countries else None
    return query("warehouse", """
        select admin_1, admin_1 || ' · ' || mode() within group (order by split_part(iso3166_2, '-', 1)) || ' · ' || count(*) || ' outlets'
        from warehouse.location_geometry
        where admin_1 is not null and admin_1 ilike %(q)s
          and (%(c)s::text[] is null or split_part(iso3166_2, '-', 1) = any(%(c)s))
          and (%(a)s::text[] is null or admin_1 = any(%(a)s))
        group by admin_1 order by count(*) desc limit %(n)s""",
                 q=f"%{q}%", c=countries, a=list(s.admin_1) if s is not None and s.admin_1 else None, n=limit)


def _boundary(countries: list[str], province: str | None):
    """The province's boundary id (to start inside it) and the bounds to frame: of the province, or the countries."""
    if not available("warehouse"):
        return None, None
    b = query("warehouse", """
        select (array_agg(id::text))[1] as id, st_xmin(st_extent(geom)) as w, st_ymin(st_extent(geom)) as s,
               st_xmax(st_extent(geom)) as e, st_ymax(st_extent(geom)) as n
        from warehouse.boundaries_africa
        where admin_level = %(level)s and (%(p)s::text is null or name = %(p)s)
          and (%(c)s::text[] is null or country = any(%(c)s))""",
              level=1 if province else 0, p=province, c=countries or None)
    r = b.iloc[0]
    if pd.isna(r["w"]):
        return None, None
    return (r["id"] if province else None), (float(r["w"]), float(r["s"]), float(r["e"]), float(r["n"]))


def _busiest_country() -> list[str]:
    """Internal maps (no tenant) open on the country with the most outlets."""
    if not available("warehouse"):
        return []
    b = query("warehouse", """select admin_0 from warehouse.location_geometry where admin_0 is not null
                              group by 1 order by count(*) desc limit 1""")
    return [b.iloc[0, 0]] if len(b) else []


@widget(title="Select an area", category="Areas & markets", kind="picker", tags=["martin", "map", "boundaries"],
        emits=["boundary_id", "area"], cache=3600, columns=1, requires=["martin"], tenant=True, params={
    "province": Param(str, required=False, lookup=provinces, label="Start at", scope="admin_1",
                      help="A province to start inside; empty: the whole country (a tenant's whole area)"),
    "outlets": Param(bool, default=True, label="Outlet heatmap"),
})
def area_select(province: str | None = None, outlets: bool = True):
    """Click a boundary or draw an area; other widgets on the page can follow the selection (boundary_id or area)."""
    s = scope()
    names = ([s.country_names.get(c, c) for c in s.countries] if s is not None and "*" not in s.countries
             else _busiest_country())
    # Start inside the province when there is one to start at (a tenant limited to one gets it filled in).
    parent, bounds = _boundary(names, province)
    start = {"parent_id": parent} if parent else {}
    country = names[0] if len(names) == 1 else None
    layers = []
    if outlets:
        layers.append(Tiles("martin", "locations_heatmap_tile", kind="heatmap", weight="count",
                            filters={"verification_status": "Verified"}, opacity=0.7))
    layers += [
        # Clicking a boundary selects it and drills into its sub-areas (Martin's parent_id),
        # from provinces down to wards; the breadcrumb on the map goes back up.
        Tiles("martin", "boundaries_africa_tile", kind="fill", filters={"country": country, **start}, opacity=0.06,
              label="name", emit={"boundary_id": "id"}, drill="parent_id"),
        Tiles("martin", "boundaries_africa_tile", kind="line", filters={"country": country, **start}, opacity=0.6,
              color="#5b6b7d", drill="parent_id"),
    ]
    return Map(overlays=layers, draw="area", bounds=bounds, center=(25.0, -29.0), zoom=4.8, height=460, span="full",
               title="Click a boundary, or draw an area")
