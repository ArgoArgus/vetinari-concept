"""@widget, rendering and discovery: the one code path that notebooks (run())
and the widget server share."""

from __future__ import annotations

import datetime as dt
import importlib.util
import inspect
import json
import re
import sys
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from ._blocks import blocks_json, frame, plain
from . import _datasets
from ._errors import ParamError, WidgetDataTooLarge, WidgetError
from ._params import Param, coerce_params, lookup_params
from . import _scope
from ._scope import NotForTenants, Scope, check_output, check_params, in_scope
from ._scope import _reset as _reset_scope
from ._scope import _set as _set_scope
from ._scope import describe as describe_scope
from ._tenant_files import check_name as check_file_name

NAME = re.compile(r"^[a-z][a-z0-9-]{1,62}$")

# How widgets are classified (the gallery groups and filters by these; the API
# returns them so a consuming app can build its own catalogue).
# Category: what subject a widget is about. The team's own list, in gallery
# order (empty here: add yours as the widgets grow); a widget may name any
# category, and the gallery shows those not in the list last.
CATEGORIES: dict[str, str] = {}
# Kind: the widget's role when widgets are composed on a page.
KINDS = {
    "picker": "You select something in it (a place, an item, an area); other widgets can follow it.",
    "detail": "About one thing, given its id.",
    "summary": "Figures and charts for a set of things or an area.",
}
TAG = re.compile(r"^[a-z0-9][a-z0-9-]{0,30}$")
MAX_BYTES = 1_000_000
RESERVED_PARAMS = {"name", "theme", "key", "embed_key", "api", "ref", "params", "loading", "data_layout"}
# Attributes <pg-widget> keeps for itself or that HTML and frameworks use (embed.js RESERVED; a test compares
# the two): a parameter with one of these attribute names could never be set from a host page.
HOST_ATTRIBUTES = {"name", "theme", "embed-key", "api", "ref", "params", "loading", "header", "follow",
                   "class", "style", "id", "slot", "hidden", "title", "lang", "dir", "tabindex", "part", "is",
                   "classname", "htmlfor", "key", "frameless", "fill", "map-controls", "empty", "errors",
                   "actions"}


def _not_settable(name: str) -> bool:
    """True if a host page couldn't pass this parameter as an attribute (embed.js skips the attribute)."""
    attr = name.replace("_", "-")
    return (attr in HOST_ATTRIBUTES or attr.startswith(("data-", "aria-"))
            or re.fullmatch(r"on[a-z]+", attr) is not None)        # on<event> handler attributes


@dataclass
class WidgetSpec:
    name: str
    fn: Callable = field(repr=False)
    title: str
    description: str
    params: dict[str, Param]
    cache: int
    timeout: int
    columns: int
    requires: tuple[str, ...]
    module: str = ""
    category: str | None = None
    kind: str | None = None
    tags: tuple[str, ...] = ()
    emits: tuple[str, ...] = ()
    tenant: bool = False
    tenant_files: tuple[str, ...] = ()    # the tenant's own files it needs (a tenant without them isn't offered it)
    datasets: dict = field(default_factory=dict, repr=False, compare=False)   # the revision's dataset(...)s
    scope_kinds: dict = field(default_factory=dict, repr=False, compare=False)   # the revision's scope_kind(...)s
    _uses: dict | None = field(default=None, repr=False, compare=False)

    def describe(self) -> dict:
        return {"name": self.name, "title": self.title, "description": self.description,
                "category": self.category, "kind": self.kind, "tags": list(self.tags), "emits": list(self.emits),
                "tenant": self.tenant, "tenant_files": list(self.tenant_files), "scoped": {n: p.scope for n, p in self.params.items() if p.scope},
                "params": [p.describe(n) for n, p in self.params.items()], "requires": list(self.requires),
                "cache": self.cache, "timeout": self.timeout, "columns": self.columns, "module": self.module,
                "uses": self.uses()}

    def uses(self) -> dict:
        """The sources, stores and tile servers its code names (_uses.py), worked out once."""
        if self._uses is None:
            from ._uses import uses

            try:
                self._uses = uses(self)
            except Exception:  # noqa: BLE001  (code it can't read: nothing known, not a broken widget)
                self._uses = {"sources": [], "stores": [], "tiles": [], "optional": []}
        return self._uses

    def example(self) -> dict:
        return {n: plain(p.example) for n, p in self.params.items() if p.example is not None}


