"""Dashboards: a layout's shape and its widgets are checked; rules say which tenants may open one; a tenant
embed never shows an internal dashboard."""

import copy
import json
from pathlib import Path

from playground_helpers.widgets import Scope

from playground_widgets_server import dashboards as D
from playground_widgets_server.embeds import Embed

DEMO = Path(__file__).parents[3] / "demo" / "dashboards"
P = lambda *names, req=(): [{"name": n, "required": n in req} for n in names]
WIDGETS = {
    "demo-location-map": {"tenant": True, "emits": ["location_id", "ward_id", "area"],
                          "params": P("location_type", "region")},
    "demo-location-card": {"tenant": True, "emits": [], "params": P("location_id", req=("location_id",))},
    "demo-visits-trend": {"tenant": True, "emits": [], "params": P("location_id", req=("location_id",))},
    "demo-region-summary": {"tenant": True, "emits": [], "params": P("location_type", "region")},
    "demo-area-summary": {"tenant": True, "emits": ["location_id"], "params": P("ward_id", "area", "location_type", "region")},
    "demo-movement-heatmap": {"tenant": True, "emits": ["location_id"], "params": P("days", "location_type", "region")},
    "demo-locations-admin": {"tenant": False, "emits": ["location_id"], "params": []},
    # Movement's (projects/widgets/demo_market.py; demo/tests check them against the real widgets)
    "demo-movement-map": {"tenant": True, "emits": ["location_id", "ward_id", "area"],
                          "params": P("days", "location_type", "region", "category", "subcategory", "ward_id")},
    "demo-movement-summary": {"tenant": True, "emits": ["ward_id"],
                              "params": P("days", "location_type", "region", "category", "subcategory")},
    "demo-market-area": {"tenant": True, "emits": ["category", "location_id"],
                         "params": P("ward_id", "area", "location_type", "region", "category", "subcategory")},
}


def demo(name):
    return json.loads((DEMO / f"{name}.json").read_text())


def errors(d):
    return [x for x in D.problems(d, WIDGETS) if x["level"] == "error"]


def test_the_demo_dashboards_are_clean():
    for name in ("demo-market-explorer", "demo-movement", "demo-operations"):
        assert errors(demo(name)) == [], name
    assert D.widgets_used(demo("demo-market-explorer")) == {"demo-location-map", "demo-region-summary",
                                                       "demo-location-card", "demo-visits-trend", "demo-area-summary"}


def test_shape_problems_are_named():
    d = demo("demo-market-explorer")
    assert errors({**d, "audience": "everyone"})[0]["where"] == "audience"
    assert errors({**d, "layouts": {"phone": {"canvas": []}}})[0]["message"] == "a dashboard needs a desktop layout"
    bad = copy.deepcopy(d)
    bad["layouts"]["desktop"]["canvas"][0].update(x=44, w=7)                   # past the grid's edge
    bad["layouts"]["desktop"]["canvas"][0]["params"]["region"] = {"filter": "nope"}
    bad["layouts"]["desktop"]["canvas"][0]["attrs"]["onclick"] = "x"
    bad["layouts"]["desktop"]["right"]["states"][1]["when"]["from"] = "ghost"
    msgs = " | ".join(x["message"] for x in errors(bad))
    assert "x + w <= 48" in msgs and "no filter 'nope'" in msgs and "can't set: onclick" in msgs
    assert "when names an item" in msgs
    two = copy.deepcopy(d)
    two["layouts"]["desktop"]["right"]["states"][1]["when"] = None
    assert any("exactly one default state" in x["message"] for x in errors(two))
    assert errors({**d, "layouts": {**d["layouts"], "phone": {"derived_from": "phone"}}})


def test_export_settings():
    d = demo("demo-market-explorer")
    d["export"] = {"pdf": True, "orientation": "portrait", "leave_out": ["map"]}
    assert not errors(d)
    d["export"] = {"pdf": "yes", "orientation": "sideways", "leave_out": "map"}
    msgs = " | ".join(x["message"] for x in errors(d))
    assert "pdf is true" in msgs and "orientation is landscape or portrait" in msgs and "leave_out lists item ids" in msgs
    d["export"] = {"pdf": True, "leave_out": ["ghost"]}
    assert any("no item 'ghost'" in x["message"] for x in D.problems(d, WIDGETS) if x["level"] == "warning")


