"""Tenant scope: what one tenant may see, and the checks that keep a widget to it.

A tenant is anyone we show data to outside the team (a customer, a partner).
The platform makes no assumption about what tenants are entitled to: it reads
their grants from the sandbox schema `entitlements` (the contract below) and
leaves what a grant means to the projects repository.

The contract (made by the platform, filled by whatever the team builds: a
pipeline from a subscription system, a file of its own, by hand):

    entitlements.tenants           tenant_id, name, provider, external_id, active, starts, ends, version
    entitlements.grants            tenant_id, dimension, value     ("*": every value of that dimension)
    entitlements.governed_columns  column_name                     (columns tenants see only when granted)

A dimension is any name the team chooses ("region", "product_line", ...).
Three have a meaning to the platform:

    widget    the tenant-safe widgets the tenant may use (no grants: any tenant-safe widget)
    dataset   tables in the tenant's own schema (tenant_<id>) that query("tenant", ...) may read
    column    governed columns the tenant may see (others come back as NULL)

Every other dimension denies by default: a tenant without a grant for it sees
nothing that is scoped by it.

Widget authors mark the inputs that pick data with a scope kind,

    Param(str, scope="region")         a value of a dimension: must be granted (and is
                                       filled in when the tenant has exactly one)
    Param("uuid", scope="place")       an id that a scope kind registered in the projects
                                       repository resolves to dimension values

and declare @widget(tenant=True). A value the tenant can't see answers exactly
like one that doesn't exist (not_found), so ids can't be probed. After the
render, every scoped value the widget's blocks emit (what a click passes on)
is checked again; a render that emits one outside the scope is dropped.

Scope kinds are declared next to the widgets (widgets/scopes.py by
convention), reviewed like any change:

    from playground_helpers.widgets import query, scope_kind

    scope_kind("region")                           # direct: the value itself is checked against grants
    scope_kind("place", params=["place_id"],       # resolved: each id's dimension values, from the data
               resolve=lambda ids: query("curated",
                   "select id::text, region from places where id = any(%(ids)s::uuid[])", ids=ids))

A resolver gets the ids and returns their dimension values: a DataFrame whose
first column is the id and whose other columns are dimensions, or a dict
{id: {dimension: value}}. An id is in scope when it is found and every one of
its dimension values is granted. A Param scope that names no registered kind
is a direct kind on the dimension of that name.

Inside a tenant render, scope() returns the Scope (None otherwise), for widgets
that aggregate within the tenant's grants. query() hides governed columns the
tenant may not see (as NULL), and query("tenant", ..., dataset=...) reads the
tenant's own schema as the tenant's database role: Postgres, not the widget,
keeps other tenants out. Map tiles for tenants follow tile_scope(...) rules and
dataset(..., tenant_scope=...) (see _blocks.Tiles and _datasets).
"""

from __future__ import annotations

import contextvars
import json
import re
import threading
import time
from dataclasses import asdict, dataclass, field, replace
from typing import Any, Callable

from ._errors import WidgetError

RESERVED = ("widget", "dataset", "column")
NAME = re.compile(r"^[a-z][a-z0-9_]{0,62}$")

CACHE_SECONDS = 60
_current: contextvars.ContextVar = contextvars.ContextVar("playground_widget_scope", default=None)


class NotInScope(WidgetError):
    """An input points at something the tenant can't see. Worded like a missing id on purpose."""

    code = "not_found"
    status = 404


class ScopeViolation(WidgetError):
    """A tenant render produced ids outside the tenant's scope; the render is dropped."""

    code = "scope_violation"
    status = 500


class NotForTenants(WidgetError):
    """The widget isn't marked tenant=True, or the tenant isn't granted it."""

    code = "widget_not_granted"     # (widget_not_allowed is the embed key's own widget list)
    status = 403


