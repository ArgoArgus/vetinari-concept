"""Tenant scope: the generic contract. Scope kinds (direct and resolved) check params and what a render
emits; governed columns are masked; tenant data and tiles are bound to the tenant. No database: the grants
are a Scope built here, and resolvers are plain functions."""

import pandas as pd
import pytest

from playground_helpers import widgets as w
from playground_helpers.widgets import _scope

from .test_widgets import no_basemap, tile_server  # noqa: F401  (fixtures: a stub basemap, a registered tile server)

# Stations 1 and 2 are in the north, 3 in the south; 9 doesn't exist.
REGION = {"1": "north", "2": "north", "3": "south"}
IN, OUT, MISSING = "1", "3", "9"

NORTH = w.Scope(tenant="acme", name="Acme", version="1",
                grants={"region": ("north",), "dataset": ("accounts",), "column": ("contact",)},
                governed=("contact", "phone"))
EVERYWHERE = w.Scope(tenant="all", grants={"region": ("*",)})


@pytest.fixture(autouse=True)
def kinds():
    """The kinds a projects repository would declare in widgets/scopes.py."""
    saved = dict(_scope.KINDS_REGISTRY)
    w.scope_kind("region")                                              # direct: the value is a region
    w.scope_kind("station", params=["station_id"], resolve=lambda ids: pd.DataFrame(
        [(i, REGION[i]) for i in ids if i in REGION], columns=["station_id", "region"]))
    yield
    _scope.KINDS_REGISTRY.clear()
    _scope.KINDS_REGISTRY.update(saved)


@w.widget(title="card", tenant=True, params={"station_id": w.Param(str, example=IN, scope="station"),
                                            "region": w.Param(str, required=False, scope="region")})
def card(station_id, region=None):
    s = w.scope()
    return w.Kpi({"who": s.tenant if s else "internal", "region": region}, value=["who", "region"])


@w.widget(title="lister", tenant=True, emits=["station_id"], params={})
def lister():
    return w.List(pd.DataFrame({"n": ["a", "b"], "id": [IN, OUT]}), label="n", emit={"station_id": "id"})


@w.widget(title="internal", params={"station_id": w.Param(str, example=IN)})
def internal(station_id):
    return w.Text("x")


def test_direct_and_resolved_kinds():
    assert _scope.in_scope(NORTH, "region", ["north", "south"]) == {"north"}
    assert _scope.in_scope(NORTH, "station", [IN, "2", OUT, MISSING]) == {IN, "2"}     # unknown ids: not in scope
    assert _scope.in_scope(EVERYWHERE, "station", [IN, OUT, MISSING]) == {IN, OUT}
    no_grant = w.Scope(tenant="x", grants={"product": ("*",)})
    assert _scope.in_scope(no_grant, "station", [IN]) == set()                          # no region grant: nothing


def test_a_resolver_may_return_a_mapping_and_several_dimensions():
    w.scope_kind("route", resolve=lambda ids: {i: {"region": "north", "operator": ["a", "b"]} for i in ids})
    both = w.Scope(tenant="x", grants={"region": ("north",), "operator": ("a", "b")})
    one = w.Scope(tenant="x", grants={"region": ("north",), "operator": ("a",)})
    assert _scope.in_scope(both, "route", ["r1"]) == {"r1"}
    assert _scope.in_scope(one, "route", ["r1"]) == set()                               # every value must be granted


def test_declarations_are_checked():
    with pytest.raises(w.WidgetError, match="platform's own"):
        w.scope_kind("widget")
    with pytest.raises(w.WidgetError, match="platform's own"):
        w.scope_kind("x", dimension="column")
    with pytest.raises(w.WidgetError, match="not dimension="):
        w.scope_kind("x", dimension="region", resolve=lambda ids: {})
    with pytest.raises(w.WidgetError, match="aren't data dimensions"):
        w.tile_scope("tiles", "sites", force={"w": "widget"})
    with pytest.raises(w.WidgetError, match="more than one"):
        w.tile_scope("tiles", "sites", params=["region"], force={"region": "region"})


