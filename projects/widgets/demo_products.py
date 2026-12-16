"""DEMO: what the demo locations sell, by product category and subcategory (docs/demo-plan.md).

Made-up monthly sales per location and line (the seed's product tables in the source `demo`): revenue, units,
stock-out days, each place's price against the market, and which lines are bought together. Every widget here
is tenant-safe: a tenant sees only its own locations (its granted regions and location types), and every figure,
peer comparison and "opportunity" is worked out within them.

They are made to work together on one dashboard (demo-category-pulse): the same Region, Type, Category,
Subcategory and Months parameters everywhere, clicks that emit what they show (a category, a line, a region,
a location), and a Subcategory lookup that follows the Category chosen. Changes compare the months shown with
the same months a year before, so a season isn't mistaken for growth.

    from playground_helpers import check
    check("~/projects/widgets/demo_products.py")
"""

from __future__ import annotations

import pandas as pd

from playground_helpers.widgets import (UUID, Chart, Empty, Kpi, List, Map, Param, Table, Text, Tiles, query, scope,
                                        widget)

CATEGORY = "Demo"
TYPES = ["shop", "kiosk", "depot", "station"]
REGIONS = ["north", "south", "east", "west", "central"]
TYPE_COLOURS = {"shop": "#2f7d5b", "kiosk": "#d97706", "depot": "#475569", "station": "#b91c1c"}
REGION_COLOURS = {"north": "#1EAFFB", "south": "#03DAC5", "east": "#FF8007", "west": "#A4E83A", "central": "#FF3902"}
CENTURION = (28.185, -25.862)
TILES = "demo-tiles"
MONEY = "currency:ZAR:compact"
MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MONTHS_LONG = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
               "November", "December"]
PLURAL = {"shop": "shops", "kiosk": "kiosks", "depot": "depots", "station": "stations"}


# --- scope: the same rules as demo_locations.py (each widget file loads on its own) -----------------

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


def type_param():
    return Param(str, label="Type", required=False, choices=TYPES)


def region_param():
    return Param(str, label="Region", required=False, choices=REGIONS)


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

@widget(title="Demo category pulse", category=CATEGORY, kind="summary", tags=["demo", "products"], tenant=True,
        columns=1, params=params("location_type", "region", "category", "subcategory", "months"))
def demo_product_pulse(location_type=None, region=None, category=None, subcategory=None, months=12):
    """The headline figures for what is chosen: revenue, revenue per location, units, locations selling,
    availability and what stock-outs cost, each against the same months a year before, with two years' trend."""
    m = monthly(location_type, region, category, subcategory, by=())
    if m.empty:
        return Empty("No sales for this selection in your locations.")
    now, before, _ = periods(m, months)
    a, b = m[now], m[before]
    per_loc = m.revenue / m.locations
    avail = 1 - m.oos_days / (m.lines * 30)
    figures = {
        "revenue": a.revenue.sum(), "d_revenue": change(a.revenue.sum(), b.revenue.sum()),
        "per_loc": (a.revenue / a.locations).mean(),
        "d_per_loc": change((a.revenue / a.locations).mean(), (b.revenue / b.locations).mean()),
        "units": a.units.sum(), "d_units": change(a.units.sum(), b.units.sum()),
        "selling": int(a.locations.iloc[-1]), "d_selling": change(a.locations.iloc[-1], b.locations.iloc[-1] if len(b) else 0),
        "avail": 1 - a.oos_days.sum() / (a.lines.sum() * 30),
        "d_avail": (1 - a.oos_days.sum() / (a.lines.sum() * 30)) - (1 - b.oos_days.sum() / (b.lines.sum() * 30))
        if len(b) else None,
        "lost": a.lost.sum(), "d_lost": change(a.lost.sum(), b.lost.sum()),
        "s_revenue": list(m.revenue), "s_per_loc": list(per_loc), "s_units": list(m.units),
        "s_selling": list(m.locations), "s_avail": list(avail), "s_lost": list(m.lost),
    }
    keys = ["revenue", "per_loc", "units", "selling", "avail", "lost"]
    vs = "on a year ago"                   # short: six tiles share a row (the label says which months)
    return Kpi(figures, value=keys, delta=[f"d_{k}" for k in keys], spark=[f"s_{k}" for k in keys],
               label=[f"Revenue, {span_label(months)}", "Per location, a month", "Units sold",
                      "Locations selling", "On the shelf", "Lost to stock-outs"],
               caption=[vs, vs, vs, vs, "of days, on a year ago", vs],
               format=[MONEY, MONEY, "compact", "int", "percent:1", MONEY],
               delta_format=["percent:1"] * 5 + ["percent:1"], good=["up"] * 5 + ["down"], span="full")