@dataclass(frozen=True)
class Scope:
    tenant: str
    name: str = ""
    provider: str = ""
    version: str = ""
    grants: dict = field(default_factory=dict)    # dimension -> tuple of values ("*": all of them)
    governed: tuple[str, ...] = ()                # every governed column (entitlements.governed_columns)
    starts: str | None = None                     # validity (ISO dates), for showing it
    ends: str | None = None
    data_schema: str | None = None                # the tenant's own schema (and group role): tenant_<id>
    files: tuple = ()                             # its own files: (name, size, modified) (_tenant_files)

    @property
    def fingerprint(self) -> str:
        """Keys cached renders: changes when the grants do (version) and when the tenant's files do."""
        if not self.files:
            return f"{self.tenant}@{self.version}"
        import hashlib

        digest = hashlib.sha256(repr(self.files).encode()).hexdigest()[:12]
        return f"{self.tenant}@{self.version}#{digest}"

    def has_files(self, names) -> bool:
        """Whether the tenant has every one of these files (a widget's tenant_files)."""
        return set(names or ()) <= {f[0] for f in self.files}

    def values(self, dimension: str) -> tuple[str, ...]:
        return tuple(self.grants.get(dimension, ()))

    def allows(self, dimension: str, value: Any) -> bool:
        v = self.values(dimension)
        return "*" in v or (value is not None and str(value) in v)

    def only(self, dimension: str) -> str | None:
        """The tenant's value of a dimension when it has exactly one."""
        v = self.values(dimension)
        return v[0] if len(v) == 1 and v[0] != "*" else None

    @property
    def datasets(self) -> tuple[str, ...]:
        return self.values("dataset")

    def allows_widget(self, name: str) -> bool:
        return not self.values("widget") or self.allows("widget", name)

    def usable(self, name: str, meta: dict) -> bool:
        """Whether this tenant may use a widget, from its description (WidgetSpec.describe()): tenant-safe,
        granted, and the tenant has the files it needs."""
        return bool(meta.get("tenant")) and self.allows_widget(name) and self.has_files(meta.get("tenant_files"))

    def viewable(self, column: str) -> bool:
        return column not in self.governed or self.allows("column", column)

    def to_json(self) -> dict:
        d = asdict(self)
        d["grants"] = {k: list(v) for k, v in self.grants.items()}
        return d

    @classmethod
    def from_json(cls, d: dict) -> "Scope":
        return cls(**{**d, "grants": {k: tuple(v) for k, v in (d.get("grants") or {}).items()},
                      "governed": tuple(d.get("governed") or ()),
                      "files": tuple(tuple(f) for f in d.get("files") or ())})


def scope() -> Scope | None:
    """The tenant this render is for, or None (an internal render)."""
    return _current.get()


def _set(s: Scope | None):
    return _current.set(s)


def _reset(token) -> None:
    _current.reset(token)


# --- scope kinds (declared in the projects repository) ------------------------------------

@dataclass(frozen=True)
class ScopeKind:
    name: str
    dimension: str | None = None                  # direct kinds: the dimension checked (default: name)
    resolve: Callable | None = field(default=None, compare=False, repr=False)
    params: tuple[str, ...] = ()                  # param names that carry it when a block emits them
    description: str = ""
    module: str = ""

    @property
    def direct(self) -> bool:
        return self.resolve is None

    def describe(self) -> dict:
        return {"name": self.name, "dimension": self.dimension or (self.name if self.direct else None),
                "resolved": not self.direct, "params": list(self.params), "description": self.description,
                "module": self.module}


KINDS_REGISTRY: dict[str, ScopeKind] = {}         # what this process has registered (a notebook; tests)
# Declarations made while discover() imports one module, so one not assigned to a name is found too.
DECLARED: list = []


def scope_kind(name: str, *, resolve: Callable | None = None, dimension: str | None = None, params=(),
               description: str = "") -> ScopeKind:
    """Declare a scope kind for Param(scope=name); see the module docstring.

    - resolve(ids): the dimension values of each id (DataFrame: id, then one column per dimension;
      or {id: {dimension: value}}). Without it the kind is direct: the value is checked against
      the grants of `dimension` (default: the kind's name).
    - params: the parameter names that carry this kind when a block emits them (default: the name).
    """
    if not NAME.match(name or ""):
        raise WidgetError(f"scope kind {name!r}: lowercase letters, digits and underscores")
    if name in RESERVED or (dimension or "") in RESERVED:
        raise WidgetError(f"scope kind {name}: {', '.join(RESERVED)} are the platform's own dimensions")
    if resolve is not None and dimension is not None:
        raise WidgetError(f"scope kind {name}: a resolved kind gets its dimensions from resolve(), not dimension=")
    if resolve is not None and not callable(resolve):
        raise WidgetError(f"scope kind {name}: resolve must be a function of the ids")
    bad = [p for p in params if not str(p).isidentifier()]
    if bad:
        raise WidgetError(f"scope kind {name}: params are parameter names, not {bad}")
    k = ScopeKind(name, dimension, resolve, tuple(params) or (name,), description)
    KINDS_REGISTRY[name] = k
    DECLARED.append(k)
    return k


