import datetime as dt
import decimal
import re
import pandas as pd
import pytest

import playground_helpers as ph
from playground_helpers import widgets as w
from playground_helpers.widgets import _query
from playground_helpers.widgets._blocks import plain


# --- params -------------------------------------------------------------------------

def test_param_coercion():
    assert w.Param(int, example=1).coerce("17") == 17
    assert w.Param(float, example=1).coerce("2.5") == 2.5
    assert w.Param(bool, example=True).coerce("yes") is True
    assert w.Param(dt.date, example="2026-01-01").coerce("2026-10-31") == dt.date(2026, 10, 31)
    gid = "0c8a2f4e-5b1d-4c3a-9e7f-1a2b3c4d5e6f"
    assert w.Param("uuid", example=gid).coerce(gid.upper()) == gid
    with pytest.raises(w.ParamError, match="valid uuid"):
        w.Param("uuid", example=gid).coerce("17")
    with pytest.raises(w.ParamError, match="whole number"):
        w.Param(int, example=1).coerce(1.5)
    with pytest.raises(w.ParamError, match="not one of"):
        w.Param(int, example=1, choices=[1, 3, 7]).coerce("5")


def test_default_makes_a_param_optional_and_is_its_example():
    p = w.Param(int, default=7, choices=[1, 7])
    assert p.required is False and p.example == 7
    assert p.describe("days")["attribute"] == "days"


@w.widget(title="T", params={"site_id": w.Param(int, example=3), "days": w.Param(int, default=7)})
def demo(site_id, days):
    return [w.Kpi({"n": site_id * days}, value="n")]


def test_render_checks_params_and_accepts_attribute_names():
    out = w.render(demo.__widget__, {"site-id": "2"})
    assert out["widget"] == "demo" and out["params"] == {"site_id": 2, "days": 7}
    assert out["blocks"][0]["items"][0]["value"] == 14
    with pytest.raises(w.ParamError, match="missing parameter: site_id"):
        w.render(demo.__widget__, {})
    with pytest.raises(w.ParamError, match="unknown parameter"):
        w.render(demo.__widget__, {"site_id": 1, "region": "x"})


def test_widget_declaration_is_checked():
    with pytest.raises(TypeError, match="need a Param"):
        @w.widget(title="x")
        def no_params(site_id):
            return []
    with pytest.raises(TypeError, match="need an example"):
        @w.widget(title="x", params={"site_id": w.Param(int)})
        def no_example(site_id):
            return []
    with pytest.raises(TypeError, match="reserved"):
        @w.widget(title="x", params={"name": w.Param(str, example="a")})
        def reserved(name):
            return []
    with pytest.raises(ValueError, match="widget name"):
        @w.widget(title="x", name="Bad Name")
        def bad():
            return []


# --- blocks ---------------------------------------------------------------------------

@pytest.fixture
def no_basemap(monkeypatch):
    from playground_helpers import maps

    monkeypatch.setattr(maps, "basemap", lambda style="light", provider=None:
                        maps.Basemap("carto", [f"https://tiles/{style}/{{z}}/{{x}}/{{y}}.png"], "© test"))


def test_plain_values():
    assert plain(decimal.Decimal("1.5")) == 1.5
    assert plain(float("nan")) is None
    assert plain(dt.date(2026, 1, 2)) == "2026-01-02"
    assert plain(pd.Timestamp("2026-01-02 03:04")) == "2026-01-02T03:04:00"
    assert plain(pd.NA) is None
    import numpy as np

    assert plain(np.int64(3)) == 3 and isinstance(plain(np.int64(3)), int)


def test_chart_pivots_long_data():
    df = pd.DataFrame({"day": ["d1", "d1", "d2"], "state": ["moving", "stopped", "moving"], "n": [1, 2, 3]})
    b = w.Chart(df, kind="bar", x="day", y="n", series="state", stack=True).to_json([])
    assert b["y"] == ["moving", "stopped"]
    assert b["data"]["rows"][0] == ["d1", 1, 2]
    assert b["data"]["rows"][1] == ["d2", 3, None]       # no stopped on d2


def test_chart_needs_its_columns():
    with pytest.raises(w.WidgetError, match="'nope'"):
        w.Chart(pd.DataFrame({"a": [1]}), x="a", y="nope").to_json([])


def test_table_caps_rows_and_warns():
    warnings = []
    b = w.Table(pd.DataFrame({"a": range(1500)}), columns={"a": "A"}).to_json(warnings)
    assert len(b["rows"]) == 1000 and b["columns"][0]["label"] == "A" and warnings