def test_item_actions_view_and_save():
    d = demo("demo-market-explorer")
    d["layouts"]["desktop"]["canvas"][0]["attrs"]["actions"] = "view save"
    assert not errors(d)
    d["layouts"]["desktop"]["canvas"][0]["attrs"]["actions"] = "view print"
    assert "actions lists view and/or save" in " | ".join(x["message"] for x in errors(d))


def test_widgets_are_checked_against_main():
    d = demo("demo-market-explorer")
    gone = {k: v for k, v in WIDGETS.items() if k != "demo-visits-trend"}
    assert any("no widget 'demo-visits-trend'" in x["message"] for x in D.problems(d, gone))
    wrong = copy.deepcopy(d)
    wrong["layouts"]["desktop"]["canvas"][0]["params"]["days"] = {"value": "7"}
    wrong["layouts"]["desktop"]["right"]["states"][1]["items"][0]["params"] = {"location_id": {"from": "filters"}}
    msgs = " | ".join(x["message"] for x in errors(wrong))
    assert "has no parameter 'days'" in msgs and "filters doesn't emit location_id" in msgs
    unbound = copy.deepcopy(d)
    del unbound["layouts"]["desktop"]["right"]["states"][1]["items"][0]["params"]
    assert [x["level"] for x in D.problems(unbound, WIDGETS) if "needs 'location_id'" in x["message"]] == ["warning"]


def test_a_tenant_dashboard_takes_only_tenant_safe_widgets():
    ops = demo("demo-operations")
    assert errors(ops) == []                                               # internal: any widget
    assert any("isn't tenant-safe" in x["message"] for x in errors({**ops, "audience": "tenant"}))


HARBOR = Scope(tenant="demo:harbor-foods", provider="demo",
               grants={"region": ("north", "central"), "location_type": ("shop", "kiosk")})
SUMMIT = Scope(tenant="demo:summit-logistics", provider="demo",
               grants={"region": ("*",), "location_type": ("depot", "station")})
OTHER = Scope(tenant="m360:acme", provider="m360", grants={"region": ("north",)})


def test_rules_match_by_tenant_provider_and_granted_value():
    assert D.matches({"tenants": ["demo:harbor-foods"]}, HARBOR) and not D.matches({"tenants": ["x"]}, HARBOR)
    assert D.matches({"provider": "demo"}, SUMMIT) and not D.matches({"provider": "demo"}, OTHER)
    kiosk = {"grants": [{"dimension": "location_type", "value": "kiosk"}]}
    assert D.matches(kiosk, HARBOR) and not D.matches(kiosk, SUMMIT)
    south = {"grants": [{"dimension": "region", "value": "south"}]}
    assert D.matches(south, SUMMIT)                                         # all regions includes south
    assert not D.matches({"grants": [{**south["grants"][0], "exactly": True}]}, SUMMIT)
    both = {"provider": "demo", "grants": [{"dimension": "region", "value": "north"}]}
    assert D.matches(both, HARBOR) and not D.matches(both, OTHER)          # every condition must hold
    for bad in ({}, {"tenants": []}, {"grants": [{"dimension": "region"}]}, {"who": "x"}):
        assert D.check_rule(bad) and not D.matches(bad, HARBOR)
    assert D.describe(both) == "provider demo and region has north"


def test_who_may_open_what():
    dash = lambda audience, rules: {"name": "d", "audience": audience, "assignments": [{"rule": r} for r in rules]}
    assert D.tenant_may_open(dash("tenant", [{"provider": "m360"}, {"tenants": ["demo:harbor-foods"]}]), HARBOR)
    assert not D.tenant_may_open(dash("tenant", []), HARBOR)               # no rules: nobody
    assert not D.tenant_may_open(dash("internal", [{"provider": "demo"}]), HARBOR)
    tenant_embed = Embed("t", "k", (), ("*",), tenant=True, dashboards=("*",))
    internal_embed = Embed("i", "k", (), ("*",), dashboards=("demo-operations",))
    assert tenant_embed.allows_dashboard("market-explorer", "tenant")
    assert not tenant_embed.allows_dashboard("demo-operations", "internal")  # never, even with "*"
    assert internal_embed.allows_dashboard("demo-operations", "internal")
    assert not internal_embed.allows_dashboard("market-explorer", "tenant")  # not listed
    assert not Embed("n", "k", (), ("*",)).allows_dashboard("market-explorer", "tenant")  # none by default