def kinds_in(mod, file: str = "", declared=()) -> list[ScopeKind]:
    found = []
    for obj in [*vars(mod).values(), *declared]:
        if isinstance(obj, ScopeKind) and obj not in found:
            found.append(ScopeKind(obj.name, obj.dimension, obj.resolve, obj.params, obj.description, file)
                         if file else obj)
    return found


@dataclass(frozen=True)
class TileScope:
    """How a tenant's map may ask a registered tile server for one of its sources (tile_scope())."""
    server: str
    source: str
    params: tuple[str, ...] = ()                  # query parameters the page may send
    force: tuple[tuple[str, str], ...] = ()       # (parameter, dimension): set from the tenant's grants
    check: tuple[tuple[str, str], ...] = ()       # (parameter, dimension): when sent, must be granted
    module: str = ""

    @property
    def key(self) -> str:
        return f"{self.server}/{self.source}"

    def describe(self) -> dict:
        return {"server": self.server, "source": self.source, "params": list(self.params),
                "force": dict(self.force), "check": dict(self.check), "module": self.module}

    @classmethod
    def from_json(cls, d: dict) -> "TileScope":
        return cls(d["server"], d["source"], tuple(d.get("params") or ()), tuple(sorted((d.get("force") or {}).items())),
                   tuple(sorted((d.get("check") or {}).items())), d.get("module", ""))


TILES_REGISTRY: dict[str, TileScope] = {}


def tile_scope(server: str, source: str, *, params=(), force: dict | None = None, check: dict | None = None) -> TileScope:
    """Let tenant embeds show `source` of the registered tile server `server` (playgroundctl add-tiles).

    Tenant maps get tiles through the widget server, which sends the tile server only `params`, the
    parameters in `force` and those in `check`:

    - force={parameter: dimension}: set from the tenant's grants of that dimension (its value when it has
      one; one of its values, chosen by the page, when it has several; the page's choice when granted "*").
      A tenant without a grant of the dimension gets no tiles.
    - check={parameter: dimension}: when the page sends it, the value must be granted.

    Values are sent as granted, so grant them in the form the tile server takes. Sources without a
    tile_scope aren't served to tenant embeds at all."""
    for n in (server, source):
        if not re.match(r"^[A-Za-z0-9_.-]{1,80}$", n or ""):
            raise WidgetError(f"tile_scope: {n!r} isn't a tile server or source name")
    force, check = dict(force or {}), dict(check or {})
    names = [*params, *force, *check]
    bad = [p for p in names if not re.match(r"^[A-Za-z0-9_]{1,64}$", str(p))]
    if bad:
        raise WidgetError(f"tile_scope {server}/{source}: not parameter names: {bad}")
    if len(set(names)) != len(names):
        raise WidgetError(f"tile_scope {server}/{source}: a parameter is in more than one of params, force, check")
    reserved = sorted({*force.values(), *check.values()} & set(RESERVED))
    if reserved:
        raise WidgetError(f"tile_scope {server}/{source}: {', '.join(reserved)} aren't data dimensions")
    t = TileScope(server, source, tuple(params), tuple(sorted(force.items())), tuple(sorted(check.items())))
    TILES_REGISTRY[t.key] = t
    DECLARED.append(t)
    return t


def tile_scopes_in(mod, file: str = "", declared=()) -> list[TileScope]:
    found = []
    for obj in [*vars(mod).values(), *declared]:
        if isinstance(obj, TileScope) and obj not in found:
            found.append(TileScope(**{**asdict(obj), "module": file}) if file else obj)
    return found


# --- reading entitlements ---------------------------------------------------------------

def _sandbox():
    import psycopg

    from ..credentials import sandbox_url

    return psycopg.connect(sandbox_url(), connect_timeout=10, autocommit=True,
                           options="-c default_transaction_read_only=on -c statement_timeout=10000")


_cache: dict[str, tuple[float, Scope | None]] = {}
_lock = threading.Lock()
CURRENT = "active AND (starts IS NULL OR starts <= now()) AND (ends IS NULL OR ends > now())"