def test_map_points_and_basemap(no_basemap):
    df = pd.DataFrame({"name": ["x"], "lat": [-33.9], "lng": [18.4], "region": ["West"]})
    b = w.Map(df, label="name", color="region", popup=["region"]).to_json([])
    f = b["points"]["features"][0]
    assert f["geometry"]["coordinates"] == [18.4, -33.9] and f["properties"]["label"] == "x"
    assert b["basemap"]["dark"]["tiles"][0].startswith("https://tiles/dark")


def test_kpi_list_text_and_layout():
    row = {"events": 10, "devices": 4, "period": "1-7 Oct"}
    k = w.Kpi(row, value=["events", "devices"], caption="period").to_json([])
    assert [i["value"] for i in k["items"]] == [10, 4] and k["items"][0]["caption"] == "1-7 Oct"
    assert w.Kpi(42, label="Answer").to_json([])["items"][0] == {"label": "Answer", "value": 42,
                                                                   "caption": None, "format": None}
    items = w.List([{"name": "a", "n": 1}], label="name", value="n").to_json([])["items"]
    assert items == [{"label": "a", "subtitle": None, "value": 1, "badge": None}]
    blocks, cols = w._blocks.blocks_json(w.Layout([w.Text("**hi**")], columns=1), 2, [])
    assert cols == 1 and blocks[0]["span"] == "full"
    with pytest.raises(w.WidgetError, match="not a block"):
        w._blocks.blocks_json(["text"], 2, [])


def test_carousel_keeps_https_images_and_lists_their_hosts():
    photos = pd.DataFrame({"url": ["https://img.example/a.png", "/storage/emulated/0/b.png", None,
                                   "https://cdn.example/c.png"],
                           "what": ["Exterior", "Interior", "Shelf", "Menu"], "id": [1, 2, 3, 4]})

    @w.widget(title="p", params={"p": w.Param(int, example=1)})
    def photos_widget(p):
        return w.Carousel(photos, src="url", caption="what", emit={"photo_id": "id"}, title="Photos")

    out = w.render(photos_widget.__widget__, {"p": 1})
    c = out["blocks"][0]
    assert c["type"] == "carousel" and c["span"] == "full" and c["fit"] == "cover"
    assert c["items"] == [{"src": "https://img.example/a.png", "caption": "Exterior", "params": {"photo_id": 1}},
                          {"src": "https://cdn.example/c.png", "caption": "Menu", "params": {"photo_id": 4}}]
    assert out["image_hosts"] == ["https://cdn.example", "https://img.example"]
    assert any("left out 2 image(s)" in x for x in out["warnings"])
    assert w.Carousel(pd.DataFrame({"src": []})).to_json([])["items"] == []
    with pytest.raises(w.WidgetError, match="fit"):
        w.Carousel(photos, src="url", fit="stretch").to_json([])


# --- query --------------------------------------------------------------------------------

def test_duckdb_placeholders_skip_quoted_text():
    sql = "select '%(not)s' a, %(x)s b, 100 %% 7 c from t where s like 'x%%'"
    assert _query._duck_sql(sql) == "select '%(not)s' a, $x b, 100 % 7 c from t where s like 'x%%'"


def test_duckdb_query_binds_and_caps(monkeypatch, notebook):
    import duckdb

    con = duckdb.connect()
    monkeypatch.setattr(_query, "_duckdb_connection", lambda stores: con)
    df = w.query("duckdb", "select * from range(%(n)s) t(i) where i %% 2 = 0", n=10)
    assert list(df["i"]) == [0, 2, 4, 6, 8]
    with pytest.raises(w.WidgetDataTooLarge):
        w.query("duckdb", "select * from range(50)", max_rows=10)


def test_notebook_duckdb_reads_only_what_the_server_can(monkeypatch, notebook):
    monkeypatch.setattr(_query, "_duckdb_connection", lambda stores: pytest.fail("must not connect"))
    with pytest.raises(w.WidgetError, match="user-jaco"):
        w.query("duckdb", "select * from 's3://user-jaco/x.parquet'")


def test_unknown_source_is_unavailable(monkeypatch, notebook):
    def boom(name):
        raise ph.PlaygroundError(f"Unknown source {name!r}")

    monkeypatch.setattr(_query, "source_creds", boom)
    with pytest.raises(w.SourceUnavailable) as e:
        w.query("transit", "select 1")
    assert e.value.source == "transit" and e.value.status == 503


