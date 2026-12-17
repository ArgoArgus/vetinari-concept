"""demo-setup's pieces that don't need a cluster: logins, grants, the Secret, idempotence."""

import pytest

from playgroundctl import backends as b
from playgroundctl import demo


@pytest.fixture
def kv(monkeypatch):
    store: dict[str, dict] = {}
    monkeypatch.setattr(b, "kv_get", lambda path: store.get(path))
    monkeypatch.setattr(b, "kv_put", lambda path, data: store.__setitem__(path, dict(data)))
    return store


def test_credentials_are_made_once_and_kept(kv):
    first = demo.credentials()
    assert len(first["reader_password"]) == 32
    assert first["demo-writer"]["access_key"] != first["demo-reader"]["access_key"]
    assert demo.credentials() == first                    # a second run changes nothing
    assert kv[demo.KV] == first


def test_the_reader_login_is_read_only():
    sql = demo.db_sql("pa'ss")
    assert "PASSWORD 'pa''ss'" in sql                     # quoted, not injectable
    assert "default_transaction_read_only = on" in sql
    assert "REVOKE ALL ON DATABASE demo FROM PUBLIC" in sql
    grants = [line for line in sql.splitlines() if line.startswith("GRANT") and "demo_reader" in line]
    privileges = {g.split()[1] for g in grants}           # GRANT <privilege> ON ...
    assert privileges == {"CONNECT", "USAGE", "SELECT"}
    # ... and Martin's two functions, which only read and filter in the database
    assert "GRANT EXECUTE ON FUNCTION public.demo_locations" in sql and "TO demo_reader;" in sql
    assert "auto_publish" not in sql and sql.count("RETURNS bytea") == 3
    assert "w.region = r" in sql and "'fid'" in sql
    assert "l.region = r" in sql and "l.location_type = t" in sql and "m.region = r" in sql
    assert "CREATE EXTENSION IF NOT EXISTS postgis" in sql


def test_the_sandbox_schema_is_like_curated():
    assert "CREATE SCHEMA IF NOT EXISTS demo AUTHORIZATION pipelines" in demo.SANDBOX_SQL
    assert "FOR ROLE pipelines IN SCHEMA demo GRANT SELECT ON TABLES TO PUBLIC" in demo.SANDBOX_SQL


def test_the_bucket_identities_touch_only_the_demo_bucket_and_the_demo_tenants_folders(kv):
    writer, reader = demo.identities(demo.credentials())
    assert writer.actions() == ["Read:demo", "Write:demo", "List:demo",
                                "Read:demo-images", "Write:demo-images", "List:demo-images",
                                # the demo tenants' own files, written (not read or listed) as staff upload them
                                "Write:tenants/tenant_demo_summit_logistics/*",
                                "Write:tenants/tenant_demo_harbor_foods/*"]
    assert reader.actions() == ["Read:demo", "List:demo"]


def test_the_writer_secret_carries_the_writer_keys_only(kv):
    creds = demo.credentials()
    s = demo.writer_secret(creds)["stringData"]
    assert s["AWS_ACCESS_KEY_ID"] == creds["demo-writer"]["access_key"]
    assert creds["demo-reader"]["secret_key"] not in s.values()
    assert s["S3_BUCKET"] == "demo"


def test_registration_is_skipped_only_when_it_matches(kv):
    creds = demo.credentials()
    assert not demo.source_registered(creds) and not demo.store_registered(creds)
    kv["playground/sources/demo"] = {"host": "demo-db-rw.vetinari.svc", "username": "demo_reader",
                                     "password": creds["reader_password"], "database": "demo"}
    kv["playground/stores/demo"] = {"endpoint": demo.S3_ENDPOINT, "bucket": "demo",
                                    "access_key_id": creds["demo-reader"]["access_key"],
                                    "secret_access_key": creds["demo-reader"]["secret_key"]}
    assert demo.source_registered(creds) and demo.store_registered(creds)
    kv["playground/sources/demo"]["password"] = "stale"
    assert not demo.source_registered(creds)


def test_add_commands_get_the_secret_on_stdin(monkeypatch):
    seen = {}
    demo._with_stdin("s3cret", lambda a: seen.update(line=__import__("sys").stdin.readline()), demo.source_args())
    assert seen["line"] == "s3cret\n"


class FakeWeed:
    """s3.configure for the anonymous identity: add actions, or delete the identity."""
    def __init__(self, actions):
        self.ids = {"anonymous": {"name": "anonymous", "actions": list(actions)}} if actions is not None else {}

    def identities(self):
        return self.ids

    def weed(self, cmd):
        parts = cmd.split()
        if "-delete" in parts:
            self.ids.pop("anonymous", None)
        else:
            acts = parts[parts.index("-actions") + 1].split(",")
            have = self.ids.setdefault("anonymous", {"name": "anonymous", "actions": []})["actions"]
            have += [a for a in acts if a not in have]
        return ""


@pytest.mark.parametrize("before", [None, [], ["Read:somebody-elses"]])
def test_anonymous_gets_read_on_the_pictures_alone_and_loses_only_that(monkeypatch, before):
    fake = FakeWeed(before)
    monkeypatch.setattr(b, "s3_identities", fake.identities)
    monkeypatch.setattr(b, "weed", fake.weed)
    assert demo.ensure_anonymous_read() == "added"
    assert demo.ensure_anonymous_read() == "unchanged"
    assert set(fake.ids["anonymous"]["actions"]) == set(before or []) | {"Read:demo-images"}
    assert demo.drop_anonymous_read() == "removed"
    assert (fake.ids.get("anonymous") or {}).get("actions", []) == (before or [])
    assert demo.drop_anonymous_read() == "not there"


