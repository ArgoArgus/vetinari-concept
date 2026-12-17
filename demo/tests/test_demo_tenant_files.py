"""The demo widgets on a tenant's own file: Summit Logistics' fleet.csv, Harbor Foods' targets.csv. Each is
offered only to the tenant with that file, joins it with our visits within the tenant's grants, and says what
it is when opened as the team. The files and queries are fakes."""

import pathlib
import sys

import pandas as pd
import pytest
from playground_helpers import widgets as w
from playground_helpers.widgets import _scope

WIDGETS = pathlib.Path(__file__).parents[2] / "projects" / "widgets"

A, B = "5c9ae3dd-07e3-5f9d-952a-56181a2fe9b8", "0b3d2f9e-1c4a-5b6d-8e7f-9a0b1c2d3e4f"
SUMMIT = _scope.Scope(tenant="demo:summit-logistics", version="1", data_schema="tenant_demo_summit_logistics",
                      grants={"region": ("*",), "location_type": ("depot", "station")},
                      files=(("fleet.csv", 100, ""),))
HARBOR = _scope.Scope(tenant="demo:harbor-foods", version="1", data_schema="tenant_demo_harbor_foods",
                      grants={"region": ("north", "central"), "location_type": ("shop", "kiosk")},
                      files=(("targets.csv", 100, ""),))


@pytest.fixture(scope="module")
def found():
    return w.discover(WIDGETS, prefix="demo_f")


class Fake:
    def __init__(self):
        self.calls = []
        self.kind = "depot"          # the type of the fake locations (in the rendering tenant's grants)

    def __call__(self, target, sql, **params):
        self.calls.append((target, " ".join(sql.split()), params))
        if target == "duckdb" and "fleet.csv" in sql:
            assert "s3://tenants/tenant_demo_summit_logistics/fleet.csv" in sql
            return pd.DataFrame({"location_id": [A, B], "depot_code": ["SL-001", "SL-002"], "vehicles": [10, 2],
                                 "drivers": [13, 3]})
        if target == "duckdb" and "targets.csv" in sql:
            assert "s3://tenants/tenant_demo_harbor_foods/targets.csv" in sql
            return pd.DataFrame({"location_id": [A, B], "store_code": ["HF0001", "HF0002"], "target": [50, 80]})
        if target == "demo" and "from locations l" in sql:
            return pd.DataFrame({"location_id": [A, B], "name": ["One", "Two"], "location_type": [self.kind] * 2,
                                 "region": ["north", "central"]})
        if target == "demo" and "as id, region, location_type" in sql:     # the scope check of emitted locations
            return pd.DataFrame({"id": [A, B], "region": ["north", "central"], "location_type": [self.kind] * 2})
        if target == "curated" and "visits_per_week" in sql:
            return pd.DataFrame({"location_id": [A, B], "visits_per_week": [60.0, 40.0]})
        raise AssertionError(f"unexpected query: {sql[:120]}")


@pytest.fixture
def fake(found, monkeypatch):
    q = Fake()
    for name, mod in list(sys.modules.items()):
        if name.startswith("demo_f."):
            monkeypatch.setattr(mod, "query", q, raising=False)
    return q


def test_each_is_offered_only_to_the_tenant_with_its_file(found):
    fleet, targets = found.widgets["demo-fleet-coverage"], found.widgets["demo-visit-targets"]
    assert fleet.tenant_files == ("fleet.csv",) and targets.tenant_files == ("targets.csv",)
    assert SUMMIT.usable("demo-fleet-coverage", fleet.describe())
    assert not HARBOR.usable("demo-fleet-coverage", fleet.describe())
    assert HARBOR.usable("demo-visit-targets", targets.describe())
    assert not SUMMIT.usable("demo-visit-targets", targets.describe())


def test_the_fleet_is_joined_with_our_visits(found, fake):
    blocks = w.render(found.widgets["demo-fleet-coverage"], {}, scope=SUMMIT)["blocks"]
    assert [b["type"] for b in blocks] == ["kpi", "chart", "table"]
    assert [i["value"] for i in blocks[0]["items"]] == [12, 16, 8.3]          # (60 + 40) visits / 12 vehicles


def test_targets_are_joined_within_harbors_grants(found, fake):
    fake.kind = "shop"
    blocks = w.render(found.widgets["demo-visit-targets"], {}, scope=HARBOR)["blocks"]
    assert [b["type"] for b in blocks] == ["kpi", "chart", "table"]
    assert blocks[0]["items"][0]["value"] == "1 of 2"                       # 60 of 50 on target, 40 of 80 not
    demo_sql = next(s for t, s, _ in fake.calls if t == "demo")
    assert "l.region = any" in demo_sql and "l.location_type = any" in demo_sql


def test_opened_as_the_team_they_say_what_they_need(found, fake):
    for name in ("demo-fleet-coverage", "demo-visit-targets"):
        assert [b["type"] for b in w.render(found.widgets[name], {})["blocks"]] == ["empty"]
