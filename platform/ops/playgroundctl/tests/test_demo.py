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
    assert "CREATE EXTENSION IF NOT EXISTS postgis" in sql


def test_the_sandbox_schema_is_like_curated():
    assert "CREATE SCHEMA IF NOT EXISTS demo AUTHORIZATION pipelines" in demo.SANDBOX_SQL
    assert "FOR ROLE pipelines IN SCHEMA demo GRANT SELECT ON TABLES TO PUBLIC" in demo.SANDBOX_SQL


def test_the_bucket_identities_touch_only_the_demo_bucket(kv):
    writer, reader = demo.identities(demo.credentials())
    assert writer.actions() == ["Read:demo", "Write:demo", "List:demo"]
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
