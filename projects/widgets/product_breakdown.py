"""What the outlets in an area sell: how many outlets carry each product
category, sub-category or product (warehouse.location_products), inside a
boundary (boundaries_africa) or a drawn area.

Reusable on its own (search a boundary by name) and composable: it takes
`boundary_id` or `area` from a picker such as area-select (follow="#picker"),
and its chart emits `category`, so a second breakdown with level="product"
can follow it to drill into a category.

Live queries are capped to keep them quick: drawn areas up to 5,000 km², and
boundaries from district level down (a metro district takes 2-4 s). Countries
and provinces read the pre-computed curated.boundary_product_outlets instead
(the boundary_products pipeline asset) when it is there.

For a tenant (tenant=True): the boundary must be in its scope, and only the
outlets it may see are counted (its countries, provinces and location types),
also in a drawn area. The pre-computed table counts every outlet, so tenants
never get it: a province is counted live for them, a country not at all.
"""

import re

from playground_helpers.widgets import Chart, Empty, Kpi, Param, Text, UUID, WidgetError, available, query, scope, widget

LEVELS = {"category": "product_category", "sub_category": "product_sub_category", "product": "product"}
MAX_KM2 = 5000
LIVE_FROM_LEVEL = 2          # districts (2), suburbs (3), wards (4) run live
LEVEL_NAMES = {0: "country", 1: "province", 2: "district", 3: "suburb", 4: "ward"}
POINT = r"-?\d{1,3}(\.\d+)? -?\d{1,2}(\.\d+)?"
AREA = rf"^{POINT}(,{POINT}){{2,199}}$"


def boundaries(q: str, limit: int):
    s = scope()
    countries = ([s.country_names.get(c, c) for c in s.countries] if s is not None and "*" not in s.countries
                 else None)
    return query("warehouse", """
        select id::text, name || ' (' || case admin_level when 0 then 'country' when 1 then 'province'
               when 2 then 'district' when 3 then 'suburb' else 'ward' end || ')'
        from warehouse.boundaries_africa
        where (%(c)s::text[] is null or country = any(%(c)s)) and name ilike %(q)s
        order by admin_level, name limit %(n)s""", c=countries, q=f"%{q}%", n=limit)


def _tenant_filter():
    """(join, conditions, values) on locations l that keep the count to what the tenant may see; none internally."""
    s = scope()
    if s is None:
        return "", "", {}
    sql, values = [], {}
    if "*" not in s.countries:
        sql.append("split_part(tg.iso3166_2, '-', 1) = any(%(t_countries)s)")
        values["t_countries"] = list(s.countries)
    if s.admin_1:
        sql.append("tg.admin_1 = any(%(t_admin_1)s)")
        values["t_admin_1"] = list(s.admin_1)
    if "*" not in s.location_types:
        sql.append("l.location_segmentation_id::text = any(%(t_types)s)")
        values["t_types"] = list(s.location_types)
    join = "join warehouse.location_geometry tg on tg.location_id = l.id" if any("tg." in x for x in sql) else ""
    return join, "".join(f" and {x}" for x in sql), values


def categories(q: str, limit: int):
    return query("warehouse", """select distinct product_category, product_category from warehouse.location_products
        where product_category ilike %(q)s order by 1 limit %(n)s""", q=f"%{q}%", n=limit)


def _polygon(area: str) -> str:
    pts = [tuple(map(float, p.split())) for p in area.split(",")]
    if any(not (-180 <= x <= 180 and -90 <= y <= 90) for x, y in pts):
        raise WidgetError("area: coordinates out of range")
    if pts[0] != pts[-1]:
        pts.append(pts[0])
    return "POLYGON((" + ",".join(f"{x:.6f} {y:.6f}" for x, y in pts) + "))"


