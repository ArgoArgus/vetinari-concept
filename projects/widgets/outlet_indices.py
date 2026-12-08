"""An outlet's location indices from the warehouse (location_indices): seven
0–10 scores (footfall, volume potential, size, image, sophistication, digital
presence, distribution), each against the average of outlets of the same type.

Reads the outside source `warehouse` directly. The id is the warehouse
location id, so it follows a click on the outlets map (`outlet-map` emits
`location_id`).
"""

import pandas as pd

from playground_helpers.widgets import UUID, Chart, Kpi, List, Param, Text, query, scope, widget

INDICES = [   # (column, label), in the order shown
    ("footfall_index", "Footfall"),
    ("volume_potential_index", "Volume potential"),
    ("size_capacity_index", "Size & capacity"),
    ("image_level_index", "Image"),
    ("sophistication_index", "Sophistication"),
    ("digital_presence_index", "Digital presence"),
    ("distribution_level_index", "Distribution"),
]


def _within():
    """For a tenant's picker: only its countries (and provinces), so the names it lists are ones it may see."""
    s = scope()
    if s is None or "*" in s.countries:
        return "", {}
    return (" and split_part(g.iso3166_2, '-', 1) = any(%(cc)s)" + (" and g.admin_1 = any(%(a1)s)" if s.admin_1 else ""),
            {"cc": list(s.countries), "a1": list(s.admin_1)})


def outlets(q: str, limit: int):
    """Outlets with indices whose name matches, labelled with their area."""
    w, extra = _within()
    return query("warehouse", f"""
        select l.id::text, l.name || coalesce(' · ' || g.admin_2, '') || coalesce(', ' || g.admin_1, '')
        from warehouse.location_indices i
        join warehouse.locations l on l.id = i.location_id
        left join warehouse.location_geometry g on g.location_id = l.id
        where l.name ilike %(q)s{w}
        order by l.name limit %(n)s""", q=f"%{q}%", n=limit, **extra)


@widget(title="Outlet indices", category="Outlets", kind="detail", tags=["warehouse", "indices"], cache=3600,
        requires=["warehouse"], columns=1, tenant=True, params={
            "location_id": Param(UUID, label="Outlet", lookup=outlets, example="019e725e-6607-70c7-b94e-0199184c269b",
                                 help="A warehouse location id (GUID)", scope="location")})
def outlet_indices(location_id: str):
    """An outlet's location indices (0–10), each next to the average for outlets of the same type."""
    cols = ", ".join(f"i.{c}" for c, _ in INDICES)
    row = query("warehouse", f"""
        select l.name, i.outlet_type, i.updated_at, g.admin_1, g.admin_2, i.location_id as scored, {cols}
        from warehouse.locations l
        left join warehouse.location_indices i on i.location_id = l.id
        left join warehouse.location_geometry g on g.location_id = l.id
        where l.id = %(id)s""", id=location_id)
    if row.empty:
        return Text(f"The warehouse has no location `{location_id}`.")
    r = row.iloc[0]
    area = ", ".join(x for x in [r["admin_2"], r["admin_1"]] if isinstance(x, str))
    if pd.isna(r["scored"]):
        return [Kpi(pd.DataFrame([{"name": (r["name"] or "").strip(), "area": area}]), value="name", label="Outlet",
                    caption="area"),
                Text("This outlet has no indices yet.")]

    # Peers: outlets of the same type. Their average, and the share scoring below this outlet. For a tenant, only
    # peers it may see (its countries, provinces and location types): an aggregate over others is still theirs.
    # A tenant that may not view outlet types (the outlet_type field) compares with every outlet it may see.
    mine = {c: (None if pd.isna(r[c]) else float(r[c])) for c, _ in INDICES}
    peer_sql = ", ".join(f"avg(i.{c}) as {c}_avg, avg((i.{c} < %({c})s::numeric)::int) as {c}_below" for c, _ in INDICES)
    s = scope()
    otype = r["outlet_type"]
    joins, where, extra = [], ["true"], {}
    if otype is not None:
        where.append("i.outlet_type = %(type)s")
        extra["type"] = otype
    if s is not None and "*" not in s.countries:
        joins.append("join warehouse.location_geometry g on g.location_id = i.location_id")
        where.append("split_part(g.iso3166_2, '-', 1) = any(%(countries)s)")
        extra["countries"] = list(s.countries)
        if s.admin_1:
            where.append("g.admin_1 = any(%(admin_1)s)")
            extra["admin_1"] = list(s.admin_1)
    if s is not None and "*" not in s.location_types:
        joins.append("join warehouse.locations pl on pl.id = i.location_id")
        where.append("pl.location_segmentation_id::text = any(%(types)s)")
        extra["types"] = list(s.location_types)
    peers = query("warehouse", f"""
        select count(*) as n, {peer_sql}
        from warehouse.location_indices i {' '.join(joins)}
        where {' and '.join(where)}""", **mine, **extra).iloc[0]

    # Indices nobody of this type has a score for (distribution, today) are left out.
    shown = [(c, label) for c, label in INDICES if mine[c] is not None or pd.notna(peers[f"{c}_avg"])]
    peer = f"{otype} average" if otype else "Average"
    kind = f"{otype} outlets" if otype else "outlets"
    scores = pd.DataFrame([{"index": label, "This outlet": mine[c], peer: peers[f"{c}_avg"]} for c, label in shown])
    rows = []
    for c, label in shown:
        if mine[c] is None:
            rows.append({"index": label, "value": "not scored", "note": None})
        else:
            below = peers[f"{c}_below"]
            note = None if pd.isna(below) else f"Higher than {round(float(below) * 100)}% of {kind}"
            rows.append({"index": label, "value": round(mine[c], 1), "note": note})
    scored = {label: mine[c] for c, label in INDICES if mine[c] is not None}
    best = max(scored, key=scored.get) if scored else None

    head = pd.DataFrame([{"name": (r["name"] or "").strip(), "type": r["outlet_type"], "best": best,
                          "best_value": f"{scored[best]:.1f} of 10" if best else None, "area": area,
                          "peers": f"{int(peers['n']):,} outlets" + (" of this type" if otype else "")
                                   + (f" in {s.name}'s area" if s is not None else "")}])
    return [
        Kpi(head, value=["name", "type", "best"], label=["Outlet", "Type", "Strongest index"],
            caption=["area", "peers", "best_value"]),
        Chart(scores, kind="bar", x="index", y=["This outlet", peer], horizontal=True, format="decimal:1",
              height=40 + 36 * len(scores), title="Indices (0–10)",
              option={"xAxis": {"min": 0, "max": 10}, "yAxis": {"inverse": True}}),
        List(pd.DataFrame(rows), label="index", subtitle="note", value="value", format="decimal:1",
             title="Against its peers"),
    ]