def load_scope(tenant: str, *, fresh: bool = False, current_only: bool = True) -> Scope | None:
    """The tenant's Scope, or None if it doesn't exist, isn't active or is outside its validity window
    (current_only=False: whatever its state, for staff looking at it). Cached for a minute per process."""
    now = time.time()
    key = tenant if current_only else f"any:{tenant}"
    with _lock:
        hit = _cache.get(key)
        if hit and hit[0] > now and not fresh:
            return hit[1]
    with _sandbox() as con:
        row = con.execute(f"""
            SELECT name, provider, version, starts::date::text, ends::date::text,
                   entitlements.tenant_name(tenant_id) FROM entitlements.tenants
            WHERE tenant_id = %s {"AND " + CURRENT if current_only else ""}""", (tenant,)).fetchone()
        s = None
        if row:
            g: dict[str, list[str]] = {}
            for dim, value in con.execute("SELECT dimension, value FROM entitlements.grants WHERE tenant_id = %s "
                                          "ORDER BY dimension, value", (tenant,)):
                g.setdefault(dim, []).append(value)
            governed = tuple(r[0] for r in con.execute("SELECT column_name FROM entitlements.governed_columns "
                                                       "ORDER BY column_name"))
            s = Scope(tenant=tenant, name=row[0], provider=row[1], version=row[2] or "",
                      grants={k: tuple(v) for k, v in g.items()}, governed=governed,
                      starts=row[3], ends=row[4], data_schema=row[5])
    if s is not None and s.data_schema:
        from . import _tenant_files      # (imports this module)

        s = replace(s, files=_tenant_files.list_files(s.data_schema))
    with _lock:
        _cache[key] = (now + CACHE_SECONDS, s)
    return s


def list_tenants(*, everyone: bool = False) -> list[dict]:
    """Tenants that are active now: [{tenant, name, provider}] (everyone=True: all of them, with their state
    and how many values each dimension grants, "all" for "*", for staff)."""
    with _sandbox() as con:
        rows = con.execute(f"""
            SELECT tenant_id, name, provider, {CURRENT}, active, starts::date::text, ends::date::text,
                   external_id, synced_at::text
            FROM entitlements.tenants {"" if everyone else "WHERE " + CURRENT}
            ORDER BY provider, name""").fetchall()
        grants: dict[str, dict] = {}
        if everyone:
            for t, dim, n, every in con.execute("""SELECT tenant_id, dimension, count(*), bool_or(value = '*')
                                                   FROM entitlements.grants GROUP BY tenant_id, dimension"""):
                grants.setdefault(t, {})[dim] = "all" if every else int(n)
    out = []
    for r in rows:
        d = {"tenant": r[0], "name": r[1], "provider": r[2]}
        if everyone:
            d.update(current=bool(r[3]), active=bool(r[4]), starts=r[5], ends=r[6], external_id=r[7],
                     synced_at=r[8], grants=grants.get(r[0], {}))
        out.append(d)
    return out


# --- checks ------------------------------------------------------------------------------

def _kind(kinds: dict | None, name: str) -> ScopeKind:
    k = (kinds or {}).get(name) or KINDS_REGISTRY.get(name)
    return k if k is not None else ScopeKind(name, params=(name,))


def _resolved(k: ScopeKind, ids: list[str]) -> dict[str, dict]:
    """{id: {dimension: value}} from a kind's resolver, read without the tenant's column masks."""
    token = _set(None)
    try:
        got = k.resolve(ids)
    finally:
        _reset(token)
    if hasattr(got, "itertuples"):            # a DataFrame: id, then one column per dimension
        cols = [str(c) for c in got.columns]
        return {str(r[0]): dict(zip(cols[1:], r[1:])) for r in got.itertuples(index=False, name=None)}
    return {str(i): dict(v or {}) for i, v in (got or {}).items()}


def in_scope(s: Scope, kind: str, values, kinds: dict | None = None) -> set[str]:
    """The subset of `values` (as strings) of a scope kind that the tenant may see."""
    k = _kind(kinds, kind)
    vals = {str(v) for v in values if v not in (None, "")}
    if not vals:
        return set()
    if k.direct:
        dim = k.dimension or k.name
        return {v for v in vals if s.allows(dim, v)}
    found = _resolved(k, sorted(vals))
    ok = set()
    for v in vals:
        dims = found.get(v)
        if dims is None:
            continue                            # unknown: not in scope (and indistinguishable from refused)
        if all(all(s.allows(d, x) for x in (dv if isinstance(dv, (list, tuple, set)) else [dv]))
               for d, dv in dims.items()):
            ok.add(v)
    return ok