def test_the_demo_files_are_published_from_projects(tmp_path, monkeypatch):
    monkeypatch.setenv("PLAYGROUND_SEED_ROOT", str(tmp_path))
    a = demo.publish_args(demo.files_root())
    assert a.paths == demo.DEMO_FILES and a.update and a.src == str(tmp_path / "projects")
    monkeypatch.delenv("PLAYGROUND_SEED_ROOT")
    assert str(demo.files_root()) == "projects"
    import pathlib
    root = pathlib.Path(__file__).parents[4] / "projects"
    assert all((root / f).exists() for f in demo.DEMO_FILES)
    assert len(list((root / "widgets" / "demo").rglob("*.py"))) > 20       # the widgets, one per file, and helpers
    assert not any((root / f).exists() for f in demo.RETIRED_FILES)      # taken off main, gone from here too


def test_the_automation_sensor_is_started_once_it_exists(monkeypatch):
    states = iter([{"__typename": "SensorNotFoundError"}, {"__typename": "Sensor", "sensorState": {"status": "STOPPED"}}])
    calls = []

    def gql(query, **v):
        calls.append(query.split("(")[0].strip())
        if query.startswith("mutation"):
            return {"startSensor": {"__typename": "Sensor", "sensorState": {"status": "RUNNING"}}}
        return {"sensorOrError": next(states)}

    monkeypatch.setattr(demo, "dagster_gql", gql)
    monkeypatch.setattr(demo.time, "sleep", lambda s: None)
    assert demo.start_automation() == "started"
    assert calls == ["query", "query", "mutation"]
    monkeypatch.setattr(demo, "dagster_gql", lambda q, **v: {"sensorOrError": {"__typename": "Sensor",
                                                                                 "sensorState": {"status": "RUNNING"}}})
    assert demo.start_automation() == "running"


def test_the_embeds_are_fixed_demo_keys_and_the_tenant_one_serves_only_demo_tenants(monkeypatch):
    import re
    monkeypatch.setattr(b, "DOMAIN", "playground.localhost")
    internal, tenants = demo.embed_args("demo-internal"), demo.embed_args("demo-tenants")
    for a in (internal, tenants):
        assert re.fullmatch(r"pgw_[A-Za-z0-9]{24}", a.key) and a.replace and not a.rotate_secret
        assert a.origin == ["https://demo.playground.localhost"] and all(w.startswith("demo-") for w in a.widget)
    assert internal.unscoped and not internal.tenant and "demo-locations-admin" in internal.widget
    assert tenants.tenant and tenants.tenants == ["demo:*"] and "demo-locations-admin" not in tenants.widget
    assert tenants.secret_to == "vetinari/demo-tenants-embed"


def test_removal_touches_only_demo_tenants():
    sql = demo.TENANTS_REMOVE_SQL
    assert sql.count("provider = 'demo' AND tenant_id LIKE 'demo:%'") == 2
    assert "governed_columns" not in sql



def test_martin_logs_in_as_the_read_only_reader(kv):
    creds = demo.credentials()
    url = demo.martin_secret(creds)["stringData"]["DATABASE_URL"]
    assert url.startswith("postgresql://demo_reader:") and "demo-db-rw.vetinari.svc" in url
    assert creds["reader_password"] in url and url.endswith("sslmode=require")


def test_the_chart_hook_updates_the_cluster_from_the_repo(tmp_path):
    (tmp_path / "widgets").mkdir()
    assert demo.publish_args(tmp_path).update is True
    assert demo.publish_args(tmp_path, update=False).update is False
    import pathlib
    hook = pathlib.Path(__file__).parents[4] / "charts/vetinari-demo/files/scripts/demo-publish.sh"
    assert "--add-only" not in hook.read_text() and "demo-publish" in hook.read_text()


def test_the_demo_dashboards_ship_with_their_rules_and_embeds():
    from pathlib import Path
    root = Path(__file__).parents[4] / "demo" / "dashboards"
    assert {p.stem for p in root.glob("*.json")} == set(demo.DASHBOARDS)
    assert all(n.startswith("demo-") for n in demo.DASHBOARDS)
    import json
    audience = {n: json.loads((root / f"{n}.json").read_text())["audience"] for n in demo.DASHBOARDS}
    assert set(demo.EMBEDS["demo-tenants"]["dashboards"]) == {n for n, a in audience.items() if a == "tenant"}
    assert all(audience[n] == "internal" for n in demo.EMBEDS["demo-internal"]["dashboards"])
    assert not demo.DASHBOARDS["demo-operations"]                       # internal: no rules
    args = demo.embed_args("demo-tenants")
    assert args.dashboard == ["demo-market-explorer", "demo-market-map", "demo-movement", "demo-category-pulse",
                              "demo-fleet", "demo-targets"]
    assert not args.all_dashboards and {"demo-market-map", "demo-market-area"} <= set(args.widget)
    assert {"demo-product-pulse", "demo-location-range"} <= set(args.widget)
