"""A tenant's own files (docs/tenant-storage-plan.md): widgets say which they need, tenants without them aren't
offered those widgets, tenant_file() reads only the rendering tenant's, and DuckDB gets that tenant's login for
its folder only. No storage: the files are a Scope built here, and DuckDB a recorder."""

from typing import ClassVar

import pytest

from playground_helpers import tenant_path
from playground_helpers import widgets as w
from playground_helpers.credentials import tenant_name
from playground_helpers.widgets import _scope, _tenant_files

FLEET = ("fleet.csv", 120, "2026-12-17T08:00:00+00:00")
SUMMIT = w.Scope(tenant="demo:summit-logistics", name="Summit", version="3", grants={"region": ("*",)},
                 data_schema="tenant_demo_summit_logistics", files=(FLEET, ("exports/2026-12.parquet", 9, "")))
HARBOR = w.Scope(tenant="demo:harbor-foods", name="Harbor", version="3", grants={"region": ("*",)},
                 data_schema="tenant_demo_harbor_foods")


SEEN: list = []


@w.widget(title="Fleet", tenant=True, tenant_files=["fleet.csv"], params={})
def fleet():
    SEEN[:] = [w.tenant_file("fleet.csv"), [f["name"] for f in w.tenant_files()]]
    return w.Kpi({"n": len(SEEN[1])}, value="n")


@w.widget(title="Any tenant", tenant=True, params={})
def anyone():
    return w.Text("x")


def test_names_follow_the_databases_tenant_name():
    # entitlements.tenant_name() in the sandbox gives these (sandbox-bootstrap.sql)
    assert tenant_name("demo:summit-logistics") == "tenant_demo_summit_logistics"
    assert tenant_name("check-a-82c65b") == "tenant_check_a_82c65b"
    assert tenant_name("Acme Ltd.") == "tenant_acme_ltd_"
    assert len(tenant_name("x" * 100)) == 63
    assert tenant_path("demo:harbor-foods", "stores.csv") == "playground://tenants/tenant_demo_harbor_foods/stores.csv"


def test_a_widget_says_which_files_it_needs():
    assert fleet.__widget__.tenant_files == ("fleet.csv",)
    assert fleet.__widget__.describe()["tenant_files"] == ["fleet.csv"]
    with pytest.raises(ValueError, match="needs tenant=True"):
        w.widget(title="x", name="xx", tenant_files=["a.csv"], params={})(lambda: None)
    for bad in (["../other/a.csv"], ["/a.csv"], ["dir/"], "a.csv"):
        with pytest.raises(ValueError):
            w.widget(title="x", name="xx", tenant=True, tenant_files=bad, params={})(lambda: None)


def test_tenants_without_the_files_are_not_offered_the_widget():
    meta = fleet.__widget__.describe()
    assert SUMMIT.usable("fleet", meta) and not HARBOR.usable("fleet", meta)
    assert HARBOR.usable("anyone", anyone.__widget__.describe())
    with pytest.raises(_scope.NotForTenants, match="fleet.csv"):
        w.render(fleet.__widget__, {}, scope=HARBOR)


def test_a_render_reads_its_own_tenants_files():
    assert w.render(fleet.__widget__, {}, scope=SUMMIT)["blocks"]
    assert SEEN == ["s3://tenants/tenant_demo_summit_logistics/fleet.csv", ["fleet.csv", "exports/2026-12.parquet"]]
    token = _scope._set(SUMMIT)
    try:
        with pytest.raises(_scope.NotForTenants, match="no file 'stores.csv'"):
            w.tenant_file("stores.csv")
        with pytest.raises(w.WidgetError):
            w.tenant_file("../tenant_demo_harbor_foods/stores.csv")
    finally:
        _scope._reset(token)
    with pytest.raises(w.WidgetError, match="only there in a tenant render"):
        w.tenant_files()


def test_the_cache_key_changes_with_the_files_and_scopes_round_trip():
    assert HARBOR.fingerprint == "demo:harbor-foods@3"
    assert SUMMIT.fingerprint.startswith("demo:summit-logistics@3#")
    newer = w.Scope.from_json({**SUMMIT.to_json(), "files": [["fleet.csv", 121, "later"]]})
    assert w.Scope.from_json(newer.to_json()) == newer and newer.fingerprint != SUMMIT.fingerprint
    assert w.Scope.from_json(SUMMIT.to_json()) == SUMMIT


def test_a_notebook_refuses_other_tenants_files_as_the_server_would():
    urls = {"s3://tenants/tenant_demo_summit_logistics/fleet.csv", "s3://tenants/tenant_demo_harbor_foods/x.csv",
            "s3://curated/a.parquet"}
    assert _tenant_files.outside(urls, SUMMIT) == ["s3://tenants/tenant_demo_harbor_foods/x.csv"]
    assert len(_tenant_files.outside(urls, None)) == 2            # an internal render reads no tenant files


class Recorder:
    def __init__(self):
        self.sql = []

    def execute(self, sql):
        self.sql.append(sql)


def test_duckdb_gets_the_tenants_login_for_its_folder_only(monkeypatch):
    monkeypatch.setattr(_tenant_files, "_notebook", lambda: False)
    monkeypatch.setattr(_tenant_files, "_keys", lambda name: {"key": f"K-{name}", "secret": "S"})
    monkeypatch.setattr(_tenant_files, "_current", None)
    con = Recorder()
    _tenant_files.use(con, SUMMIT)
    _tenant_files.use(con, SUMMIT)                              # the same tenant again: nothing to do
    assert len(con.sql) == 1
    assert "K-tenant_demo_summit_logistics" in con.sql[0]
    assert "SCOPE 's3://tenants/tenant_demo_summit_logistics/'" in con.sql[0]
    _tenant_files.use(con, HARBOR)
    assert "SCOPE 's3://tenants/tenant_demo_harbor_foods/'" in con.sql[1]
    _tenant_files.use(con, None)                                # an internal render: no tenant's login at all
    assert con.sql[2] == "DROP SECRET IF EXISTS tenant_files"


class FakeFs:
    """ls() as s3fs answers it on SeaweedFS: a folder lists its own marker too."""
    TREE: ClassVar = {"tenants/t/": [{"name": "tenants/t/", "type": "file", "size": 0},
                           {"name": "tenants/t/fleet.csv", "type": "file", "size": 5},
                           {"name": "tenants/t/exports", "type": "directory", "size": 0}],
            "tenants/t/exports/": [{"name": "tenants/t/exports/2026.parquet", "type": "file", "size": 9}]}

    def ls(self, path, detail, refresh):
        return self.TREE[path]


def test_files_are_listed_folder_by_folder():
    # (find(detail=True) also asks about the folder itself, which the tenant's login is refused)
    assert dict(_tenant_files._walk(FakeFs(), "tenants/t/")).keys() == {"tenants/t/fleet.csv",
                                                                       "tenants/t/exports/2026.parquet"}