def widget(title: str, params: dict[str, Param] | None = None, *, description: str | None = None,
           name: str | None = None, cache: int = 300, timeout: int = 20, columns: int = 2,
           requires: tuple[str, ...] | list[str] = (), category: str | None = None, kind: str | None = None,
           tags: tuple[str, ...] | list[str] = (), emits: tuple[str, ...] | list[str] = (), tenant: bool = False,
           tenant_files: tuple[str, ...] | list[str] = ()):
    """Make a function a widget.

    The function takes the declared params as keyword arguments and returns
    blocks. `cache` is how long (seconds) a result may be reused, `timeout`
    how long a render may take (at most 60), `requires` names the sources
    or stores it can't work without (the gallery shows when one is missing).

    Classification (the gallery groups, filters and links by it):
    `category` one of CATEGORIES (what it is about), `kind` one of KINDS
    (picker, detail or summary), `tags` free keywords, and `emits` the
    params its clicks emit (its blocks' emit=), so the gallery can show which
    widgets it can drive.

    `tenant=True`: the widget may be shown to tenants (customers), scoped to
    what each is entitled to. Every id it takes must then be a scoped Param
    (Param(str, scope="station"), with the kind declared by scope_kind());
    an id is a "uuid" param, or one named id or *_id (other inputs, such as a
    filter value, stay unscoped: their lookups need tenant_lookup=True).
    See _scope.py for what is checked.

    `tenant_files`: the tenant's own files it reads (tenant_file("fleet.csv"), names in the tenant's folder).
    Tenants have different files: one without all of these isn't offered the widget, and its renders answer
    like an ungranted widget's. Needs tenant=True (see _tenant_files.py).
    """
    params = dict(params or {})

    def wrap(fn):
        wname = name or fn.__name__.replace("_", "-")
        if not NAME.match(wname):
            raise ValueError(f"widget name {wname!r}: lowercase letters, digits and dashes, 2-63 characters")
        sig = inspect.signature(fn)
        args = [p for p in sig.parameters.values() if p.kind not in (p.VAR_KEYWORD, p.VAR_POSITIONAL)]
        undeclared = [a.name for a in args if a.name not in params]
        if undeclared:
            raise TypeError(f"widget {wname}: argument(s) {', '.join(undeclared)} need a Param in params={{...}}")
        accepts_kw = any(p.kind == p.VAR_KEYWORD for p in sig.parameters.values())
        extra = [n for n in params if n not in sig.parameters and not accepts_kw]
        if extra:
            raise TypeError(f"widget {wname}: params {', '.join(extra)} aren't arguments of {fn.__name__}()")
        bad = [n for n in params if n in RESERVED_PARAMS or n.startswith("_")]
        if bad:
            raise TypeError(f"widget {wname}: parameter name(s) {', '.join(bad)} are reserved")
        unsettable = [n for n in params if _not_settable(n)]
        if unsettable:
            raise TypeError(f"widget {wname}: parameter name(s) {', '.join(unsettable)} can't be set from a host "
                            f"page (<pg-widget> uses those attributes for itself, or HTML does); pick another name")
        for n, p in params.items():
            if p.lookup is None:
                continue
            odd = [k for k in lookup_params(p.lookup) if k not in params or k == n]
            if odd:
                raise TypeError(f"widget {wname}: the lookup of {n} takes {', '.join(odd)}, which aren't other "
                                "parameters of the widget (a lookup takes q, limit, and the widget's parameters "
                                "its options depend on)")
        missing = [n for n, p in params.items() if p.required and p.example is None]
        if missing:
            raise TypeError(f"widget {wname}: required param(s) {', '.join(missing)} need an example=")
        if not 1 <= timeout <= 60:
            raise ValueError("timeout must be between 1 and 60 seconds")
        if kind is not None and kind not in KINDS:
            raise ValueError(f"widget {wname}: kind must be one of {', '.join(KINDS)}, not {kind!r}")
        bad_tags = [t for t in tags if not TAG.match(t)]
        if bad_tags:
            raise ValueError(f"widget {wname}: tags are lowercase words with dashes, not {bad_tags}")
        bad_emits = [e for e in emits if not str(e).isidentifier()]
        if bad_emits:
            raise ValueError(f"widget {wname}: emits names parameters, not {bad_emits}")
        if tenant:
            unscoped = [n for n, p in params.items() if _picks_data(n, p) and not p.scope]
            if unscoped:
                raise ValueError(f"widget {wname}: tenant=True needs every id to be scoped; add scope= to "
                                 f"{', '.join(unscoped)} (e.g. Param(str, scope='station'), declared with scope_kind() "
                                 "in widgets/scopes.py)")
        if tenant_files and not tenant:
            raise ValueError(f"widget {wname}: tenant_files are a tenant's own files, so it needs tenant=True")
        if isinstance(tenant_files, str):
            raise ValueError(f"widget {wname}: tenant_files is a list of names: tenant_files=[{tenant_files!r}]")
        try:
            for f in tenant_files:
                check_file_name(f)
        except WidgetError as e:
            raise ValueError(f"widget {wname}: {e}") from None
        doc = inspect.getdoc(fn) or ""
        fn.__widget__ = WidgetSpec(wname, fn, title, description if description is not None else doc,
                                   params, int(cache), int(timeout), int(columns), tuple(requires),
                                   getattr(fn, "__module__", ""), category, kind, tuple(tags), tuple(emits),
                                   bool(tenant), tuple(tenant_files))
        return fn

    return wrap


