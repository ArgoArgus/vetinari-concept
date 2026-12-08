"""describe(): readable structure plus the team's notes; deliver(): a branch, a commit and a pull request."""

import subprocess

import pytest

import playground_helpers as ph
from playground_helpers import _deliver as dl, _describe


def test_row_counts_and_long_values_read_well():
    assert _describe._rows(None) == "rows ?" and _describe._rows(-1) == "rows ?"
    assert _describe._rows(42) == "~42 rows" and _describe._rows(237_200) == "~237.2k rows"
    assert _describe._short("x" * 100).endswith("…") and len(_describe._short("x" * 100)) == _describe.WIDTH
    assert _describe._short(b"\x00" * 30) == "<30 bytes>"


def test_notes_come_from_the_catalog_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(_describe, "NOTES", tmp_path)
    assert "add what you learn to ~/projects/catalog/warehouse.md" in _describe._notes("warehouse")[0]
    (tmp_path / "warehouse.md").write_text("Country = split_part(iso3166_2, '-', 1).\n")
    assert _describe._notes("warehouse") == ["notes (~/projects/catalog/warehouse.md):",
                                             "  Country = split_part(iso3166_2, '-', 1)."]


def test_a_description_is_text_for_agents_and_data_for_code():
    d = _describe.Description("t", ["a", "b"], {"k": 1})
    assert str(d) == repr(d) == "t\na\nb" and d.data == {"k": 1} and d._repr_markdown_().startswith("```")


@pytest.fixture
def clone(tmp_path, monkeypatch, notebook):
    origin, work = tmp_path / "origin.git", tmp_path / "projects"
    run = lambda *a, cwd=None: subprocess.run(a, cwd=cwd, check=True, capture_output=True, text=True)
    run("git", "init", "-q", "--bare", "-b", "main", str(origin))
    run("git", "clone", "-q", str(origin), str(work))
    for k, v in (("user.name", "jaco"), ("user.email", "jaco@example.com")):
        run("git", "config", k, v, cwd=work)
    (work / "README.md").write_text("projects\n")
    run("git", "add", "-A", cwd=work); run("git", "commit", "-q", "-m", "start", cwd=work)
    run("git", "push", "-q", "origin", "main", cwd=work)
    monkeypatch.setattr(dl, "PROJECTS", work)
    return work


def test_deliver_commits_only_the_paths_given_and_opens_a_pull_request(clone, requests_mock, monkeypatch):
    monkeypatch.setattr(dl._bao, "read", lambda path: {"data": {"data": {"token": "t0k"}}})
    requests_mock.get(f"{dl.GITEA_API}/pulls", json=[])
    made = requests_mock.post(f"{dl.GITEA_API}/pulls", status_code=201, json={"number": 7})
    (clone / "widgets").mkdir()
    (clone / "widgets" / "hours.py").write_text("x = 1\n")
    (clone / "scratch.txt").write_text("not this\n")
    out = ph.deliver(["widgets/hours.py"], "Outlet hours widget", "Checked with check().")
    assert out.number == 7 and out.branch == "jaco/outlet-hours-widget" and out.url.endswith("/pulls/7")
    assert made.last_request.json() == {"head": "jaco/outlet-hours-widget", "base": "main",
                                        "title": "Outlet hours widget", "body": "Checked with check()."}
    assert made.last_request.headers["Authorization"] == "token t0k"
    shown = subprocess.run(["git", "-C", str(clone), "show", "--stat", "--format=%s", "HEAD"],
                           capture_output=True, text=True).stdout
    assert "widgets/hours.py" in shown and "scratch.txt" not in shown


def test_update_projects_refuses_uncommitted_changes(clone):
    assert "main at" in ph.update_projects()
    (clone / "README.md").write_text("changed\n")
    with pytest.raises(ph.PlaygroundError, match="uncommitted changes"):
        ph.update_projects()
