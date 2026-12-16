"""The market on the map (projects/widgets/demo_market.py) and its dashboard, Market Map: the widgets load with
the rest of the demo set without problems, take the same parameters as the others, and the dashboard wires up.
(Their queries run against the live demo database; they are checked by rendering them in the cluster.)"""

import json
import pathlib
import sys

import pytest

from playground_helpers import widgets as w

ROOT = pathlib.Path(__file__).parents[2]
MARKET = {"demo-market-map", "demo-market-overview", "demo-market-area"}


@pytest.fixture(scope="module")
def found():
    return w.discover(ROOT / "projects" / "widgets", prefix="demo_m")


def test_three_tenant_safe_widgets_that_load_with_the_rest(found):
    assert MARKET <= set(found.widgets)
    assert not found.problems, found.problems           # the same names mean the same thing in every file
    assert all(found.widgets[n].tenant for n in MARKET)


def test_they_take_the_filters_the_other_demo_widgets_take(found):
    for name in MARKET:
        params = found.widgets[name].params
        assert {"location_type", "region", "category", "subcategory"} <= set(params)
    pulse = found.widgets["demo-product-pulse"].params
    for p in ("category", "subcategory"):
        assert found.widgets["demo-market-map"].params[p].describe(p) == pulse[p].describe(p)


def test_the_market_map_dashboard_wires_up(found):
    sys.path.insert(0, str(ROOT / "platform" / "widgets-server"))
    from playground_widgets_server import dashboards as D

    d = json.loads((ROOT / "demo" / "dashboards" / "demo-market-map.json").read_text())
    metas = {n: s.describe() for n, s in found.widgets.items()}
    assert D.problems(d, metas) == []
    filters = {f["id"]: f for f in D.filter_values(d, metas)}
    assert filters["subcategory"]["depends"] == {"category": "category"}