@widget(title="Demo category mix", category=CATEGORY, kind="picker", tags=["demo", "products"], tenant=True,
        emits=["category", "subcategory"], columns=1,
        params=params("location_type", "region", "category", "months",
                      view=Param(str, label="View", required=False, default="treemap",
                                 choices={"treemap": "Treemap", "sunburst": "Sunburst"})))
def demo_category_mix(location_type=None, region=None, category=None, months=12, view="treemap"):
    """Where the money is: revenue by category and line over the months chosen, as a treemap or a sunburst.
    Click a category or a line to select it. With a Category chosen, its lines only."""
    m = monthly(location_type, region, category, None)
    if m.empty:
        return Empty("No sales for this selection in your locations.")
    now, _, _ = periods(m, months)
    cat = catalogue()
    mix = m[now].groupby(["category", "subcategory"], as_index=False).revenue.sum().merge(cat, on=["category", "subcategory"])
    total = mix.revenue.sum()
    top = mix.groupby("category_label").revenue.sum().sort_values(ascending=False)
    line = mix.sort_values("revenue", ascending=False).iloc[0]
    note = (f"**{top.index[0]}** is {top.iloc[0] / total:.0%} of what you sell" if not category else
            f"**{line.subcategory_label}** is {line.revenue / total:.0%} of {line.category_label}")
    colours = dict(zip(cat.category, cat.colour))
    path = ["subcategory"] if category else ["category", "subcategory"]
    return [
        Text(note, kind="finding"),
        Chart(mix, kind=view, path=path, value="revenue", format=MONEY, height=330, colors=colours,
              labels={"category": "category_label", "subcategory": "subcategory_label"},
              emit={"category": "category", "subcategory": "subcategory"} if not category else {"subcategory": "subcategory"}),
    ]


@widget(title="Demo category trend", category=CATEGORY, kind="summary", tags=["demo", "products"], tenant=True,
        emits=["category", "subcategory"], columns=1,
        params=params("location_type", "region", "category", "subcategory"))
def demo_category_trend(location_type=None, region=None, category=None, subcategory=None):
    """Two years of monthly revenue, stacked by category (or by line, with a Category chosen); with a
    Subcategory, this year against last, month by month. Click a band to select it."""
    cat = catalogue()
    m = monthly(location_type, region, category, subcategory)
    if m.empty:
        return Empty("No sales for this selection in your locations.")
    if subcategory:
        s = m.groupby("month", as_index=False).revenue.sum()
        last = s.month.max()
        s["year"] = (s.month > last - pd.DateOffset(months=12)).map({True: "Last 12 months", False: "The 12 before"})
        s["at"] = s.month.dt.month.map(lambda k: MONTH_NAMES[k - 1])
        order = [MONTH_NAMES[(last.month + k) % 12] for k in range(12)]
        s["at"] = pd.Categorical(s["at"], categories=order, ordered=True)
        s = s.sort_values("at")
        s["at"] = s["at"].astype(str)
        label = selection_label(cat, category, subcategory)
        yoy = change(s[s.year == "Last 12 months"].revenue.sum(), s[s.year == "The 12 before"].revenue.sum())
        return [Text(f"**{label}** is {pct(yoy)} on last year", kind="finding"),
                Chart(s, kind="line", x="at", y="revenue", series="year", format=MONEY, height=290,
                      colors={"Last 12 months": "#0284c7", "The 12 before": "#94a3b8"},
                      option={"series": [{"lineStyle": {"width": 3}}, {"lineStyle": {"type": "dashed"}}]})]
    level = "subcategory" if category else "category"
    shown = f"{level}_label"
    labels = cat.drop_duplicates(level)[[level, shown]]
    s = m.groupby(["month", level], as_index=False).revenue.sum().merge(labels, on=level)
    s["month"] = s.month.dt.strftime("%Y-%m")
    colours = dict(zip(cat.category_label, cat.colour)) if level == "category" else None
    by = m.assign(at=m.month).groupby(["at", level]).revenue.sum().unstack(fill_value=0)
    last = by.index.max()
    now_, before_ = by[by.index > last - pd.DateOffset(months=12)].sum(), \
        by[(by.index <= last - pd.DateOffset(months=12)) & (by.index > last - pd.DateOffset(months=24))].sum()
    grew = ((now_ - before_) / before_.where(before_ > 0)).dropna()
    yoy = change(now_.sum(), before_.sum())
    names = dict(zip(labels[level], labels[shown]))
    finding = (f"Up **{pct(yoy, signed=False)}** on last year; **{names.get(grew.idxmax(), grew.idxmax())}** grew most"
               if yoy is not None and yoy >= 0 and len(grew) else
               f"**{pct(yoy)}** on last year" if yoy is not None else "")
    chart = Chart(s, kind="area", x="month", y="revenue", series=level, stack=True, format=MONEY, height=320,
                  labels={level: shown}, colors=colours, emit={level: level})
    return [Text(finding, kind="finding"), chart] if finding else chart