def spec_of(obj) -> WidgetSpec:
    spec = getattr(obj, "__widget__", None)
    if isinstance(obj, WidgetSpec):
        return obj
    if spec is None:
        raise TypeError(f"{obj!r} is not a @widget function")
    return spec


# --- rendering -----------------------------------------------------------------------

def render(spec: WidgetSpec, raw_params: dict[str, Any], scope: Scope | None = None) -> dict:
    """Check the params, call the widget and return the layout JSON (a dict).

    With a tenant `scope`, the widget must be tenant-safe and granted, its
    scoped params are checked against the tenant, it runs with scope() set,
    and every scoped id its blocks emit is checked again afterwards."""
    values = coerce_params(spec.params, raw_params)
    if scope is not None:
        if not spec.tenant:
            raise NotForTenants(f"{spec.name} isn't available to tenants (it isn't marked tenant=True)")
        if not scope.allows_widget(spec.name):
            raise NotForTenants(f"{spec.name} isn't among the widgets this tenant may use")
        if not scope.has_files(spec.tenant_files):
            raise NotForTenants(f"{spec.name} needs files this tenant doesn't have "
                                f"({', '.join(sorted(set(spec.tenant_files) - {f[0] for f in scope.files}))})")
        values = check_params(spec, values, scope)
    warnings: list[str] = []
    t0 = time.monotonic()
    token = _set_scope(scope)
    ds_token = _datasets.use(spec.datasets or None)
    try:
        result = spec.fn(**values)
        blocks, columns = blocks_json(result, spec.columns, warnings)
    finally:
        _datasets.reset(ds_token)
        _reset_scope(token)
    for b in blocks:     # dataset and private-server tiles name the widget: the server checks the key may show it
        for o in b.get("overlays", []) if b.get("type") == "map" else ():
            if o.get("server") == "curated" or o.get("private"):
                o["tiles"] = [t + ("&" if "?" in t else "?") + "w=" + spec.name for t in o["tiles"]]
    if scope is not None:
        check_output(spec, blocks, scope)
    emitted = {k for b in blocks for k in (b.get("emit") or {})} | {
        k for b in blocks for o in b.get("overlays", []) for k in (o.get("emit") or {})} | {
        b["draw"] for b in blocks if b.get("draw")}
    undeclared = sorted(emitted - set(spec.emits))
    if undeclared:
        warnings.append(f"emits {', '.join(undeclared)} but @widget(emits=...) doesn't say so (the gallery uses it)")
    layout = {"api": "v1", "widget": spec.name, "title": spec.title, "params": plain(values),
              "columns": columns, "blocks": blocks, "warnings": warnings,
              "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
              "ms": round((time.monotonic() - t0) * 1000), "ttl": spec.cache}
    empty = empty_state(blocks)
    if empty is not None:
        layout["empty"], layout["empty_message"] = True, empty
    if scope is not None:
        layout["tenant"] = describe_scope(scope)
    from urllib.parse import urlsplit

    tile_hosts = sorted({"{0.scheme}://{0.netloc}".format(urlsplit(o["tiles"][0]))
                         for b in blocks if b["type"] == "map" for o in b.get("overlays", [])})
    if tile_hosts:
        layout["tile_hosts"] = tile_hosts     # only these may serve vector tiles to the page
    image_hosts = sorted({"{0.scheme}://{0.netloc}".format(urlsplit(i["src"]))
                          for b in blocks if b["type"] == "carousel" for i in b["items"]})
    if image_hosts:
        layout["image_hosts"] = image_hosts   # what the host page's CSP img-src must allow
    size = len(json.dumps(layout, separators=(",", ":")))
    if size > MAX_BYTES:
        raise WidgetDataTooLarge(f"the widget's output is {size // 1000} kB; the limit is {MAX_BYTES // 1000} kB")
    return layout


