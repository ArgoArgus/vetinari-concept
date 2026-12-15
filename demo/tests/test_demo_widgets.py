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


@pytest.fixture
def fake(found, monkeypatch):
    q = FakeQuery()
    for name, mod in list(sys.modules.items()):
        if name.startswith("demo_t_"):
            monkeypatch.setattr(mod, "query", q, raising=False)
    return q


def test_five_widgets_and_the_scope_kind_load_without_problems(found):
    assert not found.problems, found.problems
    assert set(found.widgets) == {"demo-location-map", "demo-location-card", "demo-visits-trend",
                                  "demo-region-summary", "demo-locations-admin"}
    assert "demo_location" in found.scope_kinds
    tenant_safe = {n for n, s in found.widgets.items() if s.tenant}
    assert tenant_safe == {"demo-location-map", "demo-location-card", "demo-visits-trend", "demo-region-summary"}
    assert {s.category for s in found.widgets.values()} == {"Demo"}


def test_each_widget_renders_its_blocks(found, fake):
    kinds = {name: [b["type"] for b in w.render(spec, {**({"location_id": LOC} if "location_id" in spec.params else {})})["blocks"]]
             for name, spec in found.widgets.items()}
    assert kinds["demo-location-map"] == ["map"]
    assert kinds["demo-location-card"] == ["text", "carousel", "kpi", "table"]
    assert kinds["demo-visits-trend"] == ["chart"]
    assert kinds["demo-region-summary"] == ["kpi", "chart"]
    assert kinds["demo-locations-admin"] == ["table"]


def test_a_tenant_s_queries_are_kept_to_its_regions_and_types(found, fake):
    w.render(found.widgets["demo-location-map"], {}, scope=HARBOR)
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