@widget(title="Demo seasonality", category=CATEGORY, kind="summary", tags=["demo", "products"], tenant=True,
        emits=["subcategory"], columns=1, params=params("location_type", "region", "category"))
def demo_seasonality(location_type=None, region=None, category=None):
    """When each line sells: every calendar month against the line's average month (two years of sales), the
    most seasonal lines first (or every line of the Category chosen). Click a cell to select the line."""
    cat = catalogue()
    m = monthly(location_type, region, category, None)
    if m.empty:
        return Empty("No sales for this selection in your locations.")
    m["moy"] = m.month.dt.month
    by = m.groupby(["subcategory", "moy"]).revenue.mean().unstack()
    idx = by.div(by.mean(axis=1), axis=0) - 1
    swing = (idx.max(axis=1) - idx.min(axis=1)).sort_values(ascending=False)
    keep = swing.index if category else swing.index[:12]
    cells = idx.loc[keep].stack().rename("vs_average").reset_index()
    cells["month"] = cells.moy.map(lambda k: MONTH_NAMES[int(k) - 1])
    cells = cells.merge(cat[["subcategory", "subcategory_label"]], on="subcategory")
    cells["subcategory"] = pd.Categorical(cells.subcategory, categories=list(keep), ordered=True)
    cells = cells.sort_values(["subcategory", "moy"])
    cells["subcategory"] = cells.subcategory.astype(str)
    k = m.month.max().month % 12 + 1
    upcoming = idx.loc[keep][k].sort_values()
    lab = dict(zip(cat.subcategory, cat.subcategory_label))
    hi, lo = upcoming.index[-1], upcoming.index[0]
    return [
        Text(f"**{MONTHS_LONG[k - 1]}:** stock up on {lab[hi]} ({pct(upcoming[hi])} on its usual month)", kind="finding"),
        Chart(cells, kind="heatmap", x="month", y="subcategory", value="vs_average", format="percent:0",
              labels={"subcategory": "subcategory_label"}, height=28 + 24 * len(keep) + 50,
              colors={"low": "#2563eb", "mid": "#e2e8f0", "high": "#ea580c"}, emit={"subcategory": "subcategory"}),
    ]


@widget(title="Demo category flow", category=CATEGORY, kind="summary", tags=["demo", "products"], tenant=True,
        emits=["region", "location_type", "category", "subcategory"], columns=1,
        params=params("location_type", "region", "category", "months"))
def demo_category_flow(location_type=None, region=None, category=None, months=12):
    """How revenue flows from regions through location types to categories (or, with a Category chosen, to its
    lines). Click a region, a type or a category to select it."""
    cat = catalogue()
    # Only the levels drawn (categories, or a chosen category's lines): every region, type and line by month is
    # more rows than a widget may read once a viewer sees all the regions (staff).
    last = "subcategory" if category else "category"
    m = monthly(location_type, region, category, None, by=("region", "location_type", last))
    if m.empty:
        return Empty("No sales for this selection in your locations.")
    now, _, _ = periods(m, months)
    a = m[now]
    links = pd.concat([
        a.groupby(["region", "location_type"], as_index=False).revenue.sum().set_axis(["source", "target", "revenue"], axis=1),
        a.groupby(["location_type", last], as_index=False).revenue.sum().set_axis(["source", "target", "revenue"], axis=1),
    ])
    links = links[links.revenue > 0]
    nodes = pd.concat([
        pd.DataFrame({"node": sorted(a.region.unique()), "kind": "region"}),
        pd.DataFrame({"node": sorted(a.location_type.unique()), "kind": "location_type"}),
        pd.DataFrame({"node": sorted(a[last].unique()), "kind": last}),
    ], ignore_index=True)
    names = {**dict(zip(cat.category, cat.category_label)), **dict(zip(cat.subcategory, cat.subcategory_label)),
             **{r: r.capitalize() for r in REGIONS}, **{t: PLURAL[t].capitalize() for t in TYPES}}
    nodes["label"] = nodes.node.map(names)
    for k in ("region", "location_type", "category", "subcategory"):
        nodes[k] = nodes.node.where(nodes.kind == k)
    if category:
        nodes["category"] = nodes.category.where(nodes.kind != "subcategory", category)
    colours = {**REGION_COLOURS, **TYPE_COLOURS, **dict(zip(cat.category, cat.colour))}
    return Chart(links, kind="sankey", source="source", target="target", value="revenue", format=MONEY, height=380,
                 nodes=nodes[["node", "label", "region", "location_type", "category", "subcategory"]], node="node",
                 labels={"node": "label"}, colors=colours,
                 emit={"region": "region", "location_type": "location_type", "category": "category",
                       "subcategory": "subcategory"})