def _block_empty(b: dict) -> bool | None:
    """True or False for a block that holds data; None for one that doesn't (text, KPIs)."""
    t = b["type"]
    if t == "empty":
        return True
    if t == "table":
        return not b.get("rows")
    if t in ("list", "carousel"):
        return not b.get("items")
    if t == "chart":
        return not (b.get("data") or {}).get("rows")
    if t == "map":
        return not (b["points"]["features"] or b["shapes"]["features"] or b.get("overlays"))
    return None


def empty_state(blocks: list[dict]) -> str | None:
    """The message if the render has nothing to show (every block Empty, or every data block without rows,
    with no other blocks), else None."""
    states = [_block_empty(b) for b in blocks]
    if blocks and not all(s is True for s in states):
        return None
    return next((b["message"] for b in blocks if b["type"] == "empty"), "Nothing to show.")


def lookup(spec: WidgetSpec, param: str, q: str = "", limit: int = 20, scope: Scope | None = None,
           given: dict | None = None) -> list[dict]:
    """The picker values for a parameter with a lookup: [{value, label}]. For a
    tenant, only values in its scope (the lookup is asked for more, then filtered).
    `given`: the widget's other parameters (raw), for a lookup that takes them."""
    p = spec.params.get(param.replace("-", "_"))
    if p is None or p.lookup is None:
        raise ParamError(f"{spec.name} has no lookup for {param!r}")
    limit = max(1, min(int(limit), 100))
    if scope is not None and not (spec.tenant and scope.allows_widget(spec.name)
                                  and scope.has_files(spec.tenant_files)):
        raise NotForTenants(f"{spec.name} isn't available to this tenant")
    raw = {k.replace("-", "_"): v for k, v in (given or {}).items()}
    kwargs = {}
    for k in lookup_params(p.lookup):
        v = raw.get(k)
        kwargs[k] = spec.params[k].coerce(v, k) if v not in (None, "") else None
        kp = spec.params[k]
        if kwargs[k] is not None and scope is not None and kp.scope and \
                str(kwargs[k]) not in in_scope(scope, kp.scope, [kwargs[k]], spec.scope_kinds):
            raise ParamError(f"{k}: not one of yours")
    token = _set_scope(scope)
    try:
        rows = p.lookup(str(q or "")[:100], limit if scope is None else min(limit * 5, 500), **kwargs)
    finally:
        _reset_scope(token)
    df = frame(rows)
    out = []
    for r in df.itertuples(index=False, name=None):
        value = plain(r[0])
        out.append({"value": value, "label": plain(r[1]) if len(r) > 1 else value})
    if scope is not None and p.scope:
        ok = in_scope(scope, p.scope, [o["value"] for o in out], spec.scope_kinds)
        out = [o for o in out if str(o["value"]) in ok]
    elif scope is not None and not p.tenant_lookup:
        out = []          # an unscoped lookup could list anything: tenants get none (unless it says it keeps to scope())
    return out[:limit]


# --- discovery -------------------------------------------------------------------------

@dataclass
class Discovery:
    widgets: dict[str, WidgetSpec]
    problems: list[dict]
    datasets: dict = field(default_factory=dict)      # name -> Dataset (widgets/datasets.py)
    scope_kinds: dict = field(default_factory=dict)   # name -> ScopeKind (widgets/scopes.py)
    tile_scopes: dict = field(default_factory=dict)   # "server/source" -> TileScope (widgets/scopes.py)


def load_module(path: Path, module_name: str | None = None):
    path = Path(path).expanduser()
    module_name = module_name or f"pgw_{re.sub(r'[^0-9a-zA-Z_]', '_', path.stem)}_{abs(hash(str(path.resolve())))}"
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"can't load {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    try:
        spec.loader.exec_module(mod)
    except BaseException:
        sys.modules.pop(module_name, None)
        raise
    return mod


def widgets_in(mod, file: str = "") -> list[WidgetSpec]:
    found = []
    for obj in vars(mod).values():
        s = getattr(obj, "__widget__", None)
        if isinstance(s, WidgetSpec) and getattr(obj, "__module__", None) == mod.__name__:
            s.module = file or s.module
            found.append(s)
    return found


def _picks_data(name: str, p) -> bool:
    """Params that select whose data is shown: what tenant=True requires to be scoped."""
    return p.type == "uuid" or name == "id" or name.endswith("_id")