def test_several_sources_and_their_checks():
    d = demo("demo-market-explorer")
    st = d["layouts"]["desktop"]["right"]["states"][1]
    assert st["when"]["from"] == ["map", "area"] and errors(d) == []
    bad = copy.deepcopy(d)
    bad["layouts"]["desktop"]["right"]["states"][1]["when"]["from"] = ["map", "ghost"]
    bad["layouts"]["desktop"]["right"]["states"][1]["items"][0]["params"]["location_id"]["from"] = ["map", "summary"]
    msgs = " | ".join(x["message"] for x in errors(bad))
    assert "when names an item" in msgs and "summary doesn't emit location_id" in msgs


def test_filters_offer_the_bound_choices_kept_to_the_tenant():
    widgets = {**WIDGETS, "demo-location-map": {**WIDGETS["demo-location-map"], "params": [
        {"name": "location_type", "choices": ["shop", "kiosk", "depot", "station"]},
        {"name": "region", "choices": ["north", "south", "east", "west", "central"]}]}}
    d = demo("demo-market-explorer")
    every = {f["id"]: f["values"] for f in D.filter_values(d, widgets)}
    assert every == {"type": ["shop", "kiosk", "depot", "station"], "region": ["north", "south", "east", "west", "central"]}
    harbor = {f["id"]: f["values"] for f in D.filter_values(d, widgets, HARBOR)}
    assert harbor == {"type": ["shop", "kiosk"], "region": ["north", "central"]}
    summit = {f["id"]: f["values"] for f in D.filter_values(d, widgets, SUMMIT)}
    assert summit["region"] == ["north", "south", "east", "west", "central"]      # all regions


def _found(monkeypatch, *dashes):
    import asyncio
    from playground_widgets_server.api import access, core
    by_name = {d["name"]: d for d in dashes}

    async def refresh(force=False):
        return by_name
    monkeypatch.setattr(core.dashboards, "refresh", refresh)
    return access, asyncio.run


def _dash(name, audience, rules, layout):
    return {"name": name, "title": name, "audience": audience, "published": {"version": 3},
            "layout": layout, "assignments": [{"rule": r} for r in rules]}


def test_an_assigned_dashboard_carries_its_widgets(monkeypatch):
    me = _dash("demo-market-explorer", "tenant", [{"provider": "demo"}], demo("demo-market-explorer"))
    ops = _dash("demo-operations", "internal", [], demo("demo-operations"))
    access, run = _found(monkeypatch, me, ops)
    embed = Embed("t", "k", (), ("demo-location-map",), tenant=True, dashboards=("demo-market-explorer",))
    wide = run(access._with_dashboard_widgets_embed(embed))
    assert "demo-region-summary" in wide.widgets and "demo-locations-admin" not in wide.widgets
    narrow = Scope(tenant="demo:harbor-foods", provider="demo", version="7",
                   grants={"widget": ("demo-location-map",), "region": ("north",)})
    s = run(access._with_dashboard_widgets(wide, narrow))
    assert s.allows_widget("demo-region-summary") and s.allows_widget("demo-area-summary")
    assert not s.allows_widget("demo-locations-admin")                  # an internal dashboard's: never
    assert s.version.startswith("7+d") and s.fingerprint != narrow.fingerprint
    other = Scope(tenant="m360:acme", provider="m360", grants={"widget": ("demo-location-map",)})
    assert run(access._with_dashboard_widgets(wide, other)) is other          # no rule matches: unchanged
    anything = Scope(tenant="demo:x", provider="demo", grants={"region": ("north",)})
    assert run(access._with_dashboard_widgets(wide, anything)) is anything    # no widget grants: any tenant-safe one
    unlisted = Embed("t", "k", (), ("demo-location-map",), tenant=True)
    assert run(access._with_dashboard_widgets_embed(unlisted)) is unlisted    # an embed without dashboards