@widget(title="Demo bought together", category=CATEGORY, kind="summary", tags=["demo", "products"], tenant=True,
        emits=["subcategory"], columns=1, params=params("location_type", "region", "category", "subcategory"))
def demo_basket_network(location_type=None, region=None, category=None, subcategory=None):
    """Which lines are bought together: a network of the strongest pairs (lift: how much more often than by
    chance), each line sized by its revenue and coloured by its category. With a Subcategory, what goes with it."""
    cat = catalogue()
    w, p = where(location_type, region, l="a")
    pairs = query("demo", f"""
        select a.subcategory_a, a.subcategory_b, sum(a.baskets)::float8 as baskets,
               (sum(a.lift * a.baskets) / nullif(sum(a.baskets), 0))::float8 as lift
        from product_affinity a where true{w} group by 1, 2""", **p)
    if pairs.empty:
        return Empty("No baskets for this selection in your locations.")
    m = monthly(location_type, region, None, None)
    now, _, _ = periods(m, 12)
    size = m[now].groupby("subcategory").revenue.sum()
    lab = dict(zip(cat.subcategory, cat.subcategory_label))
    inside = set(cat[cat.category == category].subcategory) if category else None
    if subcategory:
        mine = pairs[(pairs.subcategory_a == subcategory) | (pairs.subcategory_b == subcategory)].copy()
        mine["other"] = mine.subcategory_b.where(mine.subcategory_a == subcategory, mine.subcategory_a)
        near = set(mine.sort_values("lift", ascending=False).other.head(8))
        edges = pairs[pairs.subcategory_a.isin(near | {subcategory}) & pairs.subcategory_b.isin(near | {subcategory})]
        edges = edges[(edges.lift >= 1.25) | edges.subcategory_a.eq(subcategory) | edges.subcategory_b.eq(subcategory)]
    else:
        edges = pairs[pairs.lift >= 1.3]
        if inside:
            edges = edges[edges.subcategory_a.isin(inside) | edges.subcategory_b.isin(inside)]
        edges = edges.assign(score=edges.lift * edges.baskets ** 0.5).sort_values("score", ascending=False).head(48)
    used = sorted(set(edges.subcategory_a) | set(edges.subcategory_b))
    nodes = cat[cat.subcategory.isin(used)].assign(revenue=lambda d: d.subcategory.map(size).fillna(0))
    colours = dict(zip(cat.category_label, cat.colour))
    graph = Chart(edges, kind="graph", source="subcategory_a", target="subcategory_b", value="lift", format="decimal:1",
                  nodes=nodes[["subcategory", "subcategory_label", "category_label", "revenue"]], node="subcategory",
                  size="revenue", group="category_label", labels={"subcategory": "subcategory_label"},
                  colors=colours, height=400, emit={"subcategory": "subcategory"})
    if not subcategory:
        best = edges.sort_values("lift", ascending=False).iloc[0]
        return [Text(f"**{lab[best.subcategory_a]}** and **{lab[best.subcategory_b]}** sell together "
                     f"{best.lift:.1f}× more than chance", kind="finding"), graph]
    mine = mine.sort_values("lift", ascending=False).head(8).merge(
        cat[["subcategory", "subcategory_label", "colour"]], left_on="other", right_on="subcategory")
    mine["badge"] = mine.lift.map(lambda x: f"×{x:.1f}")
    return [*([Text(f"**{mine.subcategory_label.iat[0]}** goes best with {lab.get(subcategory, subcategory)}",
                    kind="finding")] if len(mine) else []), graph, List(mine, label="subcategory_label", value="baskets", badge="badge", bar=True, color="colour",
                        format="compact", title=f"Bought with {lab.get(subcategory, subcategory)} (baskets, last 3 months)",
                        emit={"subcategory": "other"})]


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


@widget(title="Demo range map", category=CATEGORY, kind="picker", tags=["demo", "products", "map"], tenant=True,
        emits=["location_id", "ward_id"], columns=1,
        params=params("location_type", "region", "category", "subcategory", "months",
                      show=Param(str, label="Show", required=False, default="revenue",
                                 choices={"revenue": "What they take", "growth": "Growth on last year",
                                          "gaps": "Gaps in the range"})))
