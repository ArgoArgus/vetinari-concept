"""The product widgets (projects/widgets/demo/products/) and the Category Pulse dashboard, over the seed's own made-up data: each
query is answered from the seed's tables, worked out in pandas, so the widgets see data shaped like the real thing."""

import datetime as dt
import importlib.util
import json
import pathlib
import re
import sys

import pandas as pd
import pytest

from playground_helpers import widgets as w
from playground_helpers.widgets import _scope
from playground_helpers.widgets._widget import lookup

ROOT = pathlib.Path(__file__).parents[2]
WIDGETS = ROOT / "projects" / "widgets"
_spec = importlib.util.spec_from_file_location("demo_seed_p", ROOT / "charts/vetinari-demo/files/seed/demo_seed.py")
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)
END = dt.date(2026, 12, 14)
HARBOR = _scope.Scope(tenant="demo:harbor-foods", version="1",
                      grants={"region": ("north", "central"), "location_type": ("shop", "kiosk")})
PRODUCTS = {"demo-product-pulse", "demo-category-mix", "demo-category-trend", "demo-seasonality", "demo-category-flow",
            "demo-basket-network", "demo-range-map", "demo-top-movers", "demo-price-position",
            "demo-category-leaderboard", "demo-category-insights", "demo-location-range"}


@pytest.fixture(scope="module")
def data():
    locs = S.make_locations(5, 160)
    feats = S.make_features(5, locs, END)
    cats, lp, sales, aff = S.product_tables(5, locs, feats, S.sales_months(END, 24), END)
    sales = sales.assign(month=pd.to_datetime(sales.month))
    return {"locs": locs, "feats": feats, "cats": cats, "lp": lp, "sales": sales, "aff": aff}


@pytest.fixture(scope="module")
def found():
    return w.discover(WIDGETS, prefix="demo_p")


def narrow(df, p, loc_alias=True):
    """The scope and choices a query's params carry, applied to a frame with region, location_type, ... columns."""
    for col in ("region", "location_type"):
        if f"{col}s" in p:
            df = df[df[col].isin(p[f"{col}s"])]
        if p.get(f"want_{col}"):
            df = df[df[col] == p[f"want_{col}"]]
    for col in ("category", "subcategory"):
        for key in (f"want_{col}", f"sel_{col}"):
            if p.get(key) and col in df.columns:
                df = df[df[col] == p[key]]
    return df


