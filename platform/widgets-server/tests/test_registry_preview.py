"""A branch preview's widgets: every .py and .md under widgets/, subfolders too (a group's widgets and their
helpers), and nothing that could land outside the preview's folder."""

from pathlib import Path

from playground_widgets_server.registry import preview_path


def test_a_preview_takes_widgets_in_folders():
    assert preview_path("projects-abc/widgets/scopes.py") == Path("scopes.py")
    assert preview_path("projects-abc/widgets/demo/products/category_flow.py") == Path("demo/products/category_flow.py")
    assert preview_path("projects-abc/widgets/demo/_common.py") == Path("demo/_common.py")
    assert preview_path("projects-abc/widgets/README.md") == Path("README.md")


def test_a_preview_leaves_out_everything_else():
    assert preview_path("projects-abc/apps/region_app.py") is None
    assert preview_path("projects-abc/widgets/data.parquet") is None
    assert preview_path("projects-abc/widgets") is None
    assert preview_path("projects-abc/widgets/../../etc/evil.py") is None
    assert preview_path("/projects-abc/widgets/x.py") is None