def demo_range_map(location_type=None, region=None, category=None, subcategory=None, months=12, show="revenue"):
    """Your locations on the map for what is chosen: bubbles by revenue (coloured by type), by growth on a year
    before, or the gaps: locations that don't sell it though most of their peers (the same type, same region)
    do, sized by what a peer of their size takes for it. Click a location to pick it, a ward to select it."""
    cat = catalogue()
    df = per_location(location_type, region, category, subcategory, months)
    if df.empty:
        return Empty("No demo locations to show.")
    label = selection_label(cat, category, subcategory)
    wards = [Tiles(TILES, "demo_wards", kind="fill", filters=f, color="region", colors=REGION_COLOURS, opacity=0.07, name="Wards",
                   label="name", popup=["region"], emit={"ward_id": "ward_id"}) for f in ward_filters(region)]
    base = dict(lat="lat", lon="lon", label="name", emit={"location_id": "location_id"}, overlays=wards, name="Your locations",
                center=CENTURION, zoom=11.3, height=470, span="full", format=MONEY)
    df["type"] = df.location_type
    df["a_month"] = df.revenue.map(money)
    df["vs_last_year"] = df.growth.map(pct)
    if show == "gaps":
        if not (category or subcategory):
            return Empty("Pick a category or a line to see which of your locations don't sell it yet, though most of "
                         "their peers do.")
        g = gaps(df)
        g["status"] = g.sells.map({True: "Sells it"}).where(g.sells, g.opportunity.gt(0).map(
            {True: "Gap: most peers sell it", False: "Rarely sold by its kind"}))
        g["size"] = g.revenue.where(g.sells, g.opportunity)
        g["could_take"] = g.opportunity.map(lambda v: f"{money(v)} a month" if v else "")
        opp = g[g.opportunity > 0]
        head = (f"**{len(opp)} locations** could add {label}: about **{money(opp.opportunity.sum())} a month**"
                if len(opp) else f"Every location whose peers sell {label} sells it too")
        return [Text(head, kind="finding"), Map(g, color="status", size="size", popup=["type", "status", "a_month", "could_take"],
                                colors={"Sells it": "#0284c7", "Gap: most peers sell it": "#f97316",
                                        "Rarely sold by its kind": "#94a3b8"}, **base)]
    sold = df[df.revenue > 0].copy()
    if sold.empty:
        return Empty(f"None of your locations sold {label} in the {span_label(months)}.")
    if show == "growth":
        sold["growth_capped"] = sold.growth.clip(-0.5, 0.5)
        up = (sold.growth > 0).mean()
        head = f"**{up:.0%}** of the locations selling {label} grew on last year"
        return [Text(head, kind="finding"), Map(sold, shade="growth_capped", size="revenue", popup=["type", "a_month", "vs_last_year"],
                                shade_colors=["#dc2626", "#16a34a"], **{**base, "format": "percent:0"})]
    top = sold.sort_values("revenue", ascending=False).iloc[0]
    head = f"**{top['name']}** takes the most: {money(top.revenue)} a month"
    return [Text(head, kind="finding"), Map(sold, color="type", size="revenue", popup=["region", "a_month", "vs_last_year"],
                            colors=TYPE_COLOURS, **base)]


def ward_filters(region=None) -> list[dict]:
    """One ward layer per granted region (a tenant's tiles name one region each)."""
    s = scope()
    if s is None:
        return [{"region": region} if region else {}]
    granted = s.values("region")
    if "*" in granted:
        return [{"region": region} if region else {}]
    return [{"region": r} for r in granted if not region or r == region]


@widget(title="Demo top movers", category=CATEGORY, kind="summary", tags=["demo", "products"], tenant=True,
        emits=["category", "subcategory", "location_id"], columns=2,
        params=params("location_type", "region", "category", "subcategory", "months"))
def demo_top_movers(location_type=None, region=None, category=None, subcategory=None, months=12):
    """What is rising and what is falling on the same months a year before: lines (within the Category chosen),
    or, with a Subcategory, your locations for it. Bars are revenue now; click one to select it."""
    cat = catalogue()
    if subcategory:
        df = per_location(location_type, region, category, subcategory, months)
        df = df[(df.revenue > 0) & (df.revenue_ly > 0)].copy()
        if df.empty:
            return Empty("Nothing sold a year before to compare with.")
        df["badge"] = df.growth.map(pct)
        df["sub"] = df.location_type + ", " + df.region
        df["tone"] = df.growth.map(lambda g: "good" if g > 0 else "bad")
        df["colour"] = df.location_type.map(TYPE_COLOURS)
        common = dict(label="name", subtitle="sub", value="revenue", badge="badge", tone="tone", color="colour",
                      bar=True, format=MONEY, emit={"location_id": "location_id"}, limit=7)
        lab = selection_label(cat, category, subcategory)
        return [List(df.sort_values("growth", ascending=False).head(7), title=f"Rising: {lab}, a month", **common),
                List(df.sort_values("growth").head(7), title=f"Falling: {lab}, a month", **common)]
    m = monthly(location_type, region, category, None)
    if m.empty:
        return Empty("No sales for this selection in your locations.")
    now, before, _ = periods(m, months)
    g = pd.DataFrame({"revenue": m[now].groupby("subcategory").revenue.sum(),
                      "before": m[before].groupby("subcategory").revenue.sum()}).dropna().reset_index()
    g = g[g.before > 0]
    g["growth"] = g.revenue / g.before - 1
    g = g.merge(cat, on="subcategory")
    g["badge"] = g.growth.map(pct)
    g["tone"] = g.growth.map(lambda x: "good" if x > 0 else "bad")
    common = dict(label="subcategory_label", subtitle="category_label", value="revenue", badge="badge", tone="tone",
                  color="colour", bar=True, format=MONEY, emit={"subcategory": "subcategory", "category": "category"},
                  limit=6)
    return [List(g.sort_values("growth", ascending=False).head(6), title="Rising", **common),
            List(g.sort_values("growth").head(6), title="Falling", **common)]


