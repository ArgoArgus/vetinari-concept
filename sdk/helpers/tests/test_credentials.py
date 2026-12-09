import time
from urllib.parse import unquote

import pytest

import playground_helpers as ph
from playground_helpers import credentials

from .conftest import BAO


CRM = {"kind": "mysql", "host": "crm.example.com", "port": "3306", "database": "crm",
       "username": "reader", "password": "p@ss/word", "sslmode": "require"}


def mock_source(requests_mock, name="crm", entry=CRM, status=200):
    body = {"data": {"data": entry}} if status == 200 else {"errors": ["permission denied"]}
    return requests_mock.get(f"{BAO}/v1/kv/data/playground/sources/{name}", status_code=status, json=body)


def test_source_creds_uses_the_notebook_token(notebook, requests_mock):
    m = mock_source(requests_mock)
    creds = ph.source_creds("crm")
    assert m.last_request.headers["X-Vault-Token"] == "user-token"
    assert (creds.host, creds.port, creds.database, creds.kind) == ("crm.example.com", 3306, "crm", "mysql")
    assert creds.username == "reader"
    assert creds["password"] == "p@ss/word"
    # The password is URL-quoted in the SQLAlchemy URL.
    assert creds.url.startswith("mysql+pymysql://reader:p%40ss%2Fword@crm.example.com:3306/crm")
    assert "p@ss" not in repr(creds)


def test_mysql_has_no_libpq_dsn_and_tls_by_default(notebook, requests_mock):
    mock_source(requests_mock)
    c = ph.source_creds("crm")
    assert c.dsn is None
    assert c.ssl == {"check_hostname": False}
    assert c.url.endswith("?ssl_check_hostname=false")


def test_mysql_tls_modes(notebook, requests_mock):
    mock_source(requests_mock, "off", {**CRM, "sslmode": "disable"})
    mock_source(requests_mock, "full", {**CRM, "sslmode": "verify-full"})
    off, full = ph.source_creds("off"), ph.source_creds("full")
    assert off.ssl is None and "?" not in off.url
    assert full.ssl == {"ca": credentials.SYSTEM_CAS, "check_hostname": True}
    assert full.url.endswith(f"?ssl_ca={credentials.SYSTEM_CAS}&ssl_check_hostname=true")


def test_mysql_port_defaults_to_3306(notebook, requests_mock):
    mock_source(requests_mock, entry={k: v for k, v in CRM.items() if k != "port"})
    assert ph.source_creds("crm").port == 3306


def test_unsupported_kind(notebook, requests_mock):
    mock_source(requests_mock, "mssql", {**CRM, "kind": "mssql"})
    with pytest.raises(ph.PlaygroundError, match="don't support"):
        ph.source_creds("mssql")


def test_unknown_source(notebook, requests_mock):
    requests_mock.get(f"{BAO}/v1/kv/data/playground/sources/erp", status_code=404, json={"errors": []})
    requests_mock.register_uri("LIST", f"{BAO}/v1/kv/metadata/playground/sources", status_code=404, json={})
    with pytest.raises(ph.PlaygroundError, match="none \\(register one"):
        ph.source_creds("erp")


def test_denied_read_is_explained(notebook, requests_mock):
    mock_source(requests_mock, status=403)
    with pytest.raises(ph.PlaygroundError, match="denied"):
        ph.source_creds("crm")


def sandbox(requests_mock, role, user=None, password="s3cret'pw", ttl=7776000):
    return requests_mock.get(f"{BAO}/v1/db-sandbox/static-creds/{role}",
                             json={"data": {"username": user or role, "password": password, "ttl": ttl}})


def test_sandbox_url_for_a_person(notebook, requests_mock):
    sandbox(requests_mock, "jaco")
    url = ph.sandbox_url()
    assert url == "postgresql://jaco:s3cret%27pw@sandbox-rw.vetinari.svc:5432/sandbox?sslmode=require"


def test_sandbox_url_shared_team(notebook, requests_mock):
    sandbox(requests_mock, "jaco")
    url = ph.sandbox_url(shared="team", sqlalchemy=True)
    assert url.startswith("postgresql+psycopg://jaco:")
    assert unquote(url.split("options=")[1]) == "-c role=team_writer"


def test_sandbox_url_rejects_other_shared_schemas(notebook):
    with pytest.raises(ph.PlaygroundError):
        ph.sandbox_url(shared="curated")


def test_pipeline_logs_in_with_kubernetes_auth(pipeline, requests_mock):
    m = sandbox(requests_mock, "pipelines")
    assert ph.sandbox_url().startswith("postgresql://pipelines:")
    login = requests_mock.request_history[0]
    assert login.url.endswith("/v1/auth/k8s-playground/login")
    assert login.json()["role"] == "pipelines"
    assert m.last_request.headers["X-Vault-Token"] == "pipeline-token"


def test_app_uses_apps_reader(app, requests_mock):
    sandbox(requests_mock, "apps_reader")
    assert ph.sandbox_url().startswith("postgresql://apps_reader:")
    assert requests_mock.request_history[0].json()["role"] == "apps"


def s3(requests_mock, path):
    return requests_mock.get(f"{BAO}/v1/kv/data/{path}",
                             json={"data": {"data": {"access_key_id": "AKID", "secret_access_key": "se'cret"}}})


def test_s3_storage_options(notebook, requests_mock):
    s3(requests_mock, "playground/s3/jaco")
    opts = ph.s3_storage_options()
    assert opts["key"] == "AKID" and opts["secret"] == "se'cret"
    assert opts["client_kwargs"]["endpoint_url"] == "http://seaweedfs-s3.vetinari.svc:8333"
    assert opts["config_kwargs"]["s3"]["addressing_style"] == "path"


def test_s3_setup_creates_a_duckdb_secret(pipeline, requests_mock):
    s3(requests_mock, "playground/services/s3/pipelines")

    class Con:
        statements = []

        def execute(self, sql):
            self.statements.append(sql)

    con = Con()
    assert ph.s3_setup(con) is con
    assert con.statements[0] == "LOAD httpfs"
    secret = con.statements[1]
    assert "KEY_ID 'AKID'" in secret and "SECRET 'se''cret'" in secret   # quotes escaped
    assert "ENDPOINT 'seaweedfs-s3.vetinari.svc:8333'" in secret
    assert "URL_STYLE 'path'" in secret and "USE_SSL false" in secret


def test_s3_filesystem(notebook, requests_mock):
    s3fs = pytest.importorskip("s3fs")
    s3(requests_mock, "playground/s3/jaco")
    fs = ph.s3_filesystem()
    assert isinstance(fs, s3fs.S3FileSystem)
    assert fs.key == "AKID"
