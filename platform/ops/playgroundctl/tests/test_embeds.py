"""add-embed on an existing embed changes only what is named (origins and widgets are never dropped by
leaving them out), --replace sets them exactly, and kinds don't flip by accident."""

import argparse

import pytest

from playgroundctl import backends as b
from playgroundctl.widgets import merged_entry

KEY, NOW = "pgw_" + "a" * 24, "2026-11-23 10:00"
OLD = {"key": KEY, "origins": ["https://app.example"], "widgets": ["station-card", "station-map"],
       "description": "the station console", "created": "2026-11-01 09:00", "tenant": True, "tenants": ["*"]}


def args(**kw):
    base = dict(name="console", origin=[], widget=[], all_widgets=False, remove_origin=[], remove_widget=[],
                replace=False, tenant=False, unscoped=False, tenants=[], description="", dashboard=[],
                remove_dashboard=[], all_dashboards=False)
    return argparse.Namespace(**{**base, **kw})


def test_a_new_embed_takes_exactly_what_is_given():
    e, changes = merged_entry(None, args(origin=["https://A.example/"], widget=["w1"], unscoped=True), KEY, NOW)
    assert e["origins"] == ["https://a.example"] and e["widgets"] == ["w1"] and e["unscoped"] and e["created"] == NOW
    assert changes == []
    with pytest.raises(b.CommandError, match="--tenant .* or --unscoped"):
        merged_entry(None, args(origin=["https://a.example"], widget=["w1"]), KEY, NOW)
    with pytest.raises(b.CommandError, match="at least one --origin"):
        merged_entry(None, args(widget=["w1"], tenant=True), KEY, NOW)


def test_adding_an_origin_keeps_the_others():
    e, changes = merged_entry(OLD, args(origin=["http://localhost:5173"]), KEY, NOW)
    assert e["origins"] == ["http://localhost:5173", "https://app.example"]
    assert e["widgets"] == OLD["widgets"] and e["tenant"] and e["tenants"] == ["*"]
    assert e["description"] == "the station console" and e["created"] == OLD["created"]
    assert changes == ["+ origin http://localhost:5173"]


def test_remove_and_add_widgets():
    e, changes = merged_entry(OLD, args(widget=["region-select"], remove_widget=["station-map"]), KEY, NOW)
    assert e["widgets"] == ["region-select", "station-card"]
    assert changes == ["+ widget region-select", "- widget station-map"]
    with pytest.raises(b.CommandError, match="leaves no origins"):
        merged_entry(OLD, args(remove_origin=["https://app.example"]), KEY, NOW)


def test_replace_sets_exactly_and_allows_a_kind_change():
    with pytest.raises(b.CommandError, match="needs --replace"):
        merged_entry(OLD, args(unscoped=True), KEY, NOW)
    e, changes = merged_entry(OLD, args(replace=True, unscoped=True, origin=["https://tool.example"],
                                        all_widgets=True), KEY, NOW)
    assert e["origins"] == ["https://tool.example"] and e["widgets"] == ["*"] and e.get("unscoped")
    assert "tenant" not in e and "  tenant embed -> unscoped embed" in changes


def test_every_widget_stays_every_widget_unless_replaced():
    every = {**OLD, "widgets": ["*"]}
    e, _ = merged_entry(every, args(widget=["station-map"]), KEY, NOW)
    assert e["widgets"] == ["*"]
    with pytest.raises(b.CommandError, match="shows every widget"):
        merged_entry(every, args(remove_widget=["station-map"]), KEY, NOW)


def test_an_origin_is_only_scheme_host_and_port():
    with pytest.raises(b.CommandError, match="scheme://host"):
        merged_entry(None, args(origin=["https://a.example/app"], widget=["w1"], unscoped=True), KEY, NOW)


def test_dashboards_are_added_and_removed_like_widgets():
    new, _ = merged_entry(None, args(origin=["https://app.example"], widget=["a"], tenant=True,
                                     dashboard=["market-explorer"]), KEY, NOW)
    assert new["dashboards"] == ["market-explorer"]
    plain, _ = merged_entry(None, args(origin=["https://app.example"], widget=["a"], tenant=True), KEY, NOW)
    assert plain["dashboards"] == []                       # none unless named
    more, changes = merged_entry(new, args(dashboard=["movement"], remove_dashboard=["market-explorer"]), KEY, NOW)
    assert more["dashboards"] == ["movement"]
    assert "+ dashboard movement" in changes and "- dashboard market-explorer" in changes
    every, _ = merged_entry(OLD, args(all_dashboards=True), KEY, NOW)
    assert every["dashboards"] == ["*"]
    with pytest.raises(b.CommandError):
        merged_entry(every, args(remove_dashboard=["movement"]), KEY, NOW)