@widget(title="Demo price position", category=CATEGORY, kind="summary", tags=["demo", "products"], tenant=True,
        emits=["location_id"], columns=1, params=params("location_type", "region", "category", "subcategory", "months"))
def demo_price_position(location_type=None, region=None, category=None, subcategory=None, months=12):
    """Price against takings: each location's prices against the market (100) and its revenue per m² a month,
    a bubble per location sized by revenue and coloured by type. Click one to pick it."""
    cat = catalogue()
    df = per_location(location_type, region, category, subcategory, months)
    df = df[(df.revenue > 0) & df.price_index.notna() & (df.size_sqm > 0)].copy()
    if df.empty:
        return Empty("No sales for this selection in your locations.")
    df["per_sqm"] = df.revenue / df.size_sqm
    names = {t: PLURAL[t].capitalize() for t in TYPES}
    for t in TYPES:
        df[names[t]] = df.per_sqm.where(df.location_type == t)
    shown = [names[t] for t in TYPES if (df.location_type == t).any()]
    # Within each type, what 10 points dearer goes with: the slope of revenue per m² on price (a least-squares fit).
    slopes = []
    for t, d in df.groupby("location_type"):
        if len(d) >= 8 and d.price_index.std() > 0:
            b = ((d.price_index - d.price_index.mean()) * (d.per_sqm - d.per_sqm.mean())).sum() / \
                ((d.price_index - d.price_index.mean()) ** 2).sum()
            slopes.append((t, 10 * b / d.per_sqm.mean()))
    note = ""
    counts = df.location_type.value_counts()
    slopes = sorted(slopes, key=lambda x: -counts.get(x[0], 0))
    if slopes and abs(slopes[0][1]) < 0.6:          # the type with the most locations, if the fit says anything
        t, s = slopes[0]
        what = "" if not (category or subcategory) else f" for {selection_label(cat, category, subcategory)}"
        note = f"{PLURAL[t].capitalize()} 10 points above the market take **{pct(s)}** per m²{what}"
    chart = Chart(df.rename(columns={"price_index": "Price index"}), kind="scatter", x="Price index", y=shown,
                  size="revenue", label="name", format="currency:ZAR", height=330,
                  colors={names[t]: c for t, c in TYPE_COLOURS.items()}, emit={"location_id": "location_id"},
                  option={"yAxis": {"name": "Revenue per m², a month", "nameTextStyle": {"align": "left"}},
                          "series": [{"markLine": {"silent": True, "symbol": "none", "data": [{"xAxis": 100}],
                                                   "label": {"formatter": "market price", "position": "insideStartTop",
                                                             "color": "#94a3b8"},
                                                   "lineStyle": {"type": "dashed", "color": "#94a3b8"}}}]})
    return [Text(note, kind="finding"), chart] if note else chart


@widget(title="Demo category leaders", category=CATEGORY, kind="summary", tags=["demo", "products"], tenant=True,
        emits=["location_id"], columns=1, params=params("location_type", "region", "category", "subcategory", "months"))
def demo_category_leaderboard(location_type=None, region=None, category=None, subcategory=None, months=12):
    """Your locations ranked by what they take for what is chosen (a month): growth on a year before, its share
    of the location's revenue, prices against the market and stock-out days. Click one to pick it."""
    df = per_location(location_type, region, category, subcategory, months)
    df = df[df.revenue > 0].sort_values("revenue", ascending=False).head(60).copy()
    if df.empty:
        return Empty("No sales for this selection in your locations.")
    df["share"] = df.revenue / df.all_revenue.where(df.all_revenue > 0)
    df["where"] = df.location_type + ", " + df.region
    columns = {"name": "Location", "where": "Type, region", "revenue": "A month", "growth": "On last year",
               "share": "Of its revenue", "price_index": "Price", "oos": "Out of stock (days)"}
    if not (category or subcategory):
        del columns["share"]                     # everything they sell: always 100%
    return Table(df, columns=columns,
                 format={"revenue": "currency:ZAR", "growth": "percent:0", "share": "percent:0", "price_index": "decimal:0",
                         "oos": "decimal:1"}, emit={"location_id": "location_id"}, page_size=8)