def check_params(spec, values: dict, s: Scope) -> dict:
    """Check (and where a direct kind's tenant has exactly one value, fill in) a widget's scoped inputs."""
    kinds = getattr(spec, "scope_kinds", None)
    out = dict(values)
    for name, p in spec.params.items():
        kind = getattr(p, "scope", None)
        if not kind:
            continue
        v = out.get(name)
        if v in (None, ""):
            k = _kind(kinds, kind)
            if k.direct and s.only(k.dimension or k.name) is not None:
                out[name] = s.only(k.dimension or k.name)
            continue
        if str(v) not in in_scope(s, kind, [v], kinds):
            raise NotInScope(f"{name}: not found")
    return out


def _emit_kinds(spec) -> dict[str, str]:
    """Parameter name -> scope kind, for what a block may emit: the widget's scoped params, and every
    parameter name a registered kind carries."""
    kinds = {**KINDS_REGISTRY, **(getattr(spec, "scope_kinds", None) or {})}
    out = {p: k.name for k in kinds.values() for p in k.params}
    out.update({n: p.scope for n, p in spec.params.items() if getattr(p, "scope", None)})
    return out


def emitted(spec, blocks: list[dict]) -> dict[str, set]:
    """Values of scoped params that the widget's blocks emit (what a click would pass on)."""
    kinds = _emit_kinds(spec)
    out: dict[str, set] = {}

    def add(params):
        for k, v in (params or {}).items():
            if k in kinds and v not in (None, ""):
                out.setdefault(k, set()).add(str(v))

    def walk(node):
        # Blocks attach what a click passes on as a "params" dict: List and Carousel
        # items, Map points and shapes. Collect every one, wherever it sits, so a new
        # block (or a new place in an old one) can't emit ids that are never checked.
        if isinstance(node, dict):
            for k, v in node.items():
                if k == "params" and isinstance(v, dict):
                    add(v)
                else:
                    walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    for b in blocks:
        walk(b)
        # Tables and charts emit columns of their rows instead.
        emit = b.get("emit") or {}
        if emit and b.get("type") == "table":
            keys = [c["key"] for c in b.get("columns", [])]
            for r in b.get("rows", ()):
                add({p: r[keys.index(c)] for p, c in emit.items() if c in keys})
        if emit and b.get("type") == "chart":
            cols = b["data"]["columns"]
            for r in b["data"]["rows"]:
                add({p: r[cols.index(c)] for p, c in emit.items() if c in cols})
    return out


def check_output(spec, blocks: list[dict], s: Scope) -> None:
    """Every scoped value a tenant render emits must be in the tenant's scope; otherwise the render is dropped."""
    kinds = _emit_kinds(spec)
    for name, values in emitted(spec, blocks).items():
        bad = values - in_scope(s, kinds[name], values, getattr(spec, "scope_kinds", None))
        if bad:
            raise ScopeViolation(f"{spec.name} emitted {len(bad)} {name} value(s) outside tenant {s.tenant}'s "
                                 f"scope; the render was dropped")


def mask(df, s: Scope | None):
    """Governed columns the tenant may not view, as NULL (so widgets that skip empty values just work)."""
    if s is None or df is None or not len(df.columns):
        return df
    hidden = [c for c in df.columns if not s.viewable(str(c))]
    if hidden:
        df = df.copy()
        for c in hidden:
            df[c] = None
    return df


def describe(s: Scope) -> dict:
    """What a tenant render's layout says about its scope: only who it is for."""
    return {"tenant": s.tenant, "name": s.name}


def entitlements(s: Scope) -> dict:
    """What a tenant is entitled to, for a page to show its own user (not other tenants')."""
    def listed(dim):
        v = s.values(dim)
        return "all" if "*" in v else list(v)
    return {"tenant": s.tenant, "name": s.name, "provider": s.provider, "starts": s.starts, "ends": s.ends,
            "grants": {d: listed(d) for d in sorted(s.grants) if d not in RESERVED},
            "widgets": listed("widget") if s.values("widget") else "any tenant-safe widget",
            "datasets": list(s.datasets), "data_schema": s.data_schema,
            "columns": listed("column"),
            "hidden_columns": sum(1 for c in s.governed if not s.viewable(c))}


def dumps(s: Scope) -> str:
    return json.dumps(s.to_json())