class FakeQuery:
    def __init__(self, d):
        self.d, self.calls = d, []
        self.located = d["sales"].merge(d["locs"][["location_id", "region", "location_type"]], on="location_id")

    def __call__(self, target, sql, **p):
        sql = " ".join(sql.split())
        self.calls.append((sql, p))
        d, cats = self.d, self.d["cats"]
        last = d["sales"].month.max()
        if "from product_categories order by" in sql:
            return cats.sort_values(["category_label", "subcategory_label"])
        if "c.category as value" in sql:
            ok = narrow(d["lp"].merge(d["locs"], on="location_id"), p).category.unique()
            return (cats[cats.category.isin(ok)].groupby("category", as_index=False).category_label.min()
                    .set_axis(["value", "label"], axis=1))
        if "c.subcategory as value" in sql:
            ok = narrow(d["lp"].merge(d["locs"], on="location_id"), p).subcategory.unique()
            c = cats[cats.subcategory.isin(ok) & ((cats.category == p["cat"]) if p.get("cat") else True)]
            return c[["subcategory", "subcategory_label"]].set_axis(["value", "label"], axis=1)
        if "as id, region, location_type" in sql:
            return d["locs"][d["locs"].location_id.isin(p["ids"])][["location_id", "region", "location_type"]].rename(
                columns={"location_id": "id"})
        if "count(distinct s.location_id)" in sql:           # monthly()
            by = re.findall(r"[sl]\.(\w+)", re.search(r"select s\.month(.*?), sum\(s\.revenue\)", sql).group(1))
            df = narrow(self.located, p).assign(f=lambda x: 0.8 * x.oos_days / 30)
            df["lost"] = df.revenue * df.f / (1 - df.f)
            g = df.groupby(["month", *by], as_index=False).agg(
                revenue=("revenue", "sum"), units=("units", "sum"), oos_days=("oos_days", "sum"),
                lines=("revenue", "size"), locations=("location_id", "nunique"), lost=("lost", "sum"))
            return g.sort_values("month")
        if "left join tot" in sql:                           # per_location()
            n = p["n"]
            sel = narrow(self.located, {k: v for k, v in p.items() if k.startswith("sel_")})
            now = sel.month > last - pd.DateOffset(months=n)
            ly = (sel.month > last - pd.DateOffset(months=n + 12)) & (sel.month <= last - pd.DateOffset(months=12))
            s = pd.DataFrame({"revenue": sel[now].groupby("location_id").revenue.sum(),
                              "revenue_ly": sel[ly].groupby("location_id").revenue.sum(),
                              "oos": sel[now].groupby("location_id").oos_days.mean()})
            lp = narrow(d["lp"][d["lp"].dropped_on.isna()], {k: v for k, v in p.items() if k.startswith("sel_")})
            lpg = lp.groupby("location_id").agg(price_index=("price_index", "mean"), lines=("price_index", "size"))
            tot = self.located[self.located.month > last - pd.DateOffset(months=n)].groupby(
                "location_id").revenue.sum().rename("all_revenue")
            out = narrow(d["locs"], p).merge(d["feats"][["location_id", "size_sqm"]], on="location_id")
            out = out.join(s, on="location_id").join(lpg, on="location_id").join(tot, on="location_id")
            for c in ("revenue", "revenue_ly", "all_revenue"):
                out[c] = out[c].fillna(0) / n
            out["lines"] = out.lines.fillna(0).astype(int)
            return out[["location_id", "name", "location_type", "region", "lat", "lon", "size_sqm", "revenue",
                        "revenue_ly", "oos", "price_index", "lines", "all_revenue"]]
        if "from product_affinity a" in sql:
            a = narrow(d["aff"], p)
            return (a.assign(lb=a.lift * a.baskets).groupby(["subcategory_a", "subcategory_b"], as_index=False)
                    .agg(baskets=("baskets", "sum"), lb=("lb", "sum"))
                    .assign(lift=lambda x: x.lb / x.baskets).drop(columns="lb"))
        if "from locations l where l.location_id = %(id)s" in sql:
            return d["locs"][d["locs"].location_id == p["id"]][["name", "location_type", "region"]]
        if "as mine" in sql:
            df = narrow(self.located, p)
            df = df[(df.location_type == p["t"]) & (df.month > last - pd.DateOffset(months=12))]
            g = df.groupby(["location_id", "category", "subcategory"], as_index=False).agg(
                revenue=("revenue", "sum"), oos=("oos_days", "sum"), months=("revenue", "size"))
            return g.assign(mine=g.location_id == p["id"])
        if "from product_sales where location_id = %(id)s" in sql:
            df = d["sales"][d["sales"].location_id == p["id"]]
            return df.groupby(["month", "category"], as_index=False).revenue.sum()
        if "avg(price_index)" in sql:
            lp = d["lp"][(d["lp"].location_id == p["id"]) & d["lp"].dropped_on.isna()]
            return pd.DataFrame([{"p": lp.price_index.mean(), "n": len(lp)}])
        if "group by 1 order by 2 desc" in sql:              # the insights' prices by type
            lp = narrow(d["lp"].merge(d["locs"], on="location_id"), p)
            lp = lp[lp.dropped_on.isna()]
            return (lp.groupby("location_type", as_index=False).price_index.mean().rename(columns={"price_index": "price"})
                    .sort_values("price", ascending=False))
        if "l.name ilike" in sql:
            return narrow(d["locs"], p).assign(value=lambda x: x.location_id, label=lambda x: x.name)[["value", "label"]]
        raise AssertionError(f"unexpected query: {sql[:160]}")


@pytest.fixture
def fake(found, data, monkeypatch):
    q = FakeQuery(data)
    for mod in list(sys.modules.values()):
        if getattr(mod, "__name__", "").startswith("demo_p."):
            monkeypatch.setattr(mod, "query", q, raising=False)
    from playground_helpers import maps
    from types import SimpleNamespace
    monkeypatch.setattr(maps, "vector_tiles", lambda server, source, layer=None, **f: SimpleNamespace(
        url=f"https://tiles.test/{source}/{{z}}/{{x}}/{{y}}", layer=source, private=True, fields=["name"]))
    return q


