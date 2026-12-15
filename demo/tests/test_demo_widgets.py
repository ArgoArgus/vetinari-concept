"""The demo widgets, discovered like the widget server does and rendered over fake query results."""

import pathlib
import sys

import pandas as pd
import pytest

from playground_helpers import widgets as w
from playground_helpers.widgets import _scope

WIDGETS = pathlib.Path(__file__).parents[1] / "projects" / "widgets"
LOC = "5c9ae3dd-07e3-5f9d-952a-56181a2fe9b8"
HARBOR = _scope.Scope(tenant="demo:harbor-foods", version="1",
                      grants={"region": ("north", "central"), "location_type": ("shop", "kiosk")})


@pytest.fixture(scope="module")
def found():
    return w.discover(WIDGETS, prefix="demo_t")


class FakeQuery:
    """Answers each query by the table it reads; records the SQL and params."""
    def __init__(self):
        self.calls = []

    def __call__(self, target, sql, **params):
        self.calls.append((target, " ".join(sql.split()), params))
        if "from locations l join location_features" in sql and "owner_contact" in sql and "survey_date" in sql:
            return pd.DataFrame([{"name": "Protea Store", "location_type": "shop", "region": "north",
                                  "opened_on": None, "size_sqm": 300, "opening_hours": "08:00-20:00",
                                  "has_parking": True, "staff_count": 6, "survey_date": "2026-11-01",
                                  "owner_contact": "owner.0001@example.com", "location_id": LOC}])
        if "location_images" in sql:
            return pd.DataFrame([{"url": f"https://s3.x/demo-images/pictures/{LOC}/1-storefront.svg",
                                  "caption": "Protea Store: storefront"}])
        if "row_number()" in sql:
            return pd.DataFrame([{"metric": "sophistication_index", "value": 6.1}, {"metric": "size_index", "value": 4.0}])
        if "seven_day_average" in sql:
            return pd.DataFrame({"day": pd.date_range("2026-12-01", periods=10), "value": range(10),
                                 "seven_day_average": [float(i) for i in range(10)]})
        if "this_week" in sql:
            return pd.DataFrame([{"this_week": 110.0, "last_week": 100.0, "sophistication": 5.5}])
        if "group by 1" in sql and "sum(value)" in sql:
            return pd.DataFrame({"location_id": [LOC], "visits": [42.0]})
        if "lat, l.lon" in sql:
            return pd.DataFrame([{"location_id": LOC, "name": "Protea Store", "location_type": "shop",
                                  "region": "north", "lat": -25.86, "lon": 28.19}])
        if "l.location_type from locations l" in sql:
            return pd.DataFrame([{"location_id": LOC, "location_type": "shop"}])
        if "as label" in sql:
            return pd.DataFrame([{"value": LOC, "label": "Protea Store · shop, north"}])
        if "as id, region, location_type" in sql:
            return pd.DataFrame([{"id": LOC, "region": "north", "location_type": "shop"}])
        raise AssertionError(f"unexpected query: {sql[:120]}")


DEMO_TILES = {"demo-tiles": {"url": "", "upstream": "http://martin-demo.vetinari.svc:3000", "private": True,
                              "sources": {"demo_locations": {"layers": ["demo_locations"],
                                                             "fields": ["location_id", "location_type", "name", "region"]},
                                          "demo_movement": {"layers": ["demo_movement"], "fields": ["devices", "pings"]}}}}


@pytest.fixture
def fake(found, monkeypatch):
    from playground_helpers import maps
    monkeypatch.setattr(maps, "tile_servers", lambda: DEMO_TILES)
    monkeypatch.setattr(maps, "basemap", lambda style="light", provider=None:
                        maps.Basemap("carto", [f"https://tiles/{style}/{{z}}/{{x}}/{{y}}.png"], "© test"))
    q = FakeQuery()
    for name, mod in list(sys.modules.items()):
        if name.startswith("demo_t_"):
            monkeypatch.setattr(mod, "query", q, raising=False)
    return q


def test_five_widgets_and_the_scope_kind_load_without_problems(found):
    assert not found.problems, found.problems
    assert set(found.widgets) == {"demo-location-map", "demo-location-card", "demo-visits-trend",
                                  "demo-region-summary", "demo-locations-admin", "demo-movement-heatmap"}
    assert set(found.tile_scopes) == {"demo-tiles/demo_locations", "demo-tiles/demo_movement"}
    assert "demo_location" in found.scope_kinds
    tenant_safe = {n for n, s in found.widgets.items() if s.tenant}
    assert tenant_safe == {"demo-location-map", "demo-location-card", "demo-visits-trend", "demo-region-summary",
                           "demo-movement-heatmap"}
    assert {s.category for s in found.widgets.values()} == {"Demo"}


