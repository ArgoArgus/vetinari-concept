"""Tenant scope: params checked and forced, output checked, fields masked, tenant data bound.
The entitlement lookups are stubbed (the real ones read the sandbox's entitlements schema)."""

import pandas as pd
import pytest

from playground_helpers import widgets as w
from playground_helpers.widgets import _scope

from .test_widgets import martin, no_basemap  # noqa: F401  (fixtures: a registered tile server, a stub basemap)

IN, OUT = "019e725e-6607-70c7-b94e-0199184c269b", "019e725e-8067-70db-aae7-c78288d447d4"
GAUTENG, WESTERN_CAPE = "019e91a4-3e2e-70c1-af28-5650ce960ef4", "019e91a4-3e2e-70c1-af28-5650ce960ef5"
ZA = w.Scope(tenant="playground:t", name="T", version="1", countries=("ZA",), country_names={"ZA": "South Africa"},
             admin_1=("Gauteng",), location_types=("*",), fields=("outlet_name",),
             governed=("outlet_name", "outlet_trading_days"), datasets=("accounts",))


@pytest.fixture(autouse=True)
def entitlements(monkeypatch):
    monkeypatch.setattr(_scope, "locations_in_scope", lambda s, ids: {str(i) for i in ids if str(i) == IN})
    monkeypatch.setattr(_scope, "admin_1_in_scope", lambda s, n: n == "Gauteng")
    import playground_helpers.widgets._widget as wid
    monkeypatch.setattr(wid, "locations_in_scope", _scope.locations_in_scope)
    monkeypatch.setattr(wid, "admin_1_in_scope", _scope.admin_1_in_scope)
    monkeypatch.setattr(_scope, "boundaries_in_scope", lambda s, ids: {str(i) for i in ids if str(i) == GAUTENG})
    monkeypatch.setattr(wid, "boundaries_in_scope", _scope.boundaries_in_scope)


@w.widget(title="p", tenant=True, params={"location_id": w.Param("uuid", example=IN, scope="location"),
                                         "province": w.Param(str, required=False, scope="admin_1")})
def profile(location_id, province=None):
    s = w.scope()
    return w.Kpi({"who": s.tenant if s else "internal", "province": province}, value=["who", "province"])


@w.widget(title="l", tenant=True, emits=["location_id"], params={})
def lister():
    return w.List(pd.DataFrame({"n": ["a", "b"], "id": [IN, OUT]}), label="n", emit={"location_id": "id"})


@w.widget(title="internal", params={"location_id": w.Param("uuid", example=IN)})
def internal(location_id):
    return w.Text("x")


def test_scoped_params_are_checked_and_forced():
    out = w.render(profile.__widget__, {"location_id": IN}, scope=ZA)
    assert [i["value"] for i in out["blocks"][0]["items"]] == ["playground:t", "Gauteng"]   # province forced
    assert out["tenant"]["tenant"] == "playground:t"
    with pytest.raises(w.NotInScope) as e:
        w.render(profile.__widget__, {"location_id": OUT}, scope=ZA)
    assert e.value.status == 404 and e.value.code == "not_found"
    with pytest.raises(w.NotInScope):
        w.render(profile.__widget__, {"location_id": IN, "province": "Western Cape"}, scope=ZA)
    assert w.render(profile.__widget__, {"location_id": OUT})["blocks"]   # internal renders aren't scoped
    assert w.scope() is None                                               # and the scope never leaks out


def test_only_tenant_widgets_and_granted_ones_render_for_tenants():
    with pytest.raises(_scope.NotForTenants):
        w.render(internal.__widget__, {"location_id": IN}, scope=ZA)
    only_others = w.Scope(**{**ZA.to_json(), "widgets": ("something-else",)})
    with pytest.raises(_scope.NotForTenants):
        w.render(profile.__widget__, {"location_id": IN}, scope=only_others)
    with pytest.raises(ValueError, match="needs every id to be scoped"):
        w.widget(title="x", name="bad", tenant=True, params={"location_id": w.Param("uuid", example=IN)})(lambda location_id: None)


def test_emitted_ids_outside_the_scope_drop_the_render():
    with pytest.raises(w.ScopeViolation):
        w.render(lister.__widget__, {}, scope=ZA)
    assert w.render(lister.__widget__, {})["blocks"]


