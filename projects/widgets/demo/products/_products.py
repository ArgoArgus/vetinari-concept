"""DEMO: what the demo locations sell, by product category and subcategory (docs/demo-plan.md).

Made-up monthly sales per location and line (the seed's product tables in the source `demo`): revenue, units,
stock-out days, each place's price against the market, and which lines are bought together. Every widget here
is tenant-safe: a tenant sees only its own locations (its granted regions and location types), and every figure,
peer comparison and "opportunity" is worked out within them.

They are made to work together on one dashboard (demo-category-pulse): the same Region, Type, Category,
Subcategory and Months parameters everywhere, clicks that emit what they show (a category, a line, a region,
a location), and a Subcategory lookup that follows the Category chosen. Changes compare the months shown with
the same months a year before, so a season isn't mistaken for growth.

What the product widgets (one per file here) share; the demo's own types, regions and colours are in
../_common.py."""

from __future__ import annotations

import pandas as pd

from playground_helpers.widgets import Param, UUID, query, scope

from .._common import region_param, type_param


MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MONTHS_LONG = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
               "November", "December"]
PLURAL = {"shop": "shops", "kiosk": "kiosks", "depot": "depots", "station": "stations"}


# --- scope: like the location widgets' (locations/_locations.py), for the product tables -----------

def within(alias: str = "l") -> tuple[str, dict]:
    """SQL (and params) keeping a query to the tenant's regions and location types; nothing outside a tenant."""
    s = scope()
    if s is None:
        return "", {}
    sql, params = "", {}
    for dim, col in (("region", "region"), ("location_type", "location_type")):
        granted = s.values(dim)
        if "*" in granted:
            continue
        sql += f" and {alias}.{col} = any(%({dim}s)s)"
        params[f"{dim}s"] = list(granted)
    return sql, params


def where(location_type=None, region=None, category=None, subcategory=None, s="s", l="l") -> tuple[str, dict]:
    """within(), the page's Type and Region, and the Category and Subcategory chosen (on the sales alias `s`)."""
    sql, p = within(l)
    for col, alias, v in (("location_type", l, location_type), ("region", l, region), ("category", s, category),
                          ("subcategory", s, subcategory)):
        if v and alias:
            sql += f" and {alias}.{col} = %(want_{col})s"
            p[f"want_{col}"] = v
    return sql, p


# --- parameters: the same names, types and meaning in every widget here ----------------------------

def pick_category(q: str, limit: int):
    """The categories your locations sell."""
    w, p = within()
    return query("demo", f"""
        select c.category as value, min(c.category_label) as label from product_categories c
        where c.category_label ilike %(q)s and exists (
          select 1 from location_products lp join locations l using (location_id) where lp.category = c.category{w})
        group by c.category order by min(c.category_label) limit %(n)s""", q=f"%{q}%", n=limit, **p)


def pick_subcategory(q: str, limit: int, category=None):
    """The lines your locations sell: within the Category chosen, if one is."""
    w, p = within()
    return query("demo", f"""
        select c.subcategory as value, c.subcategory_label as label from product_categories c
        where c.subcategory_label ilike %(q)s and (%(cat)s::text is null or c.category = %(cat)s) and exists (
          select 1 from location_products lp join locations l using (location_id) where lp.subcategory = c.subcategory{w})
        order by c.category_label, c.subcategory_label limit %(n)s""", q=f"%{q}%", n=limit, cat=category, **p)


def category_param():
    return Param(str, label="Category", required=False, lookup=pick_category, tenant_lookup=True,
                 pattern=r"[a-z_]{1,40}", help="A product category (groceries, beverages, ...)")


def subcategory_param():
    return Param(str, label="Subcategory", required=False, lookup=pick_subcategory, tenant_lookup=True,
                 pattern=r"[a-z_]{1,40}", help="A line within a category (soft_drinks, airtime, ...)")


def months_param():
    return Param(int, label="Months", required=False, default=12,
                 choices={3: "Last 3 months", 6: "Last 6 months", 12: "Last 12 months"},
                 help="How many recent months the figures cover (compared with the same months a year before)")


def pick_location(q: str, limit: int):
    w, p = within()
    return query("demo", f"""
        select l.location_id::text as value, l.name || ' · ' || l.location_type || ', ' || l.region as label
        from locations l where l.name ilike %(q)s{w} order by l.name limit %(n)s""", q=f"%{q}%", n=limit, **p)


LOCATION = Param(UUID, label="Location", lookup=pick_location, scope="demo_location",
                 example="45c36888-c292-5ec8-b62a-5a61afb6adea", help="A demo location (pick by name)")

FILTERS = {"location_type": type_param(), "region": region_param(), "category": category_param(),
           "subcategory": subcategory_param(), "months": months_param()}


def params(*names, **more) -> dict:
    return {**{n: FILTERS[n] for n in names}, **more}


# --- data ------------------------------------------------------------------------------------------

def catalogue() -> pd.DataFrame:
    """Every line: category, its label and colour, subcategory and its label."""
    return query("demo", """select category, category_label, colour, subcategory, subcategory_label
                            from product_categories order by category_label, subcategory_label""")