def test_scoped_params_are_checked_and_filled_in():
    out = w.render(card.__widget__, {"station_id": IN}, scope=NORTH)
    assert [i["value"] for i in out["blocks"][0]["items"]] == ["acme", "north"]       # its only region, filled in
    assert out["tenant"]["tenant"] == "acme"
    for bad in ({"station_id": OUT}, {"station_id": MISSING}, {"station_id": IN, "region": "south"}):
        with pytest.raises(w.NotInScope) as e:
            w.render(card.__widget__, bad, scope=NORTH)
        assert e.value.status == 404 and e.value.code == "not_found"                  # refused looks like missing
    assert w.render(card.__widget__, {"station_id": OUT})["blocks"]                    # internal renders aren't scoped
    assert w.scope() is None                                                            # and the scope never leaks out


def test_only_tenant_widgets_and_granted_ones_render_for_tenants():
    with pytest.raises(_scope.NotForTenants):
        w.render(internal.__widget__, {"station_id": IN}, scope=NORTH)
    only_others = w.Scope(**{**NORTH.to_json(), "grants": {**NORTH.grants, "widget": ("something-else",)}})
    with pytest.raises(_scope.NotForTenants):
        w.render(card.__widget__, {"station_id": IN}, scope=only_others)
    granted = w.Scope(**{**NORTH.to_json(), "grants": {**NORTH.grants, "widget": ("card",)}})
    assert w.render(card.__widget__, {"station_id": IN}, scope=granted)["blocks"]
    for unscoped in (w.Param(str, example=IN), w.Param(w.UUID, example="00000000-0000-0000-0000-000000000001")):
        with pytest.raises(ValueError, match="needs every id to be scoped"):
            w.widget(title="x", name="bad", tenant=True, params={"station_id": unscoped})(lambda station_id: None)
    w.widget(title="x", name="fine", tenant=True, params={"days": w.Param(int, example=7)})(lambda days: None)


def test_emitted_ids_outside_the_scope_drop_the_render():
    with pytest.raises(w.ScopeViolation):
        w.render(lister.__widget__, {}, scope=NORTH)
    assert w.render(lister.__widget__, {}, scope=EVERYWHERE)["blocks"]
    assert w.render(lister.__widget__, {})["blocks"]


def test_governed_columns_are_masked_and_scope_round_trips():
    df = pd.DataFrame({"contact": ["A"], "phone": ["123"], "name": ["x"]})
    m = _scope.mask(df, NORTH)
    assert m["contact"][0] == "A" and m["phone"][0] is None and m["name"][0] == "x"
    assert _scope.mask(df, None) is df
    assert w.Scope.from_json(NORTH.to_json()) == NORTH
    e = _scope.entitlements(NORTH)
    assert e["grants"]["region"] == ["north"] and e["datasets"] == ["accounts"] and e["hidden_columns"] == 1


def test_tenant_queries_are_bound_to_the_scope():
    with pytest.raises(w.WidgetError, match="only runs in a tenant render"):
        w.query("tenant", "select 1 where tenant_id = %(tenant_id)s", dataset="accounts")
    token = _scope._set(NORTH)
    try:
        with pytest.raises(_scope.NotForTenants):
            w.query("tenant", "select 1 where tenant_id = %(tenant_id)s", dataset="secrets")
        with pytest.raises(w.WidgetError, match="bound by the platform"):
            w.query("tenant", "select 1 where tenant_id = %(tenant_id)s", dataset="accounts", tenant_id="other")
    finally:
        _scope._reset(token)


def test_tenant_tiles_go_through_the_gateway(tile_server):
    token = _scope._set(NORTH)
    try:
        o = w.Tiles("tiles", "sites", filters={"region": "north"}).to_json()
    finally:
        _scope._reset(token)
    assert o["tiles"][0].endswith("/api/v1/tiles/tiles/sites/{z}/{x}/{y}?region=north")