def test_fields_are_masked_and_scope_round_trips():
    df = pd.DataFrame({"outlet_name": ["A"], "outlet_trading_days": ["Mon"], "name": ["x"]})
    m = _scope.mask(df, ZA)
    assert m["outlet_name"][0] == "A" and m["outlet_trading_days"][0] is None and m["name"][0] == "x"
    assert _scope.mask(df, None) is df
    assert w.Scope.from_json(ZA.to_json()) == ZA


def test_tenant_queries_are_bound_to_the_scope():
    with pytest.raises(w.WidgetError, match="only runs in a tenant render"):
        w.query("tenant", "select 1 where tenant_id = %(tenant_id)s", dataset="accounts")
    token = _scope._set(ZA)
    try:
        with pytest.raises(_scope.NotForTenants):
            w.query("tenant", "select 1 where tenant_id = %(tenant_id)s", dataset="secrets")
        with pytest.raises(w.WidgetError, match="bound by the platform"):
            w.query("tenant", "select 1 where tenant_id = %(tenant_id)s", dataset="accounts", tenant_id="other")
    finally:
        _scope._reset(token)


def test_tenant_tiles_go_through_the_gateway(martin):
    token = _scope._set(ZA)
    try:
        o = w.Tiles("martin", "locations_tile", filters={"admin_1": "Gauteng"}).to_json()
    finally:
        _scope._reset(token)
    assert o["tiles"][0] == ("https://widgets.playground.localhost/api/v1/tiles/martin/locations_tile/{z}/{x}/{y}"
                             "?admin_1=Gauteng")


@w.widget(title="b", tenant=True, emits=["boundary_id"], params={"boundary_id": w.Param("uuid", example=GAUTENG, scope="boundary")})
def by_boundary(boundary_id):
    return w.List(pd.DataFrame({"n": ["x"], "b": [WESTERN_CAPE]}), label="n", emit={"boundary_id": "b"})


def test_boundaries_are_scoped_in_and_out():
    with pytest.raises(w.NotInScope):
        w.render(by_boundary.__widget__, {"boundary_id": WESTERN_CAPE}, scope=ZA)
    with pytest.raises(w.ScopeViolation):          # emits a boundary outside the scope
        w.render(by_boundary.__widget__, {"boundary_id": GAUTENG}, scope=ZA)


SQUARE = {"type": "Polygon", "coordinates": [[[28.0, -26.2], [28.1, -26.2], [28.1, -26.1], [28.0, -26.2]]]}
EMITTING = {   # every block that passes ids on, each emitting one id inside the scope and one outside
    "list": lambda ids: w.List(pd.DataFrame({"n": ["a", "b"], "id": ids}), label="n", emit={"location_id": "id"}),
    "table": lambda ids: w.Table(pd.DataFrame({"n": ["a", "b"], "id": ids}), emit={"location_id": "id"}),
    "chart": lambda ids: w.Chart(pd.DataFrame({"id": ids, "v": [1, 2]}), x="id", y="v", emit={"location_id": "id"}),
    "carousel": lambda ids: w.Carousel(pd.DataFrame({"url": ["https://img.example/a.jpg"] * 2, "id": ids}),
                                       src="url", emit={"location_id": "id"}),
    "map points": lambda ids: w.Map(pd.DataFrame({"lat": [-26.2, -26.1], "lon": [28.0, 28.1], "id": ids}),
                                    lat="lat", lon="lon", emit={"location_id": "id"}),
    "map shapes": lambda ids: w.Map(pd.DataFrame({"geometry": [SQUARE, SQUARE], "id": ids}),
                                    geometry="geometry", emit={"location_id": "id"}),
}


@pytest.mark.parametrize("kind", list(EMITTING))
def test_every_emitting_block_is_checked(kind, no_basemap):
    @w.widget(title=kind, name="emits-" + kind.replace(" ", "-"), tenant=True, emits=["location_id"], params={})
    def emits():
        return EMITTING[kind]([IN, OUT])

    assert _scope.emitted(emits.__widget__, w.render(emits.__widget__, {})["blocks"]) == {"location_id": {IN, OUT}}
    with pytest.raises(w.ScopeViolation):          # OUT is another tenant's location
        w.render(emits.__widget__, {}, scope=ZA)

    @w.widget(title=kind, name="emits-in-" + kind.replace(" ", "-"), tenant=True, emits=["location_id"], params={})
    def emits_in_scope():
        return EMITTING[kind]([IN, IN])

    assert w.render(emits_in_scope.__widget__, {}, scope=ZA)["blocks"]