@widget(title="Demo category insights", category=CATEGORY, kind="summary", tags=["demo", "products"], tenant=True,
        emits=["subcategory"], columns=1, params=params("location_type", "region", "category", "subcategory", "months"))
def demo_category_insights(location_type=None, region=None, category=None, subcategory=None, months=12):
    """What to do, ranked by what it is worth a month, worked out afresh for what is chosen: lines most of a
    location's peers sell and it doesn't, stock-outs to fix, the season to stock up for, and lines falling on a
    year before. Click one to look at its line across the page."""
    cat = catalogue()
    lab = dict(zip(cat.subcategory, cat.subcategory_label))
    colour = dict(zip(cat.subcategory, cat.colour))
    m = monthly(location_type, region, category, subcategory, by=("location_type", "subcategory"))
    if m.empty:
        return Empty("No sales for this selection in your locations.")
    now, before, last = periods(m, months)
    acts = []

    def act(action, reason, value, sub):
        acts.append({"action": action, "reason": reason, "value": float(value), "subcategory": sub,
                     "colour": colour.get(sub, "#94a3b8")})

    # Gaps: lines most of a location's peers sell and it doesn't, at what the peers take.
    g = pd.DataFrame({"now": m[now].groupby("subcategory").revenue.sum(),
                      "before": m[before].groupby("subcategory").revenue.sum()}).dropna()
    for sub in (g.sort_values("now", ascending=False).index[:8] if not subcategory else [subcategory]):
        d = gaps(per_location(location_type, region, None, sub, months))
        opp = d[d.opportunity > 0]
        if len(opp):
            act(f"Add {lab[sub]} at {len(opp)} location{'s' if len(opp) > 1 else ''}", "most of their peers sell it",
                opp.opportunity.sum(), sub)
    # Stock-outs: what they cost a month, by line and type.
    lost = m[now].groupby(["subcategory", "location_type"]).lost.sum().sort_values(ascending=False) / months
    for (sub, t), v in lost.head(2).items():
        if v > 0:
            act(f"Keep {lab[sub]} in stock at {PLURAL[t]}", "lost to empty shelves", v, sub)
    # The season ahead: next month against its line's usual month, as extra takings.
    m["moy"] = m.month.dt.month
    month_rev = m.groupby(["subcategory", "moy"]).revenue.sum().unstack()
    years = max(1, m.month.dt.year.nunique() - 1)
    uplift = month_rev.div(month_rev.mean(axis=1), axis=0) - 1
    nxt = (last.month % 12) + 1
    if nxt in uplift.columns and len(uplift):
        hot = uplift[nxt].idxmax()
        if uplift[nxt][hot] > 0.08:
            extra = month_rev.loc[hot].mean() / years * uplift[nxt][hot]
            act(f"Stock up on {lab[hot]} for {MONTHS_LONG[nxt - 1]}", f"{pct(uplift[nxt][hot])} on its usual month",
                extra, hot)
    # Falling lines: what the fall costs a month against a year before.
    g = g[g.before > 0].assign(growth=lambda d: d.now / d.before - 1)
    for sub, r in g[g.growth < -0.05].sort_values("growth").head(2).iterrows():
        act(f"Look into {lab[sub]}", f"{pct(r.growth)} on last year", (r.before - r.now) / months, sub)
    if not acts:
        return Empty("Nothing stands out for this selection.")
    # At most three of one kind (gaps can outweigh everything else), so the list says more than one thing.
    df = pd.DataFrame(acts).assign(kind=lambda d: d.action.str.split().str[0])
    df = (df.sort_values("value", ascending=False).drop_duplicates("action").groupby("kind").head(3)
          .head(6).drop(columns="kind"))
    return [Text(f"About **{money(df.value.sum())} a month** to go after", kind="finding"),
            List(df, label="action", subtitle="reason", value="value", format=MONEY, bar=True, color="colour",
                 emit={"subcategory": "subcategory"})]


@widget(title="Demo location range", category=CATEGORY, kind="detail", tags=["demo", "products"], tenant=True,
        emits=["subcategory"], columns=2, params={"location_id": LOCATION})
