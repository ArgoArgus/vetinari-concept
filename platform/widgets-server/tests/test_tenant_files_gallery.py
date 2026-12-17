"""The gallery on tenants' own files: a tenant page sums its files up (it may have hundreds) and says which
files its widgets need; tenant-reach says which tenants may use each widget, and why the others can't."""

from types import SimpleNamespace

from playground_helpers.widgets import Scope
from playground_widgets_server.api.tenants import (
    RECENT_FILES,
    files_summary,
    widget_reach,
)

FILES = tuple((f"f{i:03d}.csv", 100, f"2026-11-{1 + i % 28:02d}T08:00:00+00:00") for i in range(40)) + \
    (("fleet.csv", 500, "2026-12-17T10:05:00+00:00"),)
SUMMIT = Scope(tenant="demo:summit-logistics", data_schema="tenant_demo_summit_logistics", files=FILES)
HARBOR = Scope(tenant="demo:harbor-foods", data_schema="tenant_demo_harbor_foods",
               grants={"widget": ("card", "targets")}, files=(("targets.csv", 50, "2026-12-17T10:05:00+00:00"),))
WIDGETS = {"fleet": {"tenant": True, "tenant_files": ["fleet.csv"]},
           "targets": {"tenant": True, "tenant_files": ["targets.csv"]},
           "card": {"tenant": True, "tenant_files": []},
           "map": {"tenant": True},
           "admin": {"tenant": False}}


def test_a_tenants_files_are_summed_up_not_listed():
    f = files_summary(SUMMIT, SimpleNamespace(widgets=WIDGETS))
    assert f["count"] == 41 and f["size"] == 40 * 100 + 500 and f["latest"] == "2026-12-17T10:05:00+00:00"
    assert len(f["recent"]) == RECENT_FILES and f["recent"][0]["name"] == "fleet.csv"
    assert f["needed"] == [{"name": "fleet.csv", "present": True, "widgets": ["fleet"]},
                           {"name": "targets.csv", "present": False, "widgets": ["targets"]}]
    assert f["folder"] == "tenants/tenant_demo_summit_logistics/"
    assert f["url"].endswith("/web/client/files?path=%2Ftenants%2Ftenant_demo_summit_logistics")


def test_reach_says_who_may_use_each_widget_and_why_not():
    r = widget_reach(WIDGETS, [SUMMIT, HARBOR])
    assert "admin" not in r                                                   # internal: not for tenants at all
    assert r["fleet"] == {"usable": ["demo:summit-logistics"], "not_granted": ["demo:harbor-foods"],
                          "missing_files": {}}
    assert r["targets"] == {"usable": ["demo:harbor-foods"], "not_granted": [],
                            "missing_files": {"demo:summit-logistics": ["targets.csv"]}}
    assert r["card"]["usable"] == ["demo:summit-logistics", "demo:harbor-foods"]
    assert r["map"] == {"usable": ["demo:summit-logistics"], "not_granted": ["demo:harbor-foods"], "missing_files": {}}
