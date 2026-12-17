"""What a widget reads, worked out from its code: the sources, stores and tile servers it names.

Widgets don't have to list them (requires= stays for what a widget can't work without at all): the widget's
function, its parameters' lookups, and every function of the projects repository they call (a group's
_<group>.py helpers, ../_common.py) are read for

    query("<source>", ...)               a source (curated, duckdb and tenant are the platform's own)
    query(..., stores=["<store>"])       a store
    Tiles("<server>", ...)               a tile server (Tiles("curated", ...): the platform's own)
    source_creds("<source>"), store_path("<store>", ...), s3_setup(..., store="<store>"), available("<name>")

with names written as text or as module constants (TILES = "demo-tiles"). A name computed at run time can't be
seen; such a widget can still say requires=[...].
"""

from __future__ import annotations

import ast
import inspect
import textwrap
import types

PLATFORM = {"curated", "duckdb", "tenant"}
_SOURCE_CALLS = {"query": "sources", "source_creds": "sources", "store_path": "stores", "Tiles": "tiles"}


def _text(node, glb: dict) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name) and isinstance(glb.get(node.id), str):
        return glb[node.id]
    return None


def _texts(node, glb: dict) -> list[str]:
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return [t for t in (_text(x, glb) for x in node.elts) if t]
    if isinstance(node, ast.Name) and isinstance(glb.get(node.id), (list, tuple)):
        return [x for x in glb[node.id] if isinstance(x, str)]
    t = _text(node, glb)
    return [t] if t else []


def _callee(node, glb: dict):
    """The function a call or reference names, if it is one of the projects repository's (same module tree)."""
    if isinstance(node, ast.Name):
        return glb.get(node.id)
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        mod = glb.get(node.value.id)
        return getattr(mod, node.attr, None) if isinstance(mod, types.ModuleType) else None
    return None


def _name(node) -> str | None:
    return node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else None


def _scan(fn, root: str, found: dict, seen: set) -> None:
    fn = inspect.unwrap(fn)
    if not isinstance(fn, types.FunctionType) or fn in seen:
        return
    seen.add(fn)
    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    except (OSError, TypeError, SyntaxError):
        return
    glb = fn.__globals__
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            what = _name(node.func)
            if what in _SOURCE_CALLS and node.args:
                t = _text(node.args[0], glb)
                if t and not (what in ("query", "Tiles") and t in PLATFORM):
                    found[_SOURCE_CALLS[what]].add(t)
            if what == "available" and node.args:
                t = _text(node.args[0], glb)
                if t and t not in PLATFORM:
                    found["optional"].add(t)
            for kw in node.keywords:
                if kw.arg == "stores" or (kw.arg == "store" and what == "s3_setup"):
                    found["stores"].update(_texts(kw.value, glb))
        if isinstance(node, (ast.Name, ast.Attribute)):
            other = _callee(node, glb)
            if isinstance(other, types.FunctionType) and other.__module__.split(".")[0] == root:
                _scan(other, root, found, seen)


def uses(spec) -> dict[str, list[str]]:
    """{"sources", "stores", "tiles", "optional"}: what this widget's code names (see the module docstring)."""
    found: dict[str, set] = {"sources": set(), "stores": set(), "tiles": set(), "optional": set()}
    fn = inspect.unwrap(spec.fn)
    root = (getattr(fn, "__module__", "") or "").split(".")[0]
    seen: set = set()
    _scan(fn, root, found, seen)
    for p in spec.params.values():
        if p.lookup is not None:
            _scan(p.lookup, root, found, seen)
    found["optional"] -= found["sources"] | found["stores"] | found["tiles"]
    return {k: sorted(v) for k, v in found.items()}