# --- discovery and run -------------------------------------------------------------------

GOOD = '''
from playground_helpers.widgets import widget, Param, Kpi, query

def picks(q, limit):
    return [(1, "one"), (2, "two")][:limit]

@widget(title="Good", params={"n": Param(int, example=2, lookup=picks)})
def good(n):
    return Kpi(n, label="N")
'''


def test_discover_reports_problems_without_crashing(tmp_path):
    (tmp_path / "good.py").write_text(GOOD)
    (tmp_path / "dupe.py").write_text(GOOD)
    (tmp_path / "broken.py").write_text("def x(:\n")
    (tmp_path / "_private.py").write_text("raise SystemExit")
    found = w.discover(tmp_path, prefix="t1")
    assert list(found.widgets) == ["good"]
    errors = {p["file"]: p["error"] for p in found.problems}
    assert "duplicate widget name" in errors["good.py"] or "duplicate widget name" in errors["dupe.py"]
    assert errors["broken.py"].startswith("SyntaxError")
    assert w.lookup(found.widgets["good"], "n", "", 1) == [{"value": 1, "label": "one"}]


def _folders(root):
    """widgets/ with a group of widget files in subfolders and the helpers they import."""
    (root / "sales" / "regions").mkdir(parents=True)
    (root / "_common.py").write_text("REGIONS = ('north', 'south')\n")
    (root / "sales" / "_sales.py").write_text("from .._common import REGIONS\n\ndef total(n):\n    return n * len(REGIONS)\n")
    (root / "sales" / "totals.py").write_text(
        "from playground_helpers.widgets import Kpi, Param, widget\nfrom ._sales import total\n\n"
        "@widget(title='Totals', params={'n': Param(int, example=2)})\ndef sales_totals(n):\n    return Kpi(total(n), label='T')\n")
    (root / "sales" / "regions" / "by_region.py").write_text(
        "from playground_helpers.widgets import Kpi, widget\nfrom .._sales import total\nfrom ..._common import REGIONS\n\n"
        "@widget(title='By region')\ndef sales_by_region():\n    return Kpi(total(1) + len(REGIONS), label='R')\n")
    (root / "_drafts").mkdir()
    (root / "_drafts" / "half.py").write_text("raise SystemExit")      # a folder starting with _: not widgets
    return root


def test_widgets_live_in_folders_and_import_their_helpers(tmp_path):
    root = _folders(tmp_path / "widgets")
    found = w.discover(root, prefix="t_folders")
    assert set(found.widgets) == {"sales-totals", "sales-by-region"} and not found.problems
    assert found.widgets["sales-totals"].module == "sales/totals.py"
    assert found.widgets["sales-by-region"].module == "sales/regions/by_region.py"
    assert w.render(found.widgets["sales-totals"], {"n": 3})["blocks"][0]["items"][0]["value"] == 6
    assert w.render(found.widgets["sales-by-region"], {})["blocks"][0]["items"][0]["value"] == 4
    # an edited helper is read again by the next discovery
    (root / "_common.py").write_text("REGIONS = ('north', 'south', 'east')\n")
    again = w.discover(root, prefix="t_folders")
    assert w.render(again.widgets["sales-totals"], {"n": 3})["blocks"][0]["items"][0]["value"] == 9


def test_run_takes_a_file_in_a_folder(tmp_path, notebook, capsys):
    root = _folders(tmp_path / "widgets")
    assert w.run(str(root / "sales" / "regions" / "by_region.py"), quiet=True).blocks[0]["items"][0]["value"] == 4
    (root / "sales" / "_sales.py").write_text("from .._common import REGIONS\n\ndef total(n):\n    return 100 * n\n")
    assert w.run(str(root / "sales" / "totals.py"), quiet=True).blocks[0]["items"][0]["value"] == 200


def test_run_uses_examples(tmp_path, notebook, capsys):
    path = tmp_path / "good.py"
    path.write_text(GOOD)
    result = w.run(str(path), lookups=True)
    assert result.blocks[0]["items"][0]["value"] == 2
    assert result.lookups["n"][0]["label"] == "one"
    out = capsys.readouterr().out
    assert "good:" in out and "tested as jaco" in out
    assert "pg-widget" in result._repr_html_()


# --- vector tiles ----------------------------------------------------------------------------