def monthly(location_type=None, region=None, category=None, subcategory=None, by=("category", "subcategory")):
    """Sales per month (and `by`: category, subcategory, region, location_type) within scope and the choices:
    revenue, units, stock-out days, lines on sale, locations selling, and the revenue lost to stock-outs."""
    w, p = where(location_type, region, category, subcategory)
    cols = "".join(f", {'s' if c in ('category', 'subcategory') else 'l'}.{c}" for c in by)
    df = query("demo", f"""
        select s.month{cols}, sum(s.revenue)::float8 as revenue, sum(s.units)::float8 as units,
               sum(s.oos_days)::float8 as oos_days, count(*)::int as lines, count(distinct s.location_id)::int as locations,
               sum(s.revenue * (0.8 * s.oos_days / 30.0) / (1 - 0.8 * s.oos_days / 30.0))::float8 as lost
        from product_sales s join locations l using (location_id)
        where true{w} group by {', '.join(str(i + 1) for i in range(len(by) + 1))} order by 1""", **p)
    if not df.empty:
        df["month"] = pd.to_datetime(df["month"])
    return df


def periods(df: pd.DataFrame, months: int):
    """(this period, the same months a year before, the last month) as masks over df.month."""
    last = df.month.max()
    start = last - pd.DateOffset(months=months)
    now = df.month > start
    before = (df.month > start - pd.DateOffset(months=12)) & (df.month <= last - pd.DateOffset(months=12))
    return now, before, last


def change(now: float, before: float):
    return (now - before) / before if before else None


def money(v) -> str:
    """Rand, short: R 1.2M, R 340K, R 950."""
    v = float(v or 0)
    for div, unit in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(v) >= div:
            return f"R {v / div:.1f}{unit}"
    return f"R {v:.0f}"


def pct(v, signed=True) -> str:
    return "—" if v is None or pd.isna(v) else (f"{v:+.0%}" if signed else f"{v:.0%}")


def span_label(months: int) -> str:
    return f"last {months} months" if months > 1 else "last month"


def selection_label(cat: pd.DataFrame, category=None, subcategory=None) -> str:
    if subcategory:
        hit = cat[cat.subcategory == subcategory]
        return hit.subcategory_label.iat[0] if len(hit) else subcategory
    if category:
        hit = cat[cat.category == category]
        return hit.category_label.iat[0] if len(hit) else category
    return "All your lines"


# --- the widgets -----------------------------------------------------------------------------------


def per_location(location_type=None, region=None, category=None, subcategory=None, months=12) -> pd.DataFrame:
    """Each location in scope with its sales of what is chosen: revenue now and a year before (a month, on
    average), its price against the market, stock-out days, and whether it sells it."""
    w, p = where(location_type, region, category, subcategory, s=None)
    sel, sp = "", {}
    for col, v in (("category", category), ("subcategory", subcategory)):
        if v:
            sel += f" and s.{col} = %(sel_{col})s"
            sp[f"sel_{col}"] = v
    df = query("demo", f"""
        with last as (select max(month) as m from product_sales),
        s as (
          select s.location_id,
                 sum(s.revenue) filter (where s.month > (select m from last) - make_interval(months => %(n)s))::float8 as revenue,
                 sum(s.revenue) filter (where s.month > (select m from last) - make_interval(months => %(n)s + 12)
                                          and s.month <= (select m from last) - interval '12 months')::float8 as revenue_ly,
                 avg(s.oos_days) filter (where s.month > (select m from last) - make_interval(months => %(n)s))::float8 as oos
          from product_sales s where true{sel} group by 1),
        lp as (
          select lp.location_id, (sum(lp.price_index) / count(*))::float8 as price_index, count(*)::int as lines
          from location_products lp where (lp.dropped_on is null){sel.replace('s.', 'lp.')} group by 1),
        tot as (
          select location_id, sum(revenue)::float8 as all_revenue from product_sales
          where month > (select m from last) - make_interval(months => %(n)s) group by 1)
        select l.location_id::text as location_id, l.name, l.location_type, l.region, l.lat, l.lon, f.size_sqm,
               coalesce(s.revenue, 0) / %(n)s as revenue, coalesce(s.revenue_ly, 0) / %(n)s as revenue_ly,
               s.oos, lp.price_index, coalesce(lp.lines, 0) as lines, coalesce(tot.all_revenue, 0) / %(n)s as all_revenue
        from locations l join location_features f using (location_id)
        left join s using (location_id) left join lp using (location_id) left join tot using (location_id)
        where true{w}""", n=months, **p, **sp)
    df["sells"] = df.lines > 0
    df["growth"] = (df.revenue - df.revenue_ly) / df.revenue_ly.where(df.revenue_ly > 0)
    return df


def gaps(df: pd.DataFrame) -> pd.DataFrame:
    """Each location's peers (the same type in the same region): how many of them sell it, and what one typically
    takes for it a month (the median seller, scaled to this location's size by its total revenue)."""
    out = df.copy()
    grp = out.groupby(["location_type", "region"])
    out["peer_share"] = grp.sells.transform("mean")
    sellers = out[out.sells & (out.revenue > 0)]
    ratio = (sellers.revenue / sellers.all_revenue.where(sellers.all_revenue > 0)).groupby(
        [sellers.location_type, sellers.region]).median().rename("typical_share")
    out = out.merge(ratio.reset_index(), on=["location_type", "region"], how="left")
    out["opportunity"] = (out.all_revenue * out.typical_share).where(~out.sells & (out.peer_share >= 0.5), 0).fillna(0)
    return out


def ward_filters(region=None) -> list[dict]:
    """One ward layer per granted region (a tenant's tiles name one region each)."""
    s = scope()
    if s is None:
        return [{"region": region} if region else {}]
    granted = s.values("region")
    if "*" in granted:
        return [{"region": region} if region else {}]
    return [{"region": r} for r in granted if not region or r == region]
