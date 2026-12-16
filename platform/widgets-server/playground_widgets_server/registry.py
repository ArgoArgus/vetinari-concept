"""Which widgets exist: main (from git-sync's checkout) and branch previews
(fetched from Gitea on demand for signed-in gallery users)."""

from __future__ import annotations

import asyncio
import io
import logging
import os
import re
import shutil
import tarfile
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from .pool import Pool

log = logging.getLogger("widgets.registry")

GIT_ROOT = Path(os.environ.get("WIDGETS_GIT_ROOT", "/git/repo/current"))
PREVIEW_ROOT = Path(os.environ.get("WIDGETS_PREVIEW_ROOT", "/previews"))
GITEA = os.environ.get("GITEA_URL", "http://gitea.vetinari.svc:3000").rstrip("/")
REPO = os.environ.get("GITEA_REPO", "playground/projects")
KEEP_PREVIEWS = 10
DESCRIBE_TIMEOUT = 60.0
REF = re.compile(r"^(pr/\d+|[A-Za-z0-9._/-]{1,200})$")



def preview_path(member: str) -> Path | None:
    """Where an archive member goes under a preview's widgets/ folder: <repo>/widgets/<path>.py or .md, in
    subfolders too (a group's widgets and helpers); None for anything else or a path that could leave the folder."""
    parts = Path(member).parts
    if len(parts) < 3 or parts[1] != "widgets" or not parts[-1].endswith((".py", ".md")):
        return None
    rest = parts[2:]
    if any(p in ("", ".", "..") or p.startswith("/") for p in rest) or Path(member).is_absolute():
        return None
    return Path(*rest)

@dataclass
class Revision:
    ref: str                 # main, a branch or pr/<n>
    sha: str
    root: str                # the widgets/ folder
    widgets: dict = field(default_factory=dict)      # name -> describe()
    examples: dict = field(default_factory=dict)
    problems: list = field(default_factory=list)
    datasets: dict = field(default_factory=dict)     # name -> Dataset (widgets/datasets.py)
    tile_scopes: dict = field(default_factory=dict)  # "server/source" -> TileScope (widgets/scopes.py)
    scope_kinds: dict = field(default_factory=dict)  # name -> describe() of a scope_kind (widgets/scopes.py)
    taxonomy: dict = field(default_factory=dict)
    loaded_at: float = 0.0

    @property
    def prefix(self) -> str:
        return f"pgw_{self.sha[:12]}"

    def public(self) -> dict:
        return {"ref": self.ref, "revision": self.sha[:12], "widgets": list(self.widgets.values()),
                "categories": self.taxonomy.get("categories", {}), "kinds": self.taxonomy.get("kinds", {}),
                "problems": [{k: v for k, v in p.items() if k != "traceback"} for p in self.problems]}