def test_only_editors_build(monkeypatch):
    from starlette.testclient import TestClient
    from playground_widgets_server import app as A
    from playground_widgets_server.api import core

    async def refresh(force=False):
        return {}
    monkeypatch.setattr(core.dashboards, "refresh", refresh)
    c = TestClient(A.app)
    staff = {"X-Auth-Request-User": "second", "X-Auth-Request-Groups": "playground-users"}
    editor = {"X-Auth-Request-User": "jaco", "X-Auth-Request-Groups": "/playground-users,/dashboard-editors"}
    assert c.get("/gallery-api/v1/whoami", headers=staff).json() == {"user": "second", "editor": False}
    assert c.get("/gallery-api/v1/whoami", headers=editor).json()["editor"] is True
    r = c.post("/gallery-api/v1/dashboards", json={"name": "x", "audience": "tenant"}, headers=staff)
    assert r.status_code == 403 and r.json()["code"] == "not_an_editor"
    r = c.put("/gallery-api/v1/dashboards/x/draft", json={"layout": {}, "base": 1}, headers=staff)
    assert r.status_code == 403
    r = c.post("/gallery-api/v1/dashboards", json={"name": "x", "audience": "everyone"}, headers=editor)
    assert r.status_code == 400                                          # an editor, but no such audience
    assert c.get("/gallery-api/v1/whoami").status_code == 401            # not signed in


def test_a_blank_dashboard_is_clean_but_empty():
    b = D.blank("New", "tenant")
    assert D.check_shape(b) == [] and b["layouts"]["phone"] == {"derived_from": "desktop"}


def test_items_covering_each_other_exactly_are_a_warning():
    d = demo("demo-market-explorer")
    twin = copy.deepcopy(d)
    twin["layouts"]["desktop"]["canvas"].append({**d["layouts"]["desktop"]["canvas"][0], "id": "map2"})
    w = [x for x in D.problems(twin, WIDGETS) if "covers" in x["message"]]
    assert [x["level"] for x in w] == ["warning"] and "map" in w[0]["message"]
    assert not [x for x in D.problems(d, WIDGETS) if "covers" in x["message"]]


def test_filter_options_come_from_choices_a_lookup_or_the_dimension():
    widgets = {**WIDGETS, "demo-location-card": {**WIDGETS["demo-location-card"], "params": [
        {"name": "location_id", "required": True, "has_lookup": True}]}}
    d = demo("demo-market-explorer")
    d["filters"] += [{"id": "place", "label": "Location"},                                 # inferred: the card's lookup
                     {"id": "where", "label": "Where", "options": {"widget": "demo-location-card", "param": "location_id"}},
                     {"id": "kind", "label": "Kind", "dimension": "location_type"}]        # nothing bound: the dimension
    d["layouts"]["desktop"]["right"]["states"][1]["items"][0]["params"]["location_id"] = {"filter": "place"}
    got = {f["id"]: f for f in D.filter_values(d, widgets, None, {"location_type": ["shop", "depot"]})}
    assert got["place"]["lookup"] == got["where"]["lookup"] == {"widget": "demo-location-card", "param": "location_id"}
    assert got["kind"]["values"] == ["shop", "depot"]
    assert {f["id"]: f["values"] for f in D.filter_values(d, widgets, HARBOR)}["kind"] == ["shop", "kiosk"]
    assert [x for x in D.problems(d, widgets) if x["level"] == "error"] == []      # (unbound filters: warnings)
    lonely = {**demo("demo-movement"), "filters": [{"id": "x", "label": "X"}]}
    assert any("has no options yet" in x["message"] for x in D.problems(lonely, widgets))
    bad = {**demo("demo-movement"), "filters": [{"id": "x", "options": {"widget": "demo-movement-heatmap", "param": "days"}}]}
    assert any("with choices or a lookup" in x["message"] for x in errors(bad))


def test_the_top_bar_holds_filters():
    d = demo("demo-market-explorer")
    d["layouts"]["desktop"]["top"] = {"items": [{"id": "bar", "kind": "filters", "filters": ["region"]}]}
    assert errors(d) == []
    d["layouts"]["desktop"]["top"]["items"].append({"id": "w", "widget": "demo-region-summary"})
    d["layouts"]["desktop"]["top"]["items"][0]["filters"] = ["nope"]
    msgs = " | ".join(x["message"] for x in errors(d))
    assert "the top bar holds filters" in msgs and "filters lists filter ids" in msgs



