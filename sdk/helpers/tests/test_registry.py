"""Sources and stores registered with `playgroundctl add-source` / `add-store`."""

import pytest

import playground_helpers as ph

from .conftest import BAO

WAREHOUSE = {"kind": "postgres", "host": "db.example.com", "port": "5432", "database": "dw",
             "username": "reader", "password": "p@ss", "sslmode": "require"}
PARTNER = {"kind": "s3", "endpoint": "https://s3.eu-west-1.amazonaws.com", "region": "eu-west-1",
           "bucket": "partner-data", "prefix": "exports/", "url_style": "vhost",
           "access_key_id": "AKX", "secret_access_key": "s'x"}


def kv(requests_mock, path, data):
    return requests_mock.get(f"{BAO}/v1/kv/data/{path}", json={"data": {"data": data}})


def kv_list(requests_mock, folder, keys):
    requests_mock.register_uri("LIST", f"{BAO}/v1/kv/metadata/{folder}", json={"data": {"keys": keys}})


class Con:
    def __init__(self):
        self.statements = []

    def execute(self, sql):
        self.statements.append(sql)


def test_registered_source(notebook, requests_mock):
    m = kv(requests_mock, "playground/sources/warehouse", WAREHOUSE)
    c = ph.source_creds("warehouse")
    assert m.last_request.headers["X-Vault-Token"] == "user-token"
    assert (c.host, c.port, c.database, c.username) == ("db.example.com", 5432, "dw", "reader")
    assert c.url == "postgresql+psycopg://reader:p%40ss@db.example.com:5432/dw?sslmode=require"
    assert c.dsn == "postgresql://reader:p%40ss@db.example.com:5432/dw?sslmode=require"
    assert c.expires_at == 0.0
    ph.source_creds("warehouse")
    assert m.call_count == 1          # cached


def test_verify_full_uses_the_system_cas(notebook, requests_mock):
    kv(requests_mock, "playground/sources/warehouse", {**WAREHOUSE, "sslmode": "verify-full"})
    assert ph.source_creds("warehouse").dsn.endswith("?sslmode=verify-full&sslrootcert=system")


def test_list_sources_lists_the_registered(notebook, requests_mock):
    kv_list(requests_mock, "playground/sources", ["warehouse"])
    assert ph.list_sources() == ["warehouse"]


def test_apps_cannot_list_sources(app, requests_mock):
    requests_mock.register_uri("LIST", f"{BAO}/v1/kv/metadata/playground/sources", status_code=403, json={})
    with pytest.raises(ph.PlaygroundError, match="can't see registered sources"):
        ph.list_sources()


def test_store_setup_scopes_a_duckdb_secret(pipeline, requests_mock, monkeypatch):
    monkeypatch.setenv("PLAYGROUND_EGRESS_PROXY", "http://egress-proxy.local-infra.svc:3128")
    kv(requests_mock, "playground/stores/partner", PARTNER)
    con = Con()
    assert ph.s3_setup(con, store="partner") is con
    assert con.statements[0] == "LOAD httpfs"
    assert con.statements[1] == "SET http_proxy='egress-proxy.local-infra.svc:3128'"
    secret = con.statements[2]
    assert secret.startswith("CREATE OR REPLACE SECRET store_partner (")
    assert "SCOPE 's3://partner-data'" in secret and "ENDPOINT 's3.eu-west-1.amazonaws.com'" in secret
    assert "USE_SSL true" in secret and "URL_STYLE 'vhost'" in secret
    assert "KEY_ID 'AKX'" in secret and "SECRET 's''x'" in secret


def test_anonymous_store_has_no_keys(notebook, requests_mock):
    kv(requests_mock, "playground/stores/open", {"kind": "s3", "bucket": "public-data", "region": "us-east-1",
                                                 "anonymous": True})
    con = Con()
    ph.s3_setup(con, store="open")
    assert "KEY_ID" not in con.statements[-1]
    assert "ENDPOINT 's3.us-east-1.amazonaws.com'" in con.statements[-1]
    opts = ph.s3_storage_options("open")
    assert opts["anon"] is True and "key" not in opts


def test_store_storage_options_use_the_proxy(notebook, requests_mock, monkeypatch):
    monkeypatch.setenv("PLAYGROUND_EGRESS_PROXY", "http://proxy:3128")
    kv(requests_mock, "playground/stores/partner", PARTNER)
    opts = ph.s3_storage_options("partner")
    assert opts["key"] == "AKX"
    assert opts["client_kwargs"] == {"endpoint_url": "https://s3.eu-west-1.amazonaws.com", "region_name": "eu-west-1"}
    assert opts["config_kwargs"]["proxies"] == {"http": "http://proxy:3128", "https": "http://proxy:3128"}
    assert opts["config_kwargs"]["s3"]["addressing_style"] == "virtual"


def test_store_path(notebook, requests_mock):
    kv(requests_mock, "playground/stores/partner", PARTNER)
    assert ph.store_path("partner", "2026", "*.parquet") == "s3://partner-data/exports/2026/*.parquet"


def test_unknown_store(notebook, requests_mock):
    requests_mock.get(f"{BAO}/v1/kv/data/playground/stores/nope", status_code=404, json={"errors": []})
    requests_mock.register_uri("LIST", f"{BAO}/v1/kv/metadata/playground/stores", status_code=404, json={})
    with pytest.raises(ph.PlaygroundError, match="registered stores: none"):
        ph.s3_setup(Con(), store="nope")