def test_each_widget_renders_its_blocks(found, fake):
    kinds = {name: [b["type"] for b in w.render(spec, {**({"location_id": LOC} if "location_id" in spec.params else {})})["blocks"]]
             for name, spec in found.widgets.items()}
    assert kinds["demo-location-map"] == ["map"]
    assert kinds["demo-location-card"] == ["text", "carousel", "kpi", "table"]
    assert kinds["demo-visits-trend"] == ["chart"]
    assert kinds["demo-region-summary"] == ["kpi", "chart"]
    assert kinds["demo-locations-admin"] == ["table"]
    assert kinds["demo-movement-heatmap"] == ["map"]


def overlays(found, name, scope=None, **params):
    from urllib.parse import parse_qs, urlsplit
    o = w.render(found.widgets[name], params, scope=scope)["blocks"][0]["overlays"]
    return [(x["source"], x["kind"], {k: v[0] for k, v in parse_qs(urlsplit(x["tiles"][0]).query).items()},
             x["tiles"][0]) for x in o]


SUMMIT = _scope.Scope(tenant="demo:summit-logistics", version="1",
                      grants={"region": ("*",), "location_type": ("depot", "station")})


def test_martin_tiles_come_only_through_the_widget_server_one_layer_per_granted_pair(found, fake):
    team = overlays(found, "demo-location-map")
    assert len(team) == 1 and team[0][2] == {"w": "demo-location-map"}
    harbor = overlays(found, "demo-location-map", HARBOR)
    assert sorted((q["region"], q["location_type"]) for _, _, q, _ in harbor) == [
        ("central", "kiosk"), ("central", "shop"), ("north", "kiosk"), ("north", "shop")]
    summit = overlays(found, "demo-location-map", SUMMIT)
    assert sorted(q["location_type"] for _, _, q, _ in summit) == ["depot", "station"]
    assert all("region" not in q for _, _, q, _ in summit)            # every region: no filter needed
    not_harbors = w.render(found.widgets["demo-location-map"], {"location_type": "depot"}, scope=HARBOR)
    assert [b["type"] for b in not_harbors["blocks"]] == ["empty"]       # not Harbor's type: no tiles asked for
    for _, _, _, url in team + harbor + summit:
        assert "/api/v1/tiles/demo-tiles/demo_locations/" in url and "martin-demo" not in url


def test_the_heatmap_is_movement_in_the_tenant_s_regions(found, fake):
    harbor = overlays(found, "demo-movement-heatmap", HARBOR, days=30)
    heat = [(s, q) for s, k, q, _ in harbor if k == "heatmap"]
    assert sorted(q["region"] for _, q in heat) == ["central", "north"] and all(q["days"] == "30" for _, q in heat)
    assert all(s == "demo_movement" for s, _ in heat)
    assert len([1 for s, *_ in harbor if s == "demo_locations"]) == 4


def test_a_tenant_s_queries_are_kept_to_its_regions_and_types(found, fake):
    w.render(found.widgets["demo-region-summary"], {}, scope=HARBOR)
    demo_queries = [(sql, p) for t, sql, p in fake.calls if t == "demo" and "from locations l" in sql]
    assert demo_queries and all("l.region = any" in sql and "l.location_type = any" in sql for sql, _ in demo_queries)
    assert all(p["regions"] == ["north", "central"] and p["location_types"] == ["shop", "kiosk"]
               for _, p in demo_queries)


def test_the_team_widget_is_not_for_tenants(found, fake):
    with pytest.raises(_scope.NotForTenants):
        w.render(found.widgets["demo-locations-admin"], {}, scope=HARBOR)


def test_a_location_outside_the_tenant_s_scope_is_not_found(found, fake, monkeypatch):
    card = found.widgets["demo-location-card"]
    assert w.render(card, {"location_id": LOC}, scope=HARBOR)["blocks"]          # a north shop: in scope
    depot = "11111111-2222-3333-4444-555555555555"
    real = fake.__call__

    def with_depot(target, sql, **p):
        if "as id, region, location_type" in sql:
            return pd.DataFrame([{"id": depot, "region": "north", "location_type": "depot"}])
        return real(target, sql, **p)

    for name, mod in list(sys.modules.items()):
        if name.startswith("demo_t_"):
            monkeypatch.setattr(mod, "query", with_depot, raising=False)
    with pytest.raises(_scope.NotInScope) as e:
        w.render(card, {"location_id": depot}, scope=HARBOR)
    assert e.value.code == "not_found"