def demo_location_range(location_id):
    """One location's range against its peers (your locations of the same type): its revenue and two years'
    trend, how much of the range its peers carry it carries too, its mix by category against theirs, and the
    lines it doesn't sell that most of them do, with what one could take."""
    loc = query("demo", """select l.name, l.location_type, l.region from locations l where l.location_id = %(id)s""",
                id=str(location_id))
    if loc.empty:
        return Empty("No such demo location.")
    r = loc.iloc[0]
    w, p = within()
    cat = catalogue()
    sales = query("demo", f"""
        with last as (select max(month) as m from product_sales)
        select s.location_id::text = %(id)s as mine, s.location_id::text as location_id, s.category, s.subcategory,
               sum(s.revenue)::float8 as revenue, sum(s.oos_days)::float8 as oos, count(*)::int as months
        from product_sales s join locations l using (location_id)
        where l.location_type = %(t)s and s.month > (select m from last) - interval '12 months'{w}
        group by 1, 2, 3, 4""", id=str(location_id), t=r.location_type, **p)
    trend = query("demo", """
        select month, category, sum(revenue)::float8 as revenue from product_sales where location_id = %(id)s
        group by 1, 2 order by 1""", id=str(location_id))
    price = query("demo", """select (avg(price_index))::float8 as p, count(*)::int as n from location_products
                             where location_id = %(id)s and dropped_on is null""", id=str(location_id))
    mine = sales[sales.mine]
    peers = sales[~sales.mine]
    n_peers = peers.location_id.nunique()
    if mine.empty:
        return Empty(f"{r['name']} has no sales in the last 12 months.")
    share = peers.groupby("subcategory").location_id.nunique() / max(n_peers, 1)
    common = set(share[share >= 0.5].index)
    sells = set(mine.subcategory)
    done = len(common & sells) / len(common) if common else 1.0
    # Mix: each category's share of revenue, this location against its peers' (all of them together).
    labels = dict(zip(cat.category, cat.category_label))
    mix = pd.DataFrame({"This location": mine.groupby("category").revenue.sum() / mine.revenue.sum(),
                        f"Your {PLURAL[r.location_type]}": peers.groupby("category").revenue.sum() / max(peers.revenue.sum(), 1)}
                       ).fillna(0).reset_index().rename(columns={"index": "category"})
    mix["category"] = mix.category.map(labels)
    # Gaps: lines most peers sell and it doesn't; what one of them typically takes, scaled to this location.
    per = peers.groupby(["location_id", "subcategory"], as_index=False).revenue.sum()
    per["share"] = per.revenue / per.location_id.map(peers.groupby("location_id").revenue.sum())
    typical = per.groupby("subcategory").share.median()
    gaps_ = pd.DataFrame({"subcategory": sorted(common - sells)})
    gaps_["could_take"] = gaps_.subcategory.map(typical).fillna(0) * mine.revenue.sum() / 12
    gaps_["peers"] = gaps_.subcategory.map(share).map(lambda x: f"{x:.0%} of peers")
    gaps_ = gaps_.merge(cat, on="subcategory").sort_values("could_take", ascending=False).head(8)
    monthly_total = trend.groupby("month").revenue.sum()
    yoy = change(monthly_total.iloc[-12:].sum(), monthly_total.iloc[-24:-12].sum()) if len(monthly_total) >= 24 else None
    figures = {"revenue": mine.revenue.sum(), "yoy": yoy, "spark": list(monthly_total),
               "lines": len(sells), "avail": 1 - mine.oos.sum() / (mine.months.sum() * 30),
               "price": price.p.iat[0] if len(price) else None}
    trend["month"] = pd.to_datetime(trend.month).dt.strftime("%Y-%m")
    trend = trend.merge(cat.drop_duplicates("category")[["category", "category_label"]], on="category")
    blocks = [
        Text(f"**{r['name']}** · a {r.location_type} in the {r.region}: it carries **{len(common & sells)} of the "
             f"{len(common)} lines** most of your {n_peers} other {PLURAL[r.location_type]} sell."
             if n_peers else f"**{r['name']}** · a {r.location_type} in the {r.region}.", span="full"),
        Kpi(figures, value=["revenue", "lines", "avail", "price"], delta=["yoy", None, None, None],
            spark=["spark", None, None, None], label=["Revenue, 12 months", "Lines sold", "On the shelf", "Price index"],
            caption=["vs the 12 before", None, "of days", "market = 100"],
            format=[MONEY, "int", "percent:1", "decimal:0"], span="full"),
        Chart({"range": round(done * 100)}, kind="gauge", value="range", format="int", max=100, height=190,
              title="Range against peers (%)", colors={"range": "#0284c7"}, span=1),
        Chart(mix, kind="radar", x="category", y=list(mix.columns[1:]), format="percent:0", height=230,
              title="Mix by category", colors={"This location": "#ea580c"}, span=1),
    ]
    if len(gaps_):
        blocks.append(List(gaps_, label="subcategory_label", subtitle="peers", value="could_take", bar=True,
                           color="colour", format=MONEY, title="Gaps: lines its peers sell (what it could take a month)",
                           emit={"subcategory": "subcategory"}, span="full", limit=8))
    blocks.append(Chart(trend, kind="bar", x="month", y="revenue", series="category", stack=True, format=MONEY,
                        height=220, title="Revenue by month", labels={"category": "category_label"},
                        colors=dict(zip(cat.category_label, cat.colour)), span="full"))
    return blocks