def a_location(data, region="north", ltype="shop"):
    locs = data["locs"]
    mature = locs[(locs.region == region) & (locs.location_type == ltype) & (locs.opened_days_ago >= 10_000)]
    return mature.location_id.iat[0]


def test_twelve_tenant_safe_widgets_that_connect_without_problems(found):
    assert PRODUCTS <= set(found.widgets)
    assert not found.problems, found.problems          # the connection checks too: names mean one thing everywhere
    assert all(found.widgets[n].tenant for n in PRODUCTS)


def test_the_subcategory_lookup_follows_the_category_and_the_tenant(found, fake, data):
    spec = found.widgets["demo-product-pulse"]
    meta = {p["name"]: p for p in spec.describe()["params"]}
    assert meta["subcategory"]["lookup_params"] == ["category"]
    assert "lookup_params" not in meta["category"]
    every = {r["value"] for r in lookup(spec, "subcategory", "", 100)}
    drinks = {r["value"] for r in lookup(spec, "subcategory", "", 100, given={"category": "beverages"})}
    assert drinks and drinks < every
    assert drinks <= set(data["cats"][data["cats"].category == "beverages"].subcategory)
    assert {r["value"] for r in lookup(spec, "category", "", 100, scope=HARBOR)} >= {"groceries", "services"}
    assert "fuel" not in {r["value"] for r in lookup(spec, "category", "", 100, scope=HARBOR)}   # shops and kiosks
    with pytest.raises(Exception):
        lookup(spec, "subcategory", "", 10, given={"category": "Beverages!"})     # the category's pattern


@pytest.mark.parametrize("who", [None, HARBOR], ids=["team", "harbor"])
@pytest.mark.parametrize("chosen", [{}, {"category": "beverages"}, {"category": "beverages", "subcategory": "energy",
                                                                       "months": 3}],
                         ids=["everything", "category", "line"])
def test_every_widget_renders_for_every_choice(found, fake, data, who, chosen):
    kinds = {}
    for name in sorted(PRODUCTS):
        spec = found.widgets[name]
        prm = {k: v for k, v in chosen.items() if k in spec.params}
        if "location_id" in spec.params:
            prm["location_id"] = a_location(data)
        res = w.render(spec, prm, scope=who)
        assert not res.get("warnings"), (name, res.get("warnings"))
        kinds[name] = [(b["type"], b.get("kind")) for b in res["blocks"]]
        assert ("empty", None) not in kinds[name], (name, res["blocks"])
    assert kinds["demo-product-pulse"] == [("kpi", None)]
    # each card leads with its finding, a few words, then the chart
    assert kinds["demo-category-mix"][:2] == [("text", "finding"), ("chart", "treemap")]
    assert kinds["demo-category-flow"] == [("chart", "sankey")]
    assert kinds["demo-seasonality"][:2] == [("text", "finding"), ("chart", "heatmap")]
    assert ("chart", "graph") in kinds["demo-basket-network"]
    assert ("chart", "scatter") in kinds["demo-price-position"]
    assert kinds["demo-range-map"] == [("text", "finding"), ("map", None)]
    assert kinds["demo-category-insights"] == [("text", "finding"), ("list", None)]     # actions, ranked by rand
    assert ("chart", "gauge") in kinds["demo-location-range"] and ("chart", "radar") in kinds["demo-location-range"]
    if chosen.get("subcategory"):
        assert kinds["demo-category-trend"] == [("text", "finding"), ("chart", "line")]   # this year against last
    else:
        assert kinds["demo-category-trend"] == [("text", "finding"), ("chart", "area")]


def test_a_tenant_s_queries_keep_to_its_regions_and_types(found, fake, data):
    for name in sorted(PRODUCTS - {"demo-location-range"}):
        fake.calls.clear()
        w.render(found.widgets[name], {}, scope=HARBOR)
        sales = [p for sql, p in fake.calls if "product_sales" in sql or "product_affinity" in sql]
        assert sales and all(p.get("regions") == ["north", "central"] and p.get("location_types") == ["shop", "kiosk"]
                             for p in sales), name