@widget(title="Products sold in an area", category="Areas & markets", kind="summary", tags=["warehouse", "products", "live"],
        emits=["category"], cache=3600, timeout=45, columns=1, requires=["warehouse"], tenant=True, params={
    "boundary_id": Param(UUID, required=False, label="Boundary", lookup=boundaries, scope="boundary",
                         example="019e91a4-3e32-7015-a548-06131d47a02e", help="A boundary (district or smaller)"),
    "area": Param(str, required=False, max_length=4000, pattern=AREA, label="Drawn area",
                  help='"lon lat,lon lat,..." (what area-select emits)'),
    "level": Param(str, default="category", choices=list(LEVELS), label="Break down by"),
    "category": Param(str, required=False, lookup=categories, label="Within category"),
    "top": Param(int, default=12, choices=[5, 8, 12, 20, 30], label="Show the top"),
    "verified": Param(bool, default=True, label="Verified outlets only"),
})
def product_breakdown(boundary_id: str | None = None, area: str | None = None, level: str = "category",
                      category: str | None = None, top: int = 12, verified: bool = True):
    """How many outlets in a boundary or drawn area sell each product category, sub-category or product."""
    if not boundary_id and not area:
        return Empty("Pick a boundary or draw an area (for example with the **Select an area** widget).")
    if area:
        wkt = _polygon(area)
        km2 = float(query("warehouse", "select st_area(st_makevalid(st_geomfromtext(%(w)s, 4326))::geography) / 1e6 as km2",
                          w=wkt).iloc[0]["km2"])
        if km2 > MAX_KM2:
            return Text(f"That area is **{km2:,.0f} km²**; live breakdowns are limited to {MAX_KM2:,} km² to stay "
                        "quick. Draw a smaller area, or click a boundary (provinces come from a pre-computed table).")
        where_geom, values, place = "st_makevalid(st_geomfromtext(%(w)s, 4326))", {"w": wkt}, f"the drawn area ({km2:,.0f} km²)"
    else:
        b = query("warehouse", "select name, admin_level from warehouse.boundaries_africa where id = %(b)s", b=boundary_id)
        if b.empty:
            return Text(f"There is no boundary `{boundary_id}`.")
        name, admin_level = b.iloc[0]["name"], int(b.iloc[0]["admin_level"])
        place = f"{name} ({LEVEL_NAMES.get(admin_level, 'area')})"
        if scope() is not None and admin_level == 0:
            return Text(f"**{place}** is too big to count live. Pick a province or smaller.")
        if admin_level < LIVE_FROM_LEVEL and scope() is None:
            return _curated(boundary_id, place, level, category, top, verified)
        where_geom, values = "(select geom from warehouse.boundaries_africa where id = %(b)s)", {"b": boundary_id}
    tenant_join, tenant_where, tenant_values = _tenant_filter()
    rows = query("warehouse", f"""
        with sel as (
            select l.id from warehouse.locations l
            left join warehouse.verification_statuses v on v.id = l.verification_status_id
            {tenant_join}
            where l.enabled and st_intersects(l.geom, {where_geom})
              and (not %(verified)s or v.name = 'Verified'){tenant_where}),
        prods as (
            select p.location_id, p.{LEVELS[level]} as label from warehouse.location_products p
            join sel on sel.id = p.location_id
            where %(category)s::text is null or p.product_category = %(category)s)
        select label, count(distinct location_id) as outlets,
               (select count(*) from sel) as total, (select count(distinct location_id) from prods) as with_products
        from prods group by label order by outlets desc, label limit %(top)s""",
                 verified=verified, category=category, top=top, **values, **tenant_values)
    return _blocks(rows, place, level, category, verified, live=True)


def _curated(boundary_id, place, level, category, top, verified):
    if not available("curated") or query("curated", "select to_regclass('curated.boundary_product_outlets') is null as missing"
                                          ).iloc[0]["missing"]:
        return Text(f"**{place}** is too big to count live. Pick a district or smaller, or materialise the "
                    "`boundary_products` asset in Dagster, which pre-computes countries and provinces.")
    rows = query("curated", """
        select label, outlets, total, with_products from boundary_product_outlets
        where boundary_id = %(b)s and level = %(level)s and verified = %(verified)s
          and coalesce(category, '') = coalesce(%(category)s, '')
        order by outlets desc, label limit %(top)s""",
                 b=boundary_id, level=level, verified=verified, category=category, top=top)
    return _blocks(rows, place, level, category, verified, live=False)


def _blocks(rows, place, level, category, verified, live):
    if rows.empty:
        return Empty(f"No {'verified ' if verified else ''}outlets with products in {place}"
                    + (f" in **{category}**" if category else "") + ".")
    total, with_products = int(rows["total"].iloc[0]), int(rows["with_products"].iloc[0])
    what = {"category": "category", "sub_category": "sub-category", "product": "product"}[level]
    head = rows.iloc[[0]].assign(share=with_products / total if total else None)
    blocks = [
        Kpi(head, value=["total", "with_products", "share"],
            label=["Outlets", "Selling " + (category or "products"), "Share"],
            caption=[place + (" · verified" if verified else ""), None, "live" if live else "pre-computed"],
            format=["int", "int", "percent"], span="full"),
        Chart(rows, kind="bar", x="label", y="outlets", horizontal=True, format="int", span="full",
              height=max(180, 26 * len(rows) + 40),
              title=f"Outlets selling each {what}" + (f" in {category}" if category else ""),
              option={"yAxis": {"inverse": True}},
              emit={"category": "label"} if level == "category" else None),
    ]
    return blocks
