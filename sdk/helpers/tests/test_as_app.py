"""run_as_app: notebook code run as the app server would run it (the helpers with PLAYGROUND_AS_APP=1)."""

import sys
import textwrap
from urllib.parse import unquote

import pytest

import playground_helpers as ph
from playground_helpers import _bao

from .test_credentials import mock_source, s3, sandbox


@pytest.fixture
def as_app(notebook, monkeypatch):
    monkeypatch.setenv(_bao.AS_APP_ENV, "1")
    return notebook


def test_the_flag_makes_a_notebook_an_app_with_its_own_login(as_app):
    assert ph.mode() == "app" and _bao.as_app()
    assert _bao.identity().name == "jaco"            # credentials stay the person's
    assert _bao.token() == "user-token"


def test_the_flag_means_nothing_outside_a_notebook(pipeline, monkeypatch):
    monkeypatch.setenv(_bao.AS_APP_ENV, "1")
    assert ph.mode() == "pipeline" and not _bao.as_app()


def test_sources_work_and_team_writes_are_refused_as_on_the_app_server(as_app, requests_mock):
    mock_source(requests_mock)                       # apps read the outside sources and stores
    assert ph.source_creds("crm").kind == "mysql"
    with pytest.raises(ph.PlaygroundError, match="apps can't do this"):
        ph.sandbox_url(shared="team")


def test_the_sandbox_is_read_as_app_view(as_app, requests_mock):
    sandbox(requests_mock, "jaco")
    options = unquote(ph.sandbox_url().split("options=")[1])
    assert options == "-c role=app_view -c search_path=curated,team,public"


def test_only_the_app_buckets_are_open(as_app, requests_mock):
    s3(requests_mock, "playground/s3/jaco")
    fs = ph.s3_filesystem()
    assert fs.split_path("team/x.csv")[0] == "team"
    with pytest.raises(PermissionError, match="apps can't read it"):
        fs.split_path("user-jaco/x.csv")
    import fsspec
    with pytest.raises(PermissionError, match="user-jaco"):
        fsspec.filesystem("playground", skip_instance_cache=True).split_path("playground://user-jaco/x.csv")


def test_duckdb_gets_keys_only_for_the_app_buckets(as_app, requests_mock):
    duckdb = pytest.importorskip("duckdb")
    s3(requests_mock, "playground/s3/jaco")
    con = ph.s3_setup(duckdb.connect())
    which = lambda p: con.execute(f"SELECT name FROM which_secret('{p}', 's3')").fetchall()
    assert which("s3://curated/a.parquet") and which("s3://team/b.parquet")
    assert not which("s3://user-jaco/c.parquet")


def test_run_as_app_reports_the_first_error_with_a_hint(notebook, tmp_path):
    good = tmp_path / "good.py"
    good.write_text("import os\nassert os.environ['PLAYGROUND_AS_APP'] == '1'\nprint('ran')\n")
    assert ph.run_as_app(good).ok
    bad = tmp_path / "bad.py"
    bad.write_text(textwrap.dedent('''
        raise PermissionError('permission denied for schema jaco')
    '''))
    run = ph.run_as_app(bad)
    assert not run.ok and run.error == "PermissionError: permission denied for schema jaco"
    assert "curated and team" in run.hint and "FAILED" in str(run) and "hint:" in str(run)


def test_the_error_line_is_the_exception_not_trailing_context():
    from playground_helpers.apps import _error_line
    psycopg = ("Traceback (most recent call last):\n  File \"app.py\", line 9, in <module>\n"
               "psycopg.errors.InsufficientPrivilege: permission denied for schema jaco\n"
               "LINE 1: SELECT * FROM jaco.fruit_counts LIMIT 5\n                      ^\n")
    assert _error_line(psycopg) == "psycopg.errors.InsufficientPrivilege: permission denied for schema jaco"
    assert _error_line("Traceback ...\nValueError: nope\n") == "ValueError: nope"