SQUARE = {"type": "Polygon", "coordinates": [[[28.0, -26.2], [28.1, -26.2], [28.1, -26.1], [28.0, -26.2]]]}
EMITTING = {   # every block that passes ids on, each emitting one id inside the scope and one outside
    "list": lambda ids: w.List(pd.DataFrame({"n": ["a", "b"], "id": ids}), label="n", emit={"station_id": "id"}),
    "table": lambda ids: w.Table(pd.DataFrame({"n": ["a", "b"], "id": ids}), emit={"station_id": "id"}),
    "chart": lambda ids: w.Chart(pd.DataFrame({"id": ids, "v": [1, 2]}), x="id", y="v", emit={"station_id": "id"}),
    "carousel": lambda ids: w.Carousel(pd.DataFrame({"url": ["https://img.example/a.jpg"] * 2, "id": ids}),
                                       src="url", emit={"station_id": "id"}),
    "map points": lambda ids: w.Map(pd.DataFrame({"lat": [-26.2, -26.1], "lon": [28.0, 28.1], "id": ids}),
                                    lat="lat", lon="lon", emit={"station_id": "id"}),
    "map shapes": lambda ids: w.Map(pd.DataFrame({"geometry": [SQUARE, SQUARE], "id": ids}),
                                    geometry="geometry", emit={"station_id": "id"}),
}


@pytest.mark.parametrize("kind", list(EMITTING))
def test_every_emitting_block_is_checked(kind, no_basemap):
    @w.widget(title=kind, name="emits-" + kind.replace(" ", "-"), tenant=True, emits=["station_id"], params={})
    def emits():
        return EMITTING[kind]([IN, OUT])

    assert _scope.emitted(emits.__widget__, w.render(emits.__widget__, {})["blocks"]) == {"station_id": {IN, OUT}}
    with pytest.raises(w.ScopeViolation):          # OUT is in another region
        w.render(emits.__widget__, {}, scope=NORTH)

    @w.widget(title=kind, name="emits-in-" + kind.replace(" ", "-"), tenant=True, emits=["station_id"], params={})
    def emits_in_scope():
        return EMITTING[kind]([IN, "2"])

    assert w.render(emits_in_scope.__widget__, {}, scope=NORTH)["blocks"]


def test_discovery_finds_declarations_assigned_or_not(tmp_path):
    from playground_helpers.widgets._widget import discover

    (tmp_path / "scopes.py").write_text(
        "from playground_helpers.widgets import scope_kind, tile_scope\n"
        "line = scope_kind('line')\n"
        "tile_scope('tiles', 'sites', force={'region': 'region'})\n")
    (tmp_path / "card.py").write_text(
        "from playground_helpers.widgets import Param, Text, widget\n"
        "@widget(title='a', name='card-a', tenant=True, params={'line': Param(str, example='x', scope='line')})\n"
        "def a(line):\n    return Text(line)\n"
        "@widget(title='b', name='card-b', tenant=True, params={'depot': Param(str, example='x', scope='depot')})\n"
        "def b(depot):\n    return Text(depot)\n")
    d = discover(tmp_path)
    assert set(d.scope_kinds) == {"line"} and set(d.tile_scopes) == {"tiles/sites"}
    assert [p["error"] for p in d.problems] == [
        "card-b: scope kind 'depot' isn't declared: add scope_kind(...) to widgets/scopes.py"]


def test_run_on_one_file_loads_the_sets_scopes_and_datasets(tmp_path, notebook, no_basemap):
    """run(file) loads datasets_*.py and scopes_*.py next to it, as well as datasets.py and scopes.py
    (a self-contained set, like the demo's, keeps its declarations in its own files)."""
    (tmp_path / "datasets_demo.py").write_text(
        "from playground_helpers.widgets import dataset\n"
        "dataset('demo_run_sites', 'demo/sites.parquet', id='site_id', lat='lat', lon='lon')\n")
    (tmp_path / "scopes_demo.py").write_text(
        "from playground_helpers.widgets import scope_kind\n"
        "scope_kind('demo_run_region', dimension='region')\n")
    (tmp_path / "demo_map.py").write_text(
        "from playground_helpers.widgets import Map, Tiles, widget\n"
        "@widget(title='Sites', name='demo-run-map', params={})\n"
        "def demo_run_map():\n    return Map(overlays=[Tiles('curated', 'demo_run_sites')])\n")
    result = w.run(str(tmp_path / "demo_map.py"), quiet=True)
    overlay = result.blocks[0]["overlays"][0]
    assert overlay["server"] == "curated" and "/tiles/curated/demo_run_sites/" in overlay["tiles"][0]
    d = w.discover(tmp_path, prefix="t_demo")
    assert "demo_run_region" in d.scope_kinds and "demo_run_sites" in d.datasets and not d.problems