def test_wiring_left_out_is_a_warning():
    d = demo("demo-market-explorer")
    assert [x for x in D.problems(d, WIDGETS) if x["level"] == "warning"] == []      # the demo is wired
    loose = copy.deepcopy(d)
    states = loose["layouts"]["desktop"]["right"]["states"]
    del states[0]["items"][0]["params"]["region"]                    # the summary ignores the Region filter
    states[1]["items"][1]["params"] = {}                             # the trend ignores what is picked
    msgs = [x["message"] for x in D.problems(loose, WIDGETS) if x["level"] == "warning"]
    assert any("takes 'region', which the filter 'region' sets on other widgets here" in m for m in msgs)
    assert any("takes 'location_id', which area, map emits, but doesn't follow it" in m for m in msgs)
    states[1]["items"][0]["params"] = {}                             # and the card: the state ignores its selection
    msgs = [x["message"] for x in D.problems(loose, WIDGETS) if x["level"] == "warning"]
    assert any("opens on a selection in area, map, but none of its widgets takes it" in m for m in msgs)



def test_a_filter_bound_to_nothing_or_to_different_things():
    widgets = {**WIDGETS, "demo-location-map": {**WIDGETS["demo-location-map"], "params": [
        {"name": "location_type", "choices": ["shop", "kiosk"]}, {"name": "region", "choices": ["north", "south"]}]}}
    d = demo("demo-market-explorer")
    d["filters"].append({"id": "spare", "label": "Spare", "dimension": "region"})
    d["layouts"]["desktop"]["canvas"][0]["params"]["region"] = {"filter": "type"}       # a slip: region on Type
    msgs = [x["message"] for x in D.problems(d, widgets) if x["level"] == "warning"]
    assert any("filter 'Spare' isn't bound to any widget" in m for m in msgs)
    assert any("filter 'Type' is bound to parameters with different choices (location_type, region)" in m for m in msgs)


def test_a_filter_on_a_lookup_that_takes_another_parameter_depends_on_its_filter():
    widgets = {**WIDGETS, "sales": {"tenant": True, "emits": ["category", "subcategory"], "params": [
        {"name": "category", "has_lookup": True},
        {"name": "subcategory", "has_lookup": True, "lookup_params": ["category"]}]}}
    d = {"title": "Sales", "audience": "tenant",
         "filters": [{"id": "cat", "label": "Category"}, {"id": "sub", "label": "Subcategory"}],
         "layouts": {"desktop": {"canvas": [{"id": "s", "widget": "sales", "x": 0, "y": 0, "w": 48, "h": 20,
                                             "params": {"category": {"filter": "cat"}, "subcategory": {"filter": "sub"}}}],
                                 "top": {"items": [{"id": "f", "kind": "filters"}]}}}}
    got = {f["id"]: f for f in D.filter_values(d, widgets)}
    assert got["sub"]["depends"] == {"category": "cat"} and "depends" not in got["cat"]
    assert D.problems(d, widgets) == []
    loose = copy.deepcopy(d)
    del loose["layouts"]["desktop"]["canvas"][0]["params"]["category"]          # nothing sets category now
    msgs = [x["message"] for x in D.problems(loose, widgets)]
    assert any("its options depend on 'category'" in m and "won't narrow" in m for m in msgs)


def test_a_filter_follows_a_selection_in_items_that_emit_its_parameter():
    d = demo("demo-market-explorer")
    d["filters"][1]["follow"] = {"from": "map", "param": "region"}       # the map doesn't emit region
    msgs = [x["message"] for x in D.problems(d, WIDGETS)]
    assert any("follow: map (demo-location-map) doesn't emit 'region'" in m for m in msgs)
    d["filters"][1]["follow"] = {"from": ["ghost"], "param": "region"}
    assert any("follow: no item 'ghost'" in x["message"] for x in errors(d))
    d["filters"][1]["follow"] = {"from": "map"}
    assert any("follow names the items" in x["message"] for x in errors(d))
    ok = demo("demo-market-explorer")
    ok["filters"][0]["follow"] = {"from": "area", "param": "location_id"}     # (a mismatch, but well formed)
    assert errors(ok) == []