TILES = {"servers": {"tiles": {"url": "https://tiles.example", "sources": {
    "sites": {"layers": ["sites"], "fields": ["id", "name"]},
    "sites_heatmap": {"layers": ["sites_heat"], "fields": ["count"]}}},
    # a private server (add-tiles --upstream): no address outside the cluster
    "inside": {"url": "", "upstream": "http://inside.vetinari.svc:3000", "private": True, "sources": {
        "spots": {"layers": ["spots"], "fields": ["id", "region"]}}}}}


@pytest.fixture
def tile_server(notebook, requests_mock):
    from .conftest import BAO

    requests_mock.get(f"{BAO}/v1/kv/data/playground/public/tiles", json={"data": {"data": TILES}})
    requests_mock.get(f"{BAO}/v1/kv/data/playground/public/mapbox", status_code=404)
    return notebook


def test_vector_tiles_urls_and_plotly(tile_server):
    t = ph.vector_tiles("tiles", "sites", region="west", kind=None)
    assert t.url == "https://tiles.example/sites/{z}/{x}/{y}?region=west"
    assert t.layer == "sites"
    assert t.plotly_layer()["sourcelayer"] == "sites"
    with pytest.raises(ph.PlaygroundError, match="has no source"):
        ph.vector_tiles("tiles", "nope")


def test_map_overlays_and_tile_hosts(tile_server):
    @w.widget(title="m", params={"p": w.Param(str, example="north")})
    def tiles_map(p):
        return w.Map(overlays=[w.Tiles("tiles", "sites_heatmap", kind="heatmap", weight="count",
                                       filters={"region": p}),
                               w.Tiles("tiles", "sites", minzoom=14, popup=["name"])],
                     center=(28.1, -26.1), zoom=8)

    out = w.render(tiles_map.__widget__, {"p": "north"})
    m = out["blocks"][0]
    assert [o["layer"] for o in m["overlays"]] == ["sites_heat", "sites"]
    assert m["overlays"][0]["tiles"][0].endswith("?region=north") and m["center"] == [28.1, -26.1]
    assert out["tile_hosts"] == ["https://tiles.example"]


def test_a_private_server_s_tiles_always_come_through_the_widget_server(tile_server):
    from playground_helpers.widgets import _scope

    vt = ph.vector_tiles("inside", "spots", region="north")
    assert vt.private and vt.url.endswith("/api/v1/tiles/inside/spots/{z}/{x}/{y}?region=north")
    assert vt.url.startswith("https://widgets.") and "inside.vetinari.svc" not in vt.url

    @w.widget(title="spots", name="spots-map", tenant=True, params={})
    def spots_map():
        return w.Map(overlays=[w.Tiles("inside", "spots", filters={"region": "north"})], center=(28.1, -26.1), zoom=8)

    for scope in (None, _scope.Scope(tenant="t1", grants={"region": ("north",)})):
        o = w.render(spots_map.__widget__, {}, scope=scope)["blocks"][0]["overlays"][0]
        url = o["tiles"][0]
        assert "/api/v1/tiles/inside/spots/{z}/{x}/{y}?region=north&w=spots-map" in url and o["private"]
        assert "inside.vetinari.svc" not in url


def test_unknown_tile_server_is_unavailable(tile_server):
    with pytest.raises(w.SourceUnavailable) as e:
        w.Map(overlays=[w.Tiles("elsewhere", "x")]).to_json([])
    assert e.value.source == "elsewhere"


# --- classification --------------------------------------------------------------------------

def test_classification_is_described_and_checked():
    @w.widget(title="c", category="Stations", kind="picker", tags=["map"], emits=["station_id"],
              params={"n": w.Param(int, example=1)})
    def classified(n):
        return w.List([{"id": "x", "name": "y"}], label="name", emit={"station_id": "id"})

    d = classified.__widget__.describe()
    assert (d["category"], d["kind"], d["tags"], d["emits"]) == ("Stations", "picker", ["map"], ["station_id"])
    assert w.render(classified.__widget__, {"n": 1})["warnings"] == []
    assert w.CATEGORIES == {} and set(w.KINDS) == {"picker", "detail", "summary"}
    with pytest.raises(ValueError, match="kind must be"):
        @w.widget(title="x", kind="gadget")
        def bad_kind():
            return []
    with pytest.raises(ValueError, match="tags"):
        @w.widget(title="x", tags=["Not A Tag"])
        def bad_tag():
            return []


