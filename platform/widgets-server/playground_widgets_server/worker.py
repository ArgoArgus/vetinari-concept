"""A worker process: the only place widget code runs.

The supervisor (pool.py) sends one request at a time over a Pipe and kills the
process when a call overruns its timeout. A worker keeps what is expensive to
make between calls: imported widget revisions, its DuckDB connection (S3
setup, HTTP metadata) and its source logins.
"""

from __future__ import annotations

import os
import traceback
from collections import OrderedDict

KEEP_REVISIONS = 4


def _error(e: BaseException, tb: bool = True) -> dict:
    from playground_helpers.widgets import WidgetError

    out = {"code": getattr(e, "code", "widget_error") if isinstance(e, WidgetError) else "widget_error",
           "status": getattr(e, "status", 500) if isinstance(e, WidgetError) else 500,
           "message": f"{type(e).__name__}: {e}" if not isinstance(e, WidgetError) else str(e)}
    if getattr(e, "source", None):
        out["source"] = e.source
    if tb:
        out["traceback"] = traceback.format_exc(limit=12)
    return out


def main(conn) -> None:
    os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    from playground_helpers import list_sources, list_stores
    from playground_helpers.widgets import CATEGORIES, KINDS, Scope, discover, lookup, render

    revisions: OrderedDict[str, object] = OrderedDict()

    def revision(root: str, prefix: str):
        if root in revisions:
            revisions.move_to_end(root)
            return revisions[root]
        found = discover(root, prefix=prefix)
        revisions[root] = found
        while len(revisions) > KEEP_REVISIONS:
            revisions.popitem(last=False)
        return found

    while True:
        try:
            op, req = conn.recv()
        except (EOFError, KeyboardInterrupt):
            return
        try:
            if op == "ping":
                res = {"ok": os.getpid()}
            elif op == "describe":
                found = revision(req["root"], req["prefix"])
                res = {"ok": {"widgets": {n: s.describe() for n, s in found.widgets.items()},
                              "examples": {n: s.example() for n, s in found.widgets.items()},
                              "problems": found.problems,
                              "datasets": {n: d.describe() for n, d in found.datasets.items()},
                              "scope_kinds": {n: k.describe() for n, k in found.scope_kinds.items()},
                              "tile_scopes": {n: t.describe() for n, t in found.tile_scopes.items()},
                              "taxonomy": {"categories": CATEGORIES, "kinds": KINDS}}}
            elif op == "render":
                found = revision(req["root"], req["prefix"])
                spec = found.widgets.get(req["name"])
                scope = Scope.from_json(req["scope"]) if req.get("scope") else None
                res = ({"error": {"code": "not_found", "status": 404, "message": f"no widget {req['name']!r}"}}
                       if spec is None else {"ok": render(spec, req["params"], scope=scope)})
            elif op == "lookup":
                found = revision(req["root"], req["prefix"])
                spec = found.widgets.get(req["name"])
                scope = Scope.from_json(req["scope"]) if req.get("scope") else None
                res = ({"error": {"code": "not_found", "status": 404, "message": f"no widget {req['name']!r}"}}
                       if spec is None else {"ok": lookup(spec, req["param"], req.get("q", ""), req.get("limit", 20),
                                                          scope=scope, given=req.get("given") or None)})
            elif op == "sources":
                from playground_helpers import tile_servers

                from playground_helpers.credentials import connections

                # the names (the gallery's "uses" chips) and what each is, without secrets (its Sources page)
                res = {"ok": {"sources": list_sources(), "stores": list_stores(), "tiles": sorted(tile_servers()),
                              "connections": connections()}}
            else:
                res = {"error": {"code": "widget_error", "status": 500, "message": f"unknown op {op!r}"}}
        except BaseException as e:   # the widget's problem, reported, never fatal to the worker
            res = {"error": _error(e)}
        try:
            conn.send(res)
        except Exception as e:      # an unpicklable value slipped through
            conn.send({"error": {"code": "widget_error", "status": 500, "message": f"can't send result: {e}"}})