def widget_files(folder: Path) -> list[Path]:
    """The widget files of a widgets/ folder, its subfolders too: every *.py, leaving out any file or folder whose
    name starts with _ or . (a group's shared helpers: _products.py, _common.py; caches)."""
    folder = Path(folder)
    if not folder.is_dir():
        return []
    return [p for p in sorted(folder.rglob("*.py"))
            if not any(part.startswith(("_", ".")) for part in p.relative_to(folder).parts)]


def widgets_root(path: Path) -> Path:
    """The widgets/ folder a widget file is in (its nearest folder of that name), else the file's own folder."""
    path = Path(path).expanduser().resolve()
    return next((d for d in path.parents if d.name == "widgets"), path.parent)


def _ident(name: str) -> str:
    return re.sub(r"[^0-9a-zA-Z_]", "_", name)


def _fresh(prefix: str) -> None:
    """Forget the modules of an earlier load under prefix (an edited helper is read again)."""
    for k in [k for k in sys.modules if k == prefix or k.startswith(prefix + ".")]:
        del sys.modules[k]


def load_in_tree(root: Path, path: Path, prefix: str):
    """Load a widget file as a module of a package tree for its widgets/ folder (prefix.<folder>.<file>), so it can
    import what is beside it: `from ._products import monthly`, `from .._common import REGIONS`."""
    import types

    root, path = Path(root).resolve(), Path(path).expanduser().resolve()
    rel = path.relative_to(root)
    name, where = prefix, root
    for part in (None, *rel.parts[:-1]):
        if part is not None:
            name, where = f"{name}.{_ident(part)}", where / part
        if name not in sys.modules:
            pkg = types.ModuleType(name)
            pkg.__path__ = [str(where)]
            pkg.__package__ = name
            sys.modules[name] = pkg
    return load_module(path, f"{name}.{_ident(path.stem)}")


def discover(folder: Path, prefix: str = "pgw") -> Discovery:
    """Every widget in folder/**/*.py (files and folders starting with _ are skipped: helpers the widgets
    import). A file that fails to import, or a duplicate name, is a problem, not a crash. A file is named by its
    path in the folder (products/category_flow.py)."""
    folder = Path(folder)
    widgets: dict[str, WidgetSpec] = {}
    problems: list[dict] = []
    datasets: dict = {}
    kinds: dict = {}
    tiles: dict = {}
    _fresh(prefix)
    for path in widget_files(folder):
        file = path.relative_to(folder).as_posix()
        _scope.DECLARED.clear()
        _datasets.DECLARED.clear()
        try:
            mod = load_in_tree(folder, path, prefix)
        except BaseException as e:   # SyntaxError, ImportError, anything at import time
            problems.append({"file": file, "error": f"{type(e).__name__}: {e}",
                             "traceback": traceback.format_exc(limit=8)})
            continue
        for s in widgets_in(mod, file):
            if s.name in widgets:
                problems.append({"file": file, "error": f"duplicate widget name {s.name!r} "
                                 f"(also in {widgets[s.name].module})"})
                continue
            widgets[s.name] = s
        declared = list(_scope.DECLARED)
        for d in _datasets.datasets_in(mod, file, list(_datasets.DECLARED)):
            if d.name in datasets and datasets[d.name].module != d.module:
                problems.append({"file": file, "error": f"duplicate dataset name {d.name!r} "
                                 f"(also in {datasets[d.name].module})"})
                continue
            datasets[d.name] = d
        for k in _scope.kinds_in(mod, file, declared):
            if k.name in kinds and kinds[k.name].module != k.module:
                problems.append({"file": file, "error": f"duplicate scope kind {k.name!r} "
                                 f"(also in {kinds[k.name].module})"})
                continue
            kinds[k.name] = k
        for t in _scope.tile_scopes_in(mod, file, declared):
            if t.key in tiles and tiles[t.key].module != t.module:
                problems.append({"file": file, "error": f"duplicate tile_scope {t.key!r} "
                                 f"(also in {tiles[t.key].module})"})
                continue
            tiles[t.key] = t
    for s in widgets.values():
        s.datasets = datasets
        s.scope_kinds = kinds
        unknown = sorted({p.scope for p in s.params.values() if p.scope and p.scope not in kinds})
        if unknown:
            problems.append({"file": s.module, "error": f"{s.name}: scope kind {', '.join(map(repr, unknown))} isn't "
                             "declared: add scope_kind(...) to widgets/scopes.py"})
    # How they connect (names emitted and taken, ids that can be fed): warnings, the widgets still load.
    from ._connect import connection_problems

    problems += connection_problems({n: s.describe() for n, s in widgets.items()})
    return Discovery(widgets, problems, datasets, kinds, tiles)