def test_undeclared_emits_are_a_warning():
    @w.widget(title="u", params={"n": w.Param(int, example=1)})
    def undeclared(n):
        return w.List([{"id": 1, "name": "a"}], label="name", emit={"site_id": "id"})

    assert any("emits site_id" in x for x in w.render(undeclared.__widget__, {"n": 1})["warnings"])


def test_parameters_must_be_settable_as_attributes():
    for bad in ("title", "follow", "header", "data_source", "aria_label", "online"):
        with pytest.raises(TypeError, match="can't be set from a host page"):
            w.widget(title="x", name="bad-" + bad.replace("_", "-"),
                     params={bad: w.Param(str, required=False)})(lambda **kw: w.Text("x"))
    # only on<event> names are taken: a dashed parameter that starts with "on" is fine
    w.widget(title="x", name="fine-only-open", params={"only_open": w.Param(bool, default=False)})(
        lambda only_open=False: w.Text("x"))


def test_host_attributes_match_the_embed_script():
    import re
    from pathlib import Path
    from playground_helpers.widgets._widget import HOST_ATTRIBUTES

    js = Path(__file__).resolve().parents[3] / "platform/widgets-server/web/src/embed/widget/attributes.ts"
    if not js.exists():
        pytest.skip("attributes.ts isn't next to the helpers (not in the platform repository)")
    listed = re.search(r"const RESERVED = new Set\(\[(.*?)\]\);", js.read_text(), re.S).group(1)
    assert set(re.findall(r'"([a-z-]+)"', listed)) == HOST_ATTRIBUTES



def _ts_fields(file: str, name: str) -> set[str]:
    """The fields a TypeScript interface of the widget server's front end declares (with BlockBase's for a block)."""
    from pathlib import Path

    ts = Path(__file__).resolve().parents[3] / "platform/widgets-server/web/src" / file
    if not ts.exists():
        pytest.skip(f"{file} isn't next to the helpers (not in the platform repository)")
    text = ts.read_text()
    m = re.search(rf"interface {name}\b([^{{]*)\{{(.*?)\n\}}", text, re.S)
    fields = set(re.findall(r"^\s+([a-z_]+)\??:", m.group(2), re.M))
    if "BlockBase" in m.group(1):
        fields |= _ts_fields(file, "BlockBase")
    return fields


def test_the_front_end_types_know_every_field_sent(no_basemap, tile_server):
    """What the blocks and the gallery API send is declared in the front end's types (embed/types.ts,
    gallery-api.ts): a field added here is added there."""
    def sent(name, *dicts):
        missing = set().union(*(d.keys() for d in dicts)) - _ts_fields(*name)
        assert not missing, f"{name[1]} in {name[0]} doesn't declare {sorted(missing)}"

    df = pd.DataFrame({"day": ["a", "b"], "state": ["x", "y"], "state_name": ["X", "Y"], "n": [1, 2], "m": [3, 4]})
    sent(("embed/types.ts", "ChartBlock"),
         w.Chart(df, kind="bar", x="day", y="n", series="state", labels={"state": "state_name"}).to_json([]),
         w.Chart(df, kind="scatter", x="n", y="m", size="m", label="day").to_json([]),
         w.Chart(df, kind="treemap", path=["state", "day"], value="n").to_json([]),
         w.Chart(df, kind="sankey", source="day", target="state", value="n",
                 nodes=pd.DataFrame({"id": ["a", "b", "x", "y"], "g": [1, 1, 2, 2]}), node="id", group="g").to_json([]),
         w.Chart(df, kind="heatmap", x="day", y="state", value="n").to_json([]),
         w.Chart(df, kind="gauge", value="n").to_json([]))
    places = pd.DataFrame({"name": ["x"], "lat": [-33.9], "lng": [18.4], "visits": [5]})
    m = w.Map(places, label="name", size="visits", shade="visits", popup=["name"], emit={"place": "name"},
              overlays=[w.Tiles("tiles", "sites", minzoom=14, popup=["name"])]).to_json([])
    sent(("embed/types.ts", "MapBlock"), m)
    sent(("embed/types.ts", "Overlay"), *m["overlays"])

    @w.widget(title="t", params={"region": w.Param(str, choices={"n": "North"}, example="n", scope="region")})
    def typed(region):
        return w.Text("x")

    described = typed.__widget__.describe()
    sent(("gallery-api.ts", "WidgetMeta"), described)
    sent(("gallery-api.ts", "ParamMeta"), *described["params"])


