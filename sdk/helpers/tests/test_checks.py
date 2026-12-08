"""check(), run_asset() and target_schema(): test apps, widgets and pipeline assets as the platform runs them."""

import textwrap

import pytest

import playground_helpers as ph


def project(tmp_path, files: dict[str, str]):
    """A projects-like tree: pipelines/pipelines/{__init__,sandbox}.py, assets/, widgets/, apps/."""
    for rel, text in {"pipelines/pipelines/__init__.py": "", "pipelines/pipelines/assets/__init__.py": "",
                      "pipelines/pipelines/sandbox.py": "SCHEMA_NOTE = 'from the package'\n", **files}.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(text))
    return tmp_path


def test_target_schema_is_yours_in_a_notebook(notebook):
    assert ph.target_schema() == "jaco" and ph.target_schema("entitlements") == "jaco"


def test_target_schema_in_a_pipeline(pipeline):
    assert ph.target_schema() == "curated" and ph.target_schema("entitlements") == "entitlements"


def test_run_asset_materialises_with_metadata_and_relative_imports(notebook, tmp_path):
    root = project(tmp_path, {"pipelines/pipelines/assets/counts.py": '''
        import dagster as dg
        from playground_helpers import target_schema
        from ..sandbox import SCHEMA_NOTE

        @dg.asset
        def counts() -> dg.MaterializeResult:
            return dg.MaterializeResult(metadata={"rows": 3, "schema": target_schema(), "note": SCHEMA_NOTE})
    '''})
    out = ph.run_asset(root / "pipelines/pipelines/assets/counts.py")
    assert out.ok, str(out)
    assert "rows=3" in out.summary and "schema=jaco" in out.summary and "your schema 'jaco'" in out.summary
    assert str(out).startswith("ok: assets/counts.py materialised as Dagster would run it")


def test_run_asset_reports_the_line_and_a_hint(notebook, tmp_path):
    root = project(tmp_path, {"pipelines/pipelines/assets/bad.py": '''
        import dagster as dg

        @dg.asset
        def bad():
            raise PermissionError("permission denied for schema curated")
    '''})
    out = ph.run_asset(root / "pipelines/pipelines/assets/bad.py")
    assert not out.ok and out.error == "PermissionError: permission denied for schema curated"
    assert out.where == "bad.py:6" and "target_schema()" in out.hint
    assert "FAILED as Dagster would run it" in str(out) and "bad.py:6: PermissionError" in str(out)


def test_run_asset_picks_from_several_and_partitions(notebook, tmp_path):
    root = project(tmp_path, {
        "pipelines/pipelines/assets/base.py": '''
            import dagster as dg

            @dg.asset
            def base(): return dg.MaterializeResult()
        ''',
        "pipelines/pipelines/assets/two.py": '''
            import dagster as dg
            from .base import base          # a dependency, not one of this file's assets

            P = dg.StaticPartitionsDefinition(["m1", "m2"])

            @dg.asset(deps=[base])
            def one(): return dg.MaterializeResult(metadata={"n": 1})

            @dg.asset(partitions_def=P)
            def per_match(context: dg.AssetExecutionContext):
                return dg.MaterializeResult(metadata={"key": context.partition_key})
        '''})
    f = root / "pipelines/pipelines/assets/two.py"
    several = ph.run_asset(f)
    assert not several.ok and "has 2 assets: one, per_match" in several.error and "::<asset name>" in several.hint
    assert ph.run_asset(f"{f}::one").ok
    last = ph.run_asset(f"{f}::per_match")
    assert last.ok and "key=m2" in last.summary and "partition m2 (the last of 2" in last.summary
    assert "key=m1" in ph.run_asset(f"{f}::per_match", partition="m1").summary
    assert not ph.run_asset(f"{f}::per_match", partition="m9").ok


def test_an_import_error_is_an_outcome_not_an_exception(notebook, tmp_path):
    root = project(tmp_path, {"pipelines/pipelines/assets/broken.py": "import dagster as dg\nimport not_a_package\n"})
    out = ph.run_asset(root / "pipelines/pipelines/assets/broken.py")
    assert not out.ok and "No module named 'not_a_package'" in out.error and out.where == "broken.py:2"
    assert "pipeline image" in out.hint


def test_check_picks_the_test_from_the_folder(notebook, tmp_path):
    root = project(tmp_path, {
        "pipelines/pipelines/assets/counts.py": "import dagster as dg\n@dg.asset\ndef counts(): return dg.MaterializeResult()\n",
        "apps/hello.py": "print('hi')\n",
        "widgets/hello.py": '''
            from playground_helpers.widgets import Empty, Text, widget

            @widget(title="Hello", name="hello-check", params={})
            def hello():
                return Text("hi")

            @widget(title="Broken", name="broken-check", params={})
            def broken():
                raise ValueError("no such column")
        ''',
        "notes/readme.py": "",
    })
    assert ph.check(root / "pipelines/pipelines/assets/counts.py").kind == "asset"
    app = ph.check(root / "apps/hello.py")
    assert app.ok and app.kind == "app" and isinstance(app, ph.AppRun)
    w = ph.check(f"{root}/widgets/hello.py::hello-check")
    assert w.ok and w.kind == "widget" and "hello-check" in w.summary and "<iframe" in w.preview
    bad = ph.check(f"{root}/widgets/hello.py::broken-check")
    assert not bad.ok and bad.error == "ValueError: no such column" and bad.where == "hello.py:10"
    assert "<iframe" not in bad._repr_html_()
    with pytest.raises(ph.PlaygroundError, match="apps/, widgets/ or pipelines/"):
        ph.check(root / "notes/readme.py")


def test_run_asset_refuses_outside_a_notebook(pipeline, tmp_path):
    with pytest.raises(ph.PlaygroundError, match="runs in a notebook"):
        ph.run_asset(tmp_path / "x.py")


def test_a_picture_shows_as_png_and_explains_itself():
    from playground_helpers.widgets._shot import Shot
    s = Shot(b"\x89PNG fake", 720, 400, "light theme, ready")
    bundle = s._repr_mimebundle_()
    assert set(bundle) == {"image/png", "text/plain"} and s._mime_()[0] == "image/png"
    assert "720x400px" in repr(s) and "light theme, ready" in repr(s)


def test_only_widget_outcomes_have_pictures(notebook, tmp_path):
    root = project(tmp_path, {"apps/hello.py": "print('hi')\n"})
    with pytest.raises(ph.PlaygroundError, match="pictures are for widgets"):
        ph.check(root / "apps/hello.py").png()


def test_a_widget_page_document_carries_the_theme():
    from playground_helpers.widgets._run import Result
    r = Result({"widget": "x", "title": "X", "blocks": [], "warnings": []}, 1)
    doc = r.document("dark", "#111418")
    assert 'theme="dark"' in doc and "background:#111418" in doc and "embed.js" in doc
    assert "srcdoc=" in r.html() and "theme=&quot;auto&quot;" in r.html()
