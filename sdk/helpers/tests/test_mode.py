import pytest

import playground_helpers as ph

from .conftest import sa_jwt


def test_notebook_when_bao_token_exists(notebook):
    assert ph.mode() == "notebook"
    ident = ph.identity()
    assert (ident.name, ident.sandbox_role, ident.s3_kv_path) == ("jaco", "jaco", "playground/s3/jaco")


def test_pipeline_from_service_account(pipeline):
    assert ph.mode() == "pipeline"
    ident = ph.identity()
    assert (ident.sandbox_role, ident.s3_kv_path) == ("pipelines", "playground/services/s3/pipelines")


def test_app_from_service_account(app):
    assert ph.mode() == "app"
    assert ph.identity().sandbox_role == "apps_reader"


def test_widget_from_service_account(isolated):
    (isolated / "sa-token").write_text(sa_jwt("widgets"))
    assert ph.mode() == "widget"
    ident = ph.identity()
    assert (ident.name, ident.sandbox_role, ident.s3_kv_path) == (
        "widgets", "widgets_reader", "playground/services/s3/widgets")


def test_notebook_token_wins_over_service_account(notebook):
    (notebook / "sa-token").write_text(sa_jwt("dagster-run"))
    assert ph.mode() == "notebook"


def test_unknown_service_account_is_an_error(isolated):
    (isolated / "sa-token").write_text(sa_jwt("default"))
    with pytest.raises(ph.PlaygroundError, match="'default'"):
        ph.mode()


def test_nothing_at_all_is_an_error(isolated):
    with pytest.raises(ph.PlaygroundError, match="Can't tell where"):
        ph.mode()


def test_mode_override(isolated, monkeypatch):
    monkeypatch.setenv("PLAYGROUND_MODE", "app")
    assert ph.mode() == "app"
    monkeypatch.setenv("PLAYGROUND_MODE", "widget")
    assert ph.mode() == "widget"
    monkeypatch.setenv("PLAYGROUND_MODE", "root")
    with pytest.raises(ph.PlaygroundError):
        ph.mode()


def test_notebook_needs_a_username(notebook, monkeypatch):
    monkeypatch.delenv("JUPYTERHUB_USER")
    with pytest.raises(ph.PlaygroundError, match="JUPYTERHUB_USER"):
        ph.identity()