def test_hexagon_tiles(tile_server):
    hexes = w.Tiles("tiles", "sites_heatmap", kind="hexagons", weight="count").to_json()
    assert hexes["kind"] == "hexagons" and hexes["weight"] == "count"
    with pytest.raises(w.WidgetError, match="kind must be one of"):
        w.Tiles("tiles", "sites_heatmap", kind="hexes").to_json()


def test_empty_renders_are_marked_so_hosts_can_hide_them():
    from playground_helpers.widgets._widget import empty_state
    t = lambda rows: w.Table(pd.DataFrame({"a": rows})).to_json([])
    assert empty_state([w.Empty("No stations here").to_json([])]) == "No stations here"
    assert empty_state([t([])]) == "Nothing to show."                 # data blocks, all without rows
    assert empty_state([]) == "Nothing to show."
    assert empty_state([t([1])]) is None
    assert empty_state([t([]), w.Text("context").to_json([])]) is None   # text says something: not empty

    @w.widget(title="e", name="empty-one", params={})
    def nothing():
        return w.Empty("No stations in this area")

    out = w.render(nothing.__widget__, {})
    assert out["empty"] is True and out["empty_message"] == "No stations in this area"
    assert "empty" not in w.render(w.widget(title="t", name="full-one", params={})(lambda: w.Text("x")).__widget__, {})


def test_run_warns_when_a_render_outlasts_its_timeout(monkeypatch):
    import time as _time
    from playground_helpers.widgets import _run

    @w.widget(title="slow", name="slow-one", timeout=1, params={})
    def slow():
        _time.sleep(1.1)
        return w.Text("done")

    result = _run.run(slow, quiet=True)
    assert any("longer than its timeout of 1 s" in m for m in result.warnings)


# --- the richer blocks: hierarchies, flows, cells, gauges; deltas and sparklines; bars; bubbles and shading ---

SALES = pd.DataFrame({"cat": ["food", "food", "drink"], "sub": ["bread", "milk", "cola"],
                      "cat_label": ["Food", "Food", "Drinks"], "sub_label": ["Bread", "Milk", "Cola"],
                      "rand": [10.0, 5.0, 7.0]})


def test_a_treemap_takes_a_path_and_shows_labels_while_clicks_select_ids():
    b = w.Chart(SALES, kind="treemap", path=["cat", "sub"], value="rand", labels={"cat": "cat_label", "sub": "sub_label"},
                colors={"food": "#2f7d5b"}, emit={"category": "cat", "subcategory": "sub"}).to_json([])
    assert b["path"] == ["cat", "sub"] and b["value"] == "rand" and b["colors"] == {"food": "#2f7d5b"}
    assert b["data"]["columns"] == ["cat", "sub", "rand", "cat_label", "sub_label"]
    with pytest.raises(w.WidgetError, match="path="):
        w.Chart(SALES, kind="sunburst", value="rand").to_json([])
    with pytest.raises(w.WidgetError, match="must be one of the chart's columns"):
        w.Chart(SALES, kind="treemap", path=["cat"], value="rand", emit={"x": "sub"}).to_json([])


def test_flows_and_networks_take_links_and_their_nodes():
    links = pd.DataFrame({"a": ["north", "shop"], "b": ["shop", "food"], "rand": [5, 3]})
    nodes = pd.DataFrame({"node": ["north", "shop", "food"], "label": ["North", "Shops", "Food"],
                          "region": ["north", None, None], "category": [None, None, "food"]})
    b = w.Chart(links, kind="sankey", source="a", target="b", value="rand", nodes=nodes, node="node",
                labels={"node": "label"}, emit={"region": "region", "category": "category"}).to_json([])
    assert b["nodes"]["columns"] == ["node", "label", "region", "category"] and b["source"] == "a"
    with pytest.raises(w.WidgetError, match="source=, target= and value="):
        w.Chart(links, kind="graph", source="a", value="rand").to_json([])


