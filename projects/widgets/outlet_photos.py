"""Every photo the field survey took of an outlet, as a carousel.

The photos are in six columns of `warehouse.location_features`; the two menu
columns can hold several comma-separated URLs (and often the same ones).
Values that are a path on the surveyor's phone (/storage/..., /data/user/...)
were never uploaded and are counted, not shown. The viewer's browser loads
the images straight from blob storage, so a host page's CSP needs those hosts
in img-src (the layout's `image_hosts` lists them).
"""

import re

import pandas as pd

from playground_helpers.widgets import Carousel, Empty, Param, Text, UUID, query, scope, widget

PHOTOS = [   # (column, caption), in the order shown
    ("outlet_exterior_photo", "Exterior"),
    ("outlet_entrance_photo", "Entrance"),
    ("outlet_interior_photo", "Interior"),
    ("product_shelf_photo", "Product shelf"),
    ("drinks_menu_photos", "Drinks menu"),
    ("food_menu_photo", "Food menu"),
]
URL = re.compile(r"https://[^\s,;\"'\]\}]+")
ON_PHONE = re.compile(r"(^|[\s,:\"'])/(storage|data/user)/")


def _within():
    """For a tenant's picker: only its countries (and provinces), so the names it lists are ones it may see."""
    s = scope()
    if s is None or "*" in s.countries:
        return "", {}
    return (" and split_part(g.iso3166_2, '-', 1) = any(%(cc)s)" + (" and g.admin_1 = any(%(a1)s)" if s.admin_1 else ""),
            {"cc": list(s.countries), "a1": list(s.admin_1)})


def outlets(q: str, limit: int):
    """Surveyed outlets whose name matches, labelled with their area."""
    w, extra = _within()
    return query("warehouse", f"""
        select l.id::text, l.name || coalesce(' · ' || g.admin_2, '') || coalesce(', ' || g.admin_1, '')
        from warehouse.location_features f
        join warehouse.locations l on l.id = f.location_id
        left join warehouse.location_geometry g on g.location_id = l.id
        where l.name ilike %(q)s and f.outlet_exterior_photo like 'https://%%'{w}
        order by l.name limit %(n)s""", q=f"%{q}%", n=limit, **extra)


@widget(title="Outlet photos", category="Outlets", kind="detail", tags=["warehouse", "survey", "photos"],
        cache=3600, requires=["warehouse"], columns=1, tenant=True, params={
            "location_id": Param(UUID, label="Outlet", lookup=outlets, example="019e725e-6607-70c7-b94e-0199184c269b",
                                 help="A warehouse location id (GUID)", scope="location")})
def outlet_photos(location_id: str):
    """The field survey's photos of an outlet (exterior, entrance, interior, shelf, menus) in a carousel.

    A tenant sees only the photo fields it is entitled to (the others come back empty from query())."""
    cols = ", ".join(f"f.{c}" for c, _ in PHOTOS)
    row = query("warehouse", f"""
        select l.name, f.location_id as surveyed, {cols}
        from warehouse.locations l
        left join warehouse.location_features f on f.location_id = l.id
        where l.id = %(id)s""", id=location_id)
    if row.empty:
        return Text(f"The warehouse has no location `{location_id}`.")
    r = row.iloc[0]
    name = (r["name"] or "").strip()
    if pd.isna(r["surveyed"]):
        return Empty(f"**{name}** hasn't been surveyed yet, so there are no photos.")

    photos, seen, on_phone = [], set(), 0
    for col, caption in PHOTOS:
        value = r[col] if isinstance(r[col], str) else ""
        urls = [u for u in dict.fromkeys(URL.findall(value)) if u not in seen]
        on_phone += len(ON_PHONE.findall(value))
        for n, url in enumerate(urls, 1):
            seen.add(url)
            photos.append({"src": url, "caption": f"{caption} ({n} of {len(urls)})" if len(urls) > 1 else caption})

    note = (f"{on_phone} more photo{'s were' if on_phone > 1 else ' was'} taken but never uploaded "
            "from the surveyor's phone." if on_phone else None)
    if not photos:
        return Empty(f"The survey of **{name}** has no uploaded photos." + (f" {note}" if note else ""))
    blocks = [Carousel(pd.DataFrame(photos), src="src", caption="caption", height=340,
                       title=f"{name} · {len(photos)} photo{'s' if len(photos) > 1 else ''}")]
    if note:
        blocks.append(Text(note))
    return blocks
