"""How many outlets sell bread in a country, per province: curated data (curated.bread_outlets, made from the
warehouse by the bread_outlets pipeline asset), so apps can show it as well as embedding pages.

Internal: it isn't tenant-scoped (the table counts every outlet in a country), so tenant embeds refuse it.
"""

from playground_helpers.widgets import Chart, Empty, Kpi, Param, Text, query, widget


def _ready() -> bool:
    """Has the bread_outlets asset made its table yet?"""
    return bool(query("curated", "select to_regclass('curated.bread_outlets') is not null as ok").iloc[0]["ok"])


def countries(q: str, limit: int):
    """The countries in the curated table, most outlets first."""
    if not _ready():
        return []
    return query("curated", """select country, country from bread_outlets where country ilike %(q)s
                               group by 1 order by sum(locations) desc limit %(n)s""", q=f"%{q}%", n=limit)


@widget(title="Bread outlets", category="Areas & markets", kind="summary", tags=["curated", "products"], cache=900,
        columns=2, params={
            "country": Param(str, example="ZA", lookup=countries, label="Country", help="ISO country code"),
            "verified": Param(bool, default=True, label="Verified only"),
        })
def bread_outlets(country: str, verified: bool = True):
    """Enabled outlets per province and how many of them sell bread, with the share that does."""
    if not _ready():
        return Text("No data yet: curated.bread_outlets is made by the bread_outlets pipeline asset (from the warehouse).")
    rows = query("curated", """
        select province, sum(locations)::bigint as locations, sum(bread_locations)::bigint as bread
        from bread_outlets where country = %(c)s and (not %(v)s or verified)
        group by 1 order by 2 desc""", c=country, v=verified)
    if rows.empty:
        return Empty(f"No outlets for {country} in curated.bread_outlets (has the bread_outlets asset run?).")
    rows["share"] = rows["bread"] / rows["locations"]
    total = {"locations": int(rows["locations"].sum()), "bread": int(rows["bread"].sum())}
    total["share"] = total["bread"] / total["locations"] if total["locations"] else 0.0
    which = "verified outlets" if verified else "outlets"
    return [
        Kpi(total, value=["locations", "bread", "share"], label=["Outlets", "Sell bread", "Share"],
            format=["int", "int", "percent:1"], caption=[f"{country}, {which}", None, None], span="full"),
        Chart(rows.head(12), kind="bar", x="province", y=["locations", "bread"], format="int",
              title="Per province (the 12 largest)", span="full"),
    ]