def test_heatmap_gauge_and_series_labels():
    cells = pd.DataFrame({"m": ["Jan", "Feb"], "sub": ["cola", "cola"], "v": [0.2, -0.1]})
    b = w.Chart(cells, kind="heatmap", x="m", y="sub", value="v", colors={"low": "#00f", "high": "#f00"}).to_json([])
    assert b["cells"] == {"x": "m", "y": "sub", "value": "v"}
    with pytest.raises(w.WidgetError, match="heatmap needs"):
        w.Chart(cells, kind="heatmap", x="m", value="v").to_json([])
    g = w.Chart({"done": 72}, kind="gauge", value="done", max=100).to_json([])
    assert g["data"]["rows"] == [[72]] and g["max"] == 100.0
    long = pd.DataFrame({"month": ["m1", "m1"], "cat": ["food", "drink"], "label": ["Food", "Drinks"], "rand": [1, 2]})
    s = w.Chart(long, kind="area", x="month", y="rand", series="cat", labels={"cat": "label"}, stack=True,
                emit={"category": "cat"}).to_json([])
    assert s["y"] == ["Food", "Drinks"] and s["series_keys"] == {"Food": "food", "Drinks": "drink"}


def test_a_bubble_scatter_carries_its_size_label_and_what_it_emits():
    df = pd.DataFrame({"price": [98.0, 110.0], "per_m2": [40.0, 25.0], "rand": [100, 50], "name": ["A", "B"],
                       "id": ["a", "b"]})
    b = w.Chart(df, kind="scatter", x="price", y="per_m2", size="rand", label="name", emit={"location_id": "id"}).to_json([])
    assert b["data"]["columns"] == ["price", "per_m2", "rand", "name", "id"] and b["size"] == "rand"


def test_kpi_deltas_and_sparklines():
    k = w.Kpi({"rand": 120, "d": 0.2, "trend": [1, 2, 3], "lost": 9, "dl": 0.1}, value=["rand", "lost"],
              delta=["d", "dl"], spark=["trend", None], good=["up", "down"]).to_json([])
    a, b = k["items"]
    assert a["delta"] == 0.2 and a["delta_format"] == "percent:1" and a["spark"] == [1, 2, 3] and a["good"] == "up"
    assert b["good"] == "down" and "spark" not in b
    with pytest.raises(w.WidgetError, match="'up' or 'down'"):
        w.Kpi({"a": 1, "d": 1}, value="a", delta="d", good="sideways").to_json([])


def test_list_bars_colours_and_tones():
    df = pd.DataFrame({"name": ["a", "b"], "n": [10, 5], "c": ["#2f7d5b", "red; x"], "t": ["good", "meh"]})
    b = w.List(df, label="name", value="n", bar=True, color="c", tone="t").to_json([])
    assert b["bar"] is True
    assert b["items"][0]["color"] == "#2f7d5b" and b["items"][1]["color"] is None       # only real colours
    assert b["items"][0]["tone"] == "good" and b["items"][1]["tone"] is None
    with pytest.raises(w.WidgetError, match="needs value="):
        w.List(df, label="name", bar=True).to_json([])


def test_map_bubbles_shading_and_fixed_colours(no_basemap):
    df = pd.DataFrame({"lat": [-25.8, -25.9, -25.85], "lon": [28.1, 28.2, 28.15], "rand": [100, 25, None],
                       "growth": [0.2, -0.1, 0.0], "kind": ["shop", "kiosk", "shop"]})
    b = w.Map(df, size="rand", shade="growth", colors={"shop": "#2f7d5b", "bad": "not a colour"}).to_json([])
    p = [f["properties"] for f in b["points"]["features"]]
    assert [x["r"] for x in p] == [1.0, 0.5, 0]                           # by area: sqrt(25/100)
    assert [round(x["s"], 2) for x in p] == [1.0, 0.0, 0.33]
    assert b["size_range"] == [25.0, 100.0] and b["shade_range"] == [-0.1, 0.2] and b["colors"] == {"shop": "#2f7d5b"}
    assert b["colored"] is False                                           # shading wins over colour


def test_a_lookup_may_take_the_widget_s_other_parameters():
    from playground_helpers.widgets import Param, widget
    from playground_helpers.widgets._widget import lookup

    seen = []

    def subs(q, limit, category=None):
        seen.append(category)
        return [("cola", "Cola")] if category == "drink" else [("cola", "Cola"), ("bread", "Bread")]

    @widget(title="Subs", params={"category": Param(str, required=False, choices=["drink", "food"]),
                                  "sub": Param(str, required=False, lookup=subs)})
    def subs_widget(category=None, sub=None):
        return w.Text("x")

    spec = subs_widget.__widget__
    assert spec.describe()["params"][1]["lookup_params"] == ["category"]
    assert len(lookup(spec, "sub", "", 10)) == 2 and len(lookup(spec, "sub", "", 10, given={"category": "drink"})) == 1
    assert seen == [None, "drink"]
    with pytest.raises(w.ParamError):
        lookup(spec, "sub", "", 10, given={"category": "cake"})            # checked like the parameter itself
    with pytest.raises(TypeError, match="aren't other parameters"):
        @widget(title="Bad", params={"sub": Param(str, required=False, lookup=subs)})
        def bad(sub=None):
            return w.Text("x")


