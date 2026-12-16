"""publish-projects and unpublish-projects against a fake Gitea (main as a dict)."""

import argparse
import base64
import hashlib

import pytest

from playgroundctl import backends as b
from playgroundctl import widgets as w


class FakeGitea:
    def __init__(self, files: dict[str, bytes]):
        self.main = dict(files)
        self.commits: list[list[dict]] = []

    @staticmethod
    def sha(data: bytes) -> str:
        return hashlib.sha1(data).hexdigest()

    def api(self, token, method, path, body=None):
        assert token == "bot-token"
        if method == "GET" and path.endswith("/branches/main"):
            return 200, {"name": "main"}
        if method == "GET" and "/contents/" in path:
            rel = path.split("/contents/", 1)[1].split("?", 1)[0]
            if rel not in self.main:
                return 404, None
            data = self.main[rel]
            return 200, {"sha": self.sha(data), "content": base64.b64encode(data).decode()}
        if method == "POST" and path.endswith("/contents"):
            for op in body["files"]:
                have = self.main.get(op["path"])
                if op["operation"] == "create" and have is not None:
                    return 422, {"message": "file already exists"}
                if op["operation"] in ("update", "delete") and (have is None or op["sha"] != self.sha(have)):
                    return 409, {"message": "sha does not match"}
            for op in body["files"]:
                if op["operation"] == "delete":
                    del self.main[op["path"]]
                else:
                    self.main[op["path"]] = base64.b64decode(op["content"])
            self.commits.append(body["files"])
            return 201, {"commit": {"sha": "abcdef0123456789"}}
        raise AssertionError(f"unexpected {method} {path}")


@pytest.fixture
def gitea(monkeypatch):
    fake = FakeGitea({"widgets/scopes.py": b"# the team's\n", "widgets/demo_card.py": b"old\n"})
    monkeypatch.setattr(w, "bot_api", fake.api)
    monkeypatch.setattr(b, "kv_get", lambda path: {"token": "bot-token"})
    monkeypatch.setattr(b, "gitea_deployed", lambda: True)
    return fake


@pytest.fixture
def demo_set(tmp_path):
    root = tmp_path / "demo" / "projects"
    (root / "widgets").mkdir(parents=True)
    (root / "widgets" / "demo_card.py").write_text("new\n")
    (root / "widgets" / "scopes_demo.py").write_text("# demo scopes\n")
    (root / "widgets" / "__pycache__").mkdir()
    (root / "widgets" / "__pycache__" / "x.pyc").write_bytes(b"\0")
    return root


def args(**kw):
    return argparse.Namespace(**{"paths": ["widgets"], "src": None, "update": False, **kw})


def test_publish_from_a_set_adds_only_missing_files(gitea, demo_set):
    w.cmd_publish_projects(args(src=str(demo_set)))
    assert gitea.main["widgets/scopes_demo.py"] == b"# demo scopes\n"
    assert gitea.main["widgets/demo_card.py"] == b"old\n"          # there already: left alone
    assert [o["operation"] for o in gitea.commits[0]] == ["create"]
    assert not any("__pycache__" in p for p in gitea.main)


def test_update_replaces_the_sets_changed_files_and_nothing_else(gitea, demo_set):
    w.cmd_publish_projects(args(src=str(demo_set), update=True))
    assert gitea.main["widgets/demo_card.py"] == b"new\n"
    assert gitea.main["widgets/scopes.py"] == b"# the team's\n"    # not in the set: untouched
    w.cmd_publish_projects(args(src=str(demo_set), update=True))   # again: nothing to do
    assert len(gitea.commits) == 1


def test_update_brings_main_up_to_date_with_projects(gitea, tmp_path, monkeypatch):
    seed = tmp_path / "seed"
    (seed / "projects" / "widgets").mkdir(parents=True)
    (seed / "projects" / "widgets" / "scopes.py").write_text("# the repo's, newer\n")
    monkeypatch.setenv("PLAYGROUND_SEED_ROOT", str(seed))
    monkeypatch.chdir(tmp_path)
    w.cmd_publish_projects(args(update=True))
    assert gitea.main["widgets/scopes.py"] == b"# the repo's, newer\n"
    assert gitea.main["widgets/demo_card.py"] == b"old\n"            # only on main: left alone


def test_unpublish_removes_only_the_sets_files(gitea, demo_set):
    w.cmd_publish_projects(args(src=str(demo_set)))
    w.cmd_unpublish_projects(args(src=str(demo_set)))
    assert gitea.main == {"widgets/scopes.py": b"# the team's\n"}
    w.cmd_unpublish_projects(args(src=str(demo_set)))               # again: nothing on main
    assert len(gitea.commits) == 2


def test_a_missing_set_folder_is_an_error(gitea, tmp_path):
    with pytest.raises(b.CommandError, match="no such folder"):
        w.cmd_publish_projects(args(src=str(tmp_path / "nope")))


def test_other_commands_may_call_it_with_paths_only(gitea, monkeypatch, tmp_path):
    """bootstrap-ci publishes its workflow with argparse.Namespace(paths=[...]) and nothing else."""
    (tmp_path / "projects" / ".gitea").mkdir(parents=True)
    (tmp_path / "projects" / ".gitea" / "ci.yaml").write_text("on: push\n")
    monkeypatch.setenv("PLAYGROUND_SEED_ROOT", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    w.cmd_publish_projects(argparse.Namespace(paths=[".gitea/ci.yaml"]))
    assert gitea.main[".gitea/ci.yaml"] == b"on: push\n"
