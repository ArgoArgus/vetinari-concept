"""An outlet's profile from the warehouse's field survey (location_features).

Reads the outside source `warehouse` directly (register it with
`task ctl -- add-source warehouse ...`); without it the gallery shows
"not connected". The id is the warehouse location id, the same GUID the
frontend uses for a location.
"""

import pandas as pd

from playground_helpers.widgets import UUID, Kpi, List, Map, Param, Text, query, scope, widget

# (group, label, column) of location_features worth showing, in order.
FEATURES = [
    ("Trading", "Days", "outlet_trading_days"),
    ("Trading", "Opens", "outlet_opening_times"),
    ("Trading", "Closes", "outlet_closing_times"),
    ("Trading", "Years in operation", "years_in_operation"),
    ("Trading", "Size", "outlet_size"),
    ("Trading", "Employees", "amount_employees"),
    ("Venue", "Tables", "amount_tables"),
    ("Venue", "Chairs", "amount_chairs"),
    ("Venue", "Bartenders", "has_bartenders"),
    ("Venue", "Waiters", "has_waiters"),
    ("Venue", "Big screen TV", "has_bigscreen_tvcontent"),
    ("Venue", "DJ", "has_dj_facilities"),
    ("Venue", "Dance floor", "has_dancefloor"),
    ("Venue", "Pool tables", "has_pool_gaming_tables"),
    ("Venue", "Food menu", "food_menu_available"),
    ("Drinks", "Liquor licence", "has_liquor_licence"),
    ("Drinks", "Draught taps", "amount_draught_taps"),
    ("Drinks", "Branded fridges", "amount_branded_fridges"),
    ("Drinks", "Unbranded fridges", "amount_unbranded_fridges"),
    ("Drinks", "Premium spirits / wine", "sells_premium_spirits_wine_champagne"),
    ("Drinks", "Visible brands", "visible_brands_fridges"),
    ("Commercial", "Payment", "payment_terms_accepted"),
    ("Commercial", "POS machine", "use_pos_machine"),
    ("Commercial", "Buys every", "monthly_purchase_frequency"),
    ("Commercial", "Primary supplier", "primary_supplier"),
    ("Commercial", "Delivers to customers", "offers_delivery"),
    ("Commercial", "Road access", "road_logistic_access"),
    ("Commercial", "Electricity", "source_of_electricity"),
]
WEEK = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _within():
    """For a tenant's picker: only its countries (and provinces), so the names it lists are ones it may see."""
    s = scope()
    if s is None or "*" in s.countries:
        return "", {}
    return (" and split_part(g.iso3166_2, '-', 1) = any(%(cc)s)" + (" and g.admin_1 = any(%(a1)s)" if s.admin_1 else ""),
            {"cc": list(s.countries), "a1": list(s.admin_1)})


def outlets(q: str, limit: int):
    """Outlets with a survey whose name matches, labelled with their area."""
    w, extra = _within()
    return query("warehouse", f"""
        select l.id::text, l.name || coalesce(' · ' || g.admin_2, '') || coalesce(', ' || g.admin_1, '')
        from warehouse.location_features f
        join warehouse.locations l on l.id = f.location_id
        left join warehouse.location_geometry g on g.location_id = l.id
        where l.name ilike %(q)s{w}
        order by l.name limit %(n)s""", q=f"%{q}%", n=limit, **extra)


def _days(text):
    if not isinstance(text, str):
        return text
    days = [d.strip() for d in text.split(",") if d.strip()]
    if days == WEEK:
        return "Every day"
    if days == WEEK[:5]:
        return "Weekdays"
    return ", ".join(d[:3] for d in days)


def _value(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    if isinstance(v, str):
        low = v.strip().lower()
        if low in ("true", "false"):
            return low == "true"
        return v.replace(",", ", ").strip() or None
    return v


@widget(title="Outlet profile", category="Outlets", kind="detail", tags=["warehouse", "survey", "map"], cache=3600,
        requires=["warehouse"], columns=2, tenant=True, params={
    "location_id": Param(UUID, label="Outlet", lookup=outlets, example="019e725e-6607-70c7-b94e-0199184c269b",
                         help="A warehouse location id (GUID)", scope="location")})
def outlet_profile(location_id: str):
    """What the field survey found at an outlet: trading, venue, drinks and commercial details.

    For a tenant, only the outlets and survey fields it is entitled to (fields it may not see come back
    empty from query() and are left out)."""
    row = query("warehouse", """
        select l.name, l.start_latitude as lat, l.start_longitude as lon, s.location_type,
               g.admin_1, g.admin_2, g.formatted_address, f.*
        from warehouse.locations l
        left join warehouse.location_features f on f.location_id = l.id
        left join warehouse.location_segmentation s on s.id = l.location_segmentation_id
        left join warehouse.location_geometry g on g.location_id = l.id
        where l.id = %(id)s""", id=location_id)
    if row.empty:
        return Text(f"The warehouse has no location `{location_id}`.")
    r = row.iloc[0]
    head = pd.DataFrame([{
        "name": (r.get("outlet_name") or r["name"] or "").strip(),
        "type": r.get("outlet_type") or r.get("location_type"),
        "category": r.get("outlet_category") or r.get("outlet_business_type"),
        "area": ", ".join(x for x in [r.get("admin_2"), r.get("admin_1")] if isinstance(x, str)),
    }])
    blocks = [Kpi(head, value=["name", "type", "category"], label=["Outlet", "Type", "Category"],
                  caption=["area", None, None], span="full")]
    if r.get("location_id") is None or (isinstance(r.get("location_id"), float) and pd.isna(r.get("location_id"))):
        blocks.append(Text("This outlet hasn't been surveyed yet, so there is no profile."))
    else:
        items = []
        for group, label, col in FEATURES:
            v = _value(_days(r.get(col)) if col == "outlet_trading_days" else r.get(col))
            if v is not None:
                items.append({"group": group, "feature": label, "value": "Yes" if v is True else "No" if v is False else v})
        df = pd.DataFrame(items)
        for group in dict.fromkeys(g for g, _, _ in FEATURES):
            part = df[df["group"] == group] if len(df) else df
            if len(part):
                blocks.append(List(part, label="feature", value="value", title=group, limit=20))
    if pd.notna(r["lat"]) and pd.notna(r["lon"]):
        blocks.append(Map(row, lat="lat", lon="lon", label="name", popup=["formatted_address"], zoom=15,
                          height=220, span="full"))
    return blocks