def test_choices_with_labels_keep_the_values_and_describe_the_labels():
    from playground_helpers.widgets import Param
    p = Param(int, required=False, default=7, choices={1: "Last day", 7: "Last 7 days"})
    assert p.choices == [1, 7] and p.coerce("7") == 7
    d = p.describe("days")
    assert d["choices"] == [1, 7] and d["choice_labels"] == {"1": "Last day", "7": "Last 7 days"}
    assert "choice_labels" not in Param(str, required=False, choices=["a", "b"]).describe("x")


def test_a_map_names_its_data_and_can_focus_on_a_selection():
    from playground_helpers.widgets import Map
    out = Map([{"lat": -25.8, "lon": 28.2}], name="Your locations", focus=(28.1, -25.9, 28.3, -25.7)).to_json([])
    assert out["name"] == "Your locations" and out["focus"] == [[28.1, -25.9], [28.3, -25.7]]
    assert Map([{"lat": -25.8, "lon": 28.2}]).to_json([])["focus"] is None


# --- save_widget: a widget prototyped in a notebook, written to a file ------------------------------------

NOTEBOOK_CELL = '''
import pandas as pd
from playground_helpers.widgets import Chart, Kpi, Param, widget

TYPES = ["shop", "kiosk"]
COLOURS = {"shop": "#2f7d5b", "kiosk": "#d97706"}

@widget(title="Counts", params={"kind": Param(str, required=False, choices=TYPES, example="shop")})
def counts(kind=None):
    df = pd.DataFrame({"kind": TYPES, "n": [3, 5]})
    df = df[df.kind == kind] if kind else df
    return [Kpi(int(df.n.sum()), label="N"), Chart(df, kind="bar", x="kind", y="n", colors=COLOURS)]
'''


def _cell(source, name="marimo://untitled#cell=cell-1"):
    """Run source as a notebook cell does: compiled under a name that isn't a file, its text only in linecache
    (marimo and IPython both do this), in a namespace of its own."""
    import linecache
    linecache.cache[name] = (len(source), None, source.splitlines(keepends=True), name)
    ns = {"__name__": "__main__"}
    exec(compile(source, name, "exec"), ns)
    return ns


def test_a_notebook_widget_is_saved_as_a_file_that_renders_the_same(tmp_path, notebook):
    ns = _cell(NOTEBOOK_CELL)
    path = w.save_widget(ns["counts"], tmp_path / "widgets" / "shops" / "counts.py")
    text = path.read_text()
    assert "import pandas as pd" in text and "from playground_helpers.widgets import Chart" in text
    assert "TYPES = ['shop', 'kiosk']" in text and "COLOURS = {" in text
    assert "@widget(title=\"Counts\"" in text
    saved = w.run(str(path), quiet=True)
    assert saved.json["blocks"] == w.run(ns["counts"], quiet=True).json["blocks"]
    assert w.save_widget(ns["counts"], path) == path                       # the same again: fine
    from playground_helpers import check
    outcome = str(check(path))
    assert outcome.startswith("ok: widgets/shops/counts.py"), outcome     # checked as the platform runs it
    with pytest.raises(w.WidgetError, match="exists"):
        (path.parent / "counts.py").write_text("# someone's edit\n")
        w.save_widget(ns["counts"], path)
    w.save_widget(ns["counts"], path, overwrite=True)


def test_save_widget_says_what_it_can_t_take_along(tmp_path):
    ns = _cell(NOTEBOOK_CELL.replace("df = pd.DataFrame", "df = BASE.copy() if BASE is not None else pd.DataFrame")
               .replace('TYPES = ["shop", "kiosk"]', 'TYPES = ["shop", "kiosk"]\nimport pandas\nBASE = pandas.DataFrame()'),
               name="marimo://untitled#cell=cell-2")
    with pytest.raises(w.WidgetError, match="uses BASE from the notebook"):
        w.save_widget(ns["counts"], tmp_path / "counts.py")
    with pytest.raises(w.WidgetError, match="files starting with _"):
        w.save_widget(_cell(NOTEBOOK_CELL, "marimo://x#cell=3")["counts"], tmp_path / "_counts.py")
