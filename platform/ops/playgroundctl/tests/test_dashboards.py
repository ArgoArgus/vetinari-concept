"""playgroundctl's dashboard commands: rules from flags, the SQL that finds who a rule matches, publishing."""

import argparse

import pytest

from playgroundctl import backends as b
from playgroundctl import dashboards as d


def args(**kw):
    return argparse.Namespace(**{**dict(tenant=[], provider=None, grant=[], exactly=False), **kw})


def test_rules_from_flags():
    assert d.rule_from(args(provider="m360", grant=["location_type=shop"])) == {
        "provider": "m360", "grants": [{"dimension": "location_type", "value": "shop"}]}
    assert d.rule_from(args(tenant=["b", "a", "a"])) == {"tenants": ["a", "b"]}
    assert d.rule_from(args(grant=["region=north"], exactly=True))["grants"][0]["exactly"] is True
    for bad in (args(), args(grant=["nodimension"]), args(provider="x", exactly=True)):
        with pytest.raises(b.CommandError):
            d.rule_from(bad)
    assert d.describe({"provider": "m360", "grants": [{"dimension": "region", "value": "north", "exactly": True}]}) \
        == "provider m360 and region has north (exactly)"


def test_who_a_rule_matches_now():
    sql = d._matching_sql({"provider": "demo", "grants": [{"dimension": "location_type", "value": "kiosk"}]})
    assert "t.provider = 'demo'" in sql and "g.value IN ('kiosk', '*')" in sql and "t.active" in sql
    exact = d._matching_sql({"grants": [{"dimension": "region", "value": "o'hare", "exactly": True}]})
    assert "g.value IN ('o''hare')" in exact


def test_publishing_adds_a_version_only_when_something_changed():
    sql = d.publish_sql("demo-x", {"title": "X", "audience": "tenant"}, "published", "", "me")
    assert "coalesce((SELECT version FROM last), 0) + 1" in sql and "WHERE NOT EXISTS (SELECT 1 FROM last" in sql
    assert sql.count("BEGIN;") == 1 and sql.strip().endswith("COMMIT;") and "archived_at = NULL" in sql
