"""A tenant's own accounts: a dataset curated for one tenant (`accounts` in its own schema,
made by the tenant_accounts pipeline asset), shown only to that tenant.

It takes no id: query("tenant", ..., dataset="accounts") binds the caller's
tenant, so a page can't ask for anyone else's accounts. Outside a tenant page
(the gallery) there is no tenant, so it says so instead of showing data.
Clicking an account selects its outlet (location_id), so the profile, photos
and indices can follow it.
"""

from playground_helpers.widgets import Chart, Empty, Kpi, Param, Table, Text, query, scope, widget


def tiers(q: str, limit: int):
    """The tiers in this tenant's own accounts (none outside a tenant page)."""
    s = scope()
    if s is None or "accounts" not in s.datasets:
        return []
    return query("tenant", """select distinct tier, tier from accounts where tenant_id = %(tenant_id)s
                              and tier ilike %(q)s order by 1 limit %(n)s""", dataset="accounts", q=f"%{q}%", n=limit)


@widget(title="Our accounts", category="Outlets", kind="picker", tags=["tenant-data", "accounts"],
        emits=["location_id"], cache=600, columns=2, tenant=True, params={
            "tier": Param(str, required=False, lookup=tiers, label="Tier", tenant_lookup=True),
        })
def account_outlets(tier: str | None = None):
    """The outlets this tenant sells to, from its own curated accounts: tier, rep and monthly volume."""
    s = scope()
    if s is None:
        return Text("This widget shows a tenant's own accounts (`accounts` in its own schema), so it only renders on a "
                    "tenant's page. Try it in a notebook with `run(..., tenant='playground:demo-brewing')`.")
    if "accounts" not in s.datasets:
        return Empty(f"{s.name} has no accounts curated for it (no `accounts` dataset grant).")
    rows = query("tenant", """
        select location_id::text as location_id, account_no, account_name, location_type, area, tier, rep,
               monthly_volume_hl
        from accounts where tenant_id = %(tenant_id)s and (%(tier)s::text is null or tier = %(tier)s)
        order by monthly_volume_hl desc""", dataset="accounts", tier=tier)
    if rows.empty:
        return Empty(f"{s.name} has no accounts" + (f" in tier {tier}." if tier else "."))
    head = {"accounts": len(rows), "gold": int((rows["tier"] == "Gold").sum()),
            "volume": float(rows["monthly_volume_hl"].sum())}
    by_rep = rows.groupby("rep", as_index=False)["monthly_volume_hl"].sum().sort_values("rep")
    return [
        Kpi(head, value=["accounts", "gold", "volume"], label=["Accounts", "Gold accounts", "Volume / month"],
            format=["int", "int", "decimal:1"], caption=[s.name, tier, "hectolitres"], span="full"),
        Table(rows, columns={"account_no": "Account", "account_name": "Outlet", "location_type": "Type",
                             "area": "Area", "tier": "Tier", "rep": "Rep", "monthly_volume_hl": "hl / month"},
              format={"monthly_volume_hl": "decimal:1"}, page_size=8, title="Accounts (click one)",
              emit={"location_id": "location_id"}, span="full"),
        Chart(by_rep, kind="bar", x="rep", y="monthly_volume_hl", format="decimal:1", title="Volume per rep",
              span="full", height=200),
    ]