def test_the_pulse_compares_with_the_same_months_a_year_before(found, fake, data):
    kpi = w.render(found.widgets["demo-product-pulse"], {"months": 6})["blocks"][0]
    revenue = kpi["items"][0]
    s = data["sales"]
    last = s.month.max()
    now = s[s.month > last - pd.DateOffset(months=6)].revenue.sum()
    before = s[(s.month > last - pd.DateOffset(months=18)) & (s.month <= last - pd.DateOffset(months=12))].revenue.sum()
    assert revenue["value"] == pytest.approx(now)
    assert revenue["delta"] == pytest.approx(now / before - 1)
    assert len(revenue["spark"]) == 24 and revenue["good"] == "up"
    assert kpi["items"][-1]["good"] == "down"              # stock-out losses: a rise is bad news


def test_clicks_select_ids_while_people_read_names(found, fake):
    mix = w.render(found.widgets["demo-category-mix"], {})["blocks"][1]
    assert mix["path"] == ["category", "subcategory"] and mix["labels"]["subcategory"] == "subcategory_label"
    assert mix["emit"] == {"category": "category", "subcategory": "subcategory"}
    trend = w.render(found.widgets["demo-category-trend"], {})["blocks"][1]
    assert trend["series_keys"]["Groceries"] == "groceries" and "Groceries" in trend["y"]
    flow = w.render(found.widgets["demo-category-flow"], {})["blocks"][0]
    regions = [r for r in flow["nodes"]["rows"] if r[2]]                       # node, label, region, ...
    assert regions and all(r[0] == r[2] and r[3] is None and r[4] is None for r in regions)


def test_the_flow_reads_only_the_levels_it_draws(found, fake):
    """Every region, type and line by month is more than a widget may read for staff (all regions): the flow asks
    for categories, or a chosen category's lines, not both."""
    def flow_sql(params):
        fake.calls.clear()
        out = w.render(found.widgets["demo-category-flow"], params)["blocks"][0]
        sql = next(s for s, _ in fake.calls if "product_sales" in s)
        return out, sql
    out, sql = flow_sql({})
    assert out["kind"] == "sankey" and "s.category" in sql and "s.subcategory" not in sql
    out, sql = flow_sql({"category": "groceries"})
    assert out["kind"] == "sankey" and "s.subcategory" in sql and "s.category," not in sql
    assert any(r[5] for r in out["nodes"]["rows"])        # its lines are nodes (node, label, ..., subcategory)


def test_the_gaps_are_locations_whose_peers_mostly_sell_it(found, fake):
    blocks = w.render(found.widgets["demo-range-map"], {"subcategory": "airtime", "category": "services",
                                                        "show": "gaps"})["blocks"]
    assert blocks[0]["kind"] == "finding" and "could add Airtime" in blocks[0]["markdown"]
    statuses = {f["properties"]["color"] for f in blocks[1]["points"]["features"]}
    assert "Sells it" in statuses and statuses <= {"Sells it", "Gap: most peers sell it", "Rarely sold by its kind"}
    assert blocks[1]["size_by"] == "size" and blocks[1]["colors"]["Sells it"] == "#0284c7"
    nothing = w.render(found.widgets["demo-range-map"], {"show": "gaps"})["blocks"]
    assert nothing[0]["type"] == "empty"


def test_the_category_pulse_dashboard_wires_up(found):
    sys.path.insert(0, str(ROOT / "platform" / "widgets-server"))
    from playground_widgets_server import dashboards as D

    d = json.loads((ROOT / "demo" / "dashboards" / "demo-category-pulse.json").read_text())
    metas = {n: s.describe() for n, s in found.widgets.items()}
    assert D.problems(d, metas) == []
    filters = {f["id"]: f for f in D.filter_values(d, metas)}
    assert filters["subcategory"]["depends"] == {"category": "category"}
    assert filters["category"]["lookup"]["param"] == "category" and filters["months"]["values"] == ["3", "6", "12"]


def test_what_stands_out_is_actions_ranked_by_what_they_are_worth(found, fake):
    blocks = w.render(found.widgets["demo-category-insights"], {})["blocks"]
    assert blocks[0]["kind"] == "finding" and "a month" in blocks[0]["markdown"]
    items = blocks[1]["items"]
    values = [i["value"] for i in items]
    assert items and values == sorted(values, reverse=True) and len(items) <= 6
    assert all(i["params"]["subcategory"] for i in items)          # a click looks at that line across the page
    assert any(i["label"].startswith("Add ") for i in items)
    assert sum(i["label"].startswith("Add ") for i in items) <= 3      # not all one kind