class Registry:
    def __init__(self, pool: Pool):
        self.pool = pool
        self.main: Revision | None = None
        self.previews: OrderedDict[str, Revision] = OrderedDict()   # sha -> revision
        self.ref_cache: dict[str, tuple[str, float]] = {}
        self.lock = asyncio.Lock()
        self.sources: dict = {"sources": [], "stores": []}
        self.sources_at = 0.0
        token = ""
        for path in (os.environ.get("GITEA_TOKEN_FILE", "/etc/git-sync/token"),):
            try:
                token = Path(path).read_text().strip()
            except OSError:
                pass
        self.http = httpx.AsyncClient(base_url=f"{GITEA}/api/v1", timeout=30,
                                      headers={"Authorization": f"token {token}"} if token else {})

    # --- main --------------------------------------------------------------------

    def _main_sha(self) -> str | None:
        try:
            target = os.readlink(GIT_ROOT)
        except OSError:
            return None
        return Path(target).name or None

    async def _describe(self, rev: Revision) -> Revision:
        res = await self.pool.call("describe", {"root": rev.root, "prefix": rev.prefix}, DESCRIBE_TIMEOUT)
        if "error" in res:
            rev.problems = [{"file": "(all)", "error": res["error"]["message"],
                             "traceback": res["error"].get("traceback", "")}]
        else:
            rev.widgets, rev.examples, rev.problems = (res["ok"]["widgets"], res["ok"]["examples"],
                                                        res["ok"]["problems"])
            rev.taxonomy = res["ok"].get("taxonomy", {})
            from playground_helpers.widgets._datasets import Dataset

            from playground_helpers.widgets._scope import TileScope

            rev.datasets = {n: Dataset.from_json(d) for n, d in (res["ok"].get("datasets") or {}).items()}
            rev.tile_scopes = {k: TileScope.from_json(d) for k, d in (res["ok"].get("tile_scopes") or {}).items()}
            rev.scope_kinds = res["ok"].get("scope_kinds") or {}
            known = rev.taxonomy.get("categories", {})
            for w in rev.widgets.values():
                if not w.get("category"):
                    rev.problems.append({"file": w["module"], "error": f"{w['name']}: no category (@widget(category=...)"
                                         + (f": {', '.join(known)})" if known else ")"), "warning": True})
                elif known and w["category"] not in known:
                    rev.problems.append({"file": w["module"], "error": f"{w['name']}: category {w['category']!r} "
                                         f"isn't one of {', '.join(known)}", "warning": True})
        rev.loaded_at = time.time()
        return rev

    async def watch_main(self):
        """Poll git-sync's `current` link; describe each new revision."""
        while True:
            try:
                sha = self._main_sha()
                if sha and (self.main is None or self.main.sha != sha):
                    rev = Revision("main", sha, str(GIT_ROOT.parent / os.readlink(GIT_ROOT) / "widgets"))
                    await self._describe(rev)
                    self.main = rev
                    log.info("main is %s: %d widgets, %d problems", sha[:12], len(rev.widgets), len(rev.problems))
            except Exception as e:
                log.warning("watching main: %s", e)
            await asyncio.sleep(2)

    # --- previews ------------------------------------------------------------------

    async def resolve(self, ref: str) -> str:
        if not REF.match(ref) or ".." in ref:
            raise LookupError(f"not a branch or pull request: {ref!r}")
        hit = self.ref_cache.get(ref)
        if hit and hit[1] > time.time():
            return hit[0]
        if ref.startswith("pr/"):
            r = await self.http.get(f"/repos/{REPO}/pulls/{ref[3:]}")
            sha = r.json()["head"]["sha"] if r.status_code == 200 else None
        else:
            r = await self.http.get(f"/repos/{REPO}/branches/{ref.replace('/', '%2F')}")
            sha = r.json()["commit"]["id"] if r.status_code == 200 else None
        if not sha:
            raise LookupError(f"no branch or pull request {ref!r} in {REPO}")
        self.ref_cache[ref] = (sha, time.time() + 5)
        return sha

    async def _fetch(self, sha: str) -> str:
        dest = PREVIEW_ROOT / sha / "widgets"
        if dest.is_dir():
            return str(dest)
        r = await self.http.get(f"/repos/{REPO}/archive/{sha}.tar.gz")
        r.raise_for_status()
        tmp = PREVIEW_ROOT / f".{sha}.tmp"
        shutil.rmtree(tmp, ignore_errors=True)
        (tmp / "widgets").mkdir(parents=True)
        with tarfile.open(fileobj=io.BytesIO(r.content), mode="r:gz") as tar:
            for m in tar.getmembers():
                rel = preview_path(m.name)
                if rel is not None and m.isfile():
                    data = tar.extractfile(m)
                    if data is not None:
                        (tmp / "widgets" / rel).parent.mkdir(parents=True, exist_ok=True)
                        (tmp / "widgets" / rel).write_bytes(data.read())
        shutil.rmtree(PREVIEW_ROOT / sha, ignore_errors=True)
        tmp.rename(PREVIEW_ROOT / sha)
        return str(dest)

    async def revision(self, ref: str | None) -> Revision:
        """main (None or "main") or a preview of a branch / pr/<n>."""
        if not ref or ref == "main":
            if self.main is None:
                raise LookupError("main isn't loaded yet; try again in a few seconds")
            return self.main
        sha = await self.resolve(ref)
        if self.main and sha == self.main.sha:
            return self.main
        async with self.lock:
            if sha in self.previews:
                self.previews.move_to_end(sha)
                rev = self.previews[sha]
                rev.ref = ref
                return rev
            root = await self._fetch(sha)
            rev = await self._describe(Revision(ref, sha, root))
            self.previews[sha] = rev
            while len(self.previews) > KEEP_PREVIEWS:
                old, _ = self.previews.popitem(last=False)
                shutil.rmtree(PREVIEW_ROOT / old, ignore_errors=True)
            return rev

    async def refs(self) -> dict:
        branches, pulls = [], []
        r = await self.http.get(f"/repos/{REPO}/branches", params={"limit": 50})
        if r.status_code == 200:
            branches = [{"name": b["name"], "sha": b["commit"]["id"][:12]} for b in r.json() if b["name"] != "main"]
        r = await self.http.get(f"/repos/{REPO}/pulls", params={"state": "open", "limit": 50})
        if r.status_code == 200:
            pulls = [{"ref": f"pr/{p['number']}", "number": p["number"], "title": p["title"],
                      "author": p["user"]["login"], "branch": p["head"]["ref"], "url": p["html_url"]}
                     for p in r.json()]
        return {"main": self.main.sha[:12] if self.main else None, "branches": branches, "pulls": pulls}

    async def available(self) -> dict:
        """Registered sources and stores, for the gallery's "requires" badges."""
        if time.time() - self.sources_at > 60:
            res = await self.pool.call("sources", {}, 20)
            if "ok" in res:
                self.sources = res["ok"]
            self.sources_at = time.time()
        return self.sources
